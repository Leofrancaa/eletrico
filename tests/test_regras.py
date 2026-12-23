"""Regras e busca de termos com documentos sintéticos (casos reais que deram falso positivo/negativo)."""
import pytest

from analisador import parametros
from analisador.avaliacao import avaliar, indicadores
from analisador.regras import CONFORME, EVIDENCIA_INSUFICIENTE, NAO_APLICAVEL, NAO_CONFORME, REGRAS, Contexto, avaliar_termos

from conftest import documento


def item(requisitos, id_):
    return next(i for i in requisitos if i["id"] == id_)


def status(requisitos, id_, *paginas):
    doc = documento(*paginas)
    _, itens = avaliar(doc, [item(requisitos, id_)])
    return itens[0].resultado


# ---------- alimentação
def test_50hz_e_nao_conforme(requisitos):
    assert status(requisitos, "LEG-02", ["Power supply 3x400VAC 50Hz"]).status == NAO_CONFORME


def test_50_60hz_e_conforme(requisitos):
    assert status(requisitos, "LEG-02", ["User power supply 3x380VAC 50/60HZ 40KW"]).status == CONFORME


def test_frequencia_em_celula_separada(requisitos):
    """Folha de dados EPLAN: 'HZ' numa célula e '50' na célula ao lado (mesma altura)."""
    from analisador.extracao import Documento, Pagina, Palavra, _agrupar_linhas
    from pathlib import Path
    ws = [Palavra("ELECTRIC", 30, 300, 90, 312), Palavra("SUPPLY", 95, 300, 140, 312),
          Palavra("380VAC", 260, 290, 300, 302), Palavra("HZ", 174, 320, 190, 336), Palavra("50", 260, 323, 275, 338)]
    doc = Documento(Path("t.pdf"), [Pagina(9, "vetorial", ws, _agrupar_linhas(ws))])
    _, itens = avaliar(doc, [item(requisitos, "LEG-02")])
    assert itens[0].resultado.status == NAO_CONFORME


# ---------- SCCR / capacidade de interrupção com o parâmetro do cliente
def test_sccr_abaixo_da_icc(requisitos):
    parametros.PARAMETROS["P_ICC_KA"] = "25"
    assert status(requisitos, "LEG-04", ["Short-circuit current rating SCCR 10 kA"]).status == NAO_CONFORME


def test_sccr_sem_icc_definida_e_conforme_baixa(requisitos):
    parametros.PARAMETROS["P_ICC_KA"] = "DEFINIR"
    r = status(requisitos, "LEG-04", ["SCCR 10 kA"])
    assert r.status == CONFORME and r.confianca == "baixa"


def test_icu_abaixo_da_icc(requisitos):
    parametros.PARAMETROS["P_ICC_KA"] = "25"
    assert status(requisitos, "PRT-01", ["Disjuntor -Q1 Icu 10 kA", "Disjuntor -F2 6 kA"]).status == NAO_CONFORME


# ---------- interface de operação
def test_botoeira_220vac_nao_conforme(requisitos):
    r = status(requisitos, "CHQ-05", ["Botoeira -S1 220 VAC", "Fonte 24 VDC -G1"])
    assert r.status == NAO_CONFORME


def test_botoeira_24vdc_conforme(requisitos):
    assert status(requisitos, "CHQ-05", ["Fonte 24 VDC -G1", "Botoeira -S1 24 VDC"]).status == CONFORME


# ---------- falsos positivos encontrados em diagramas reais
@pytest.mark.parametrize("id_,linhas", [
    ("SEG-01", ["PLC 10A", "++PLC"]),                      # 'PLC' não é 'PL c'
    ("EMG-05", ["Corte de pistola", "STO1 STO+ STO2"]),    # 'sto' dentro de palavras / STO não é categoria
    ("CMD-07", ["R1 S1 T1", "Valvula de 3 posicoes"]),    # T1 de bornes, válvula de 3 posições
    ("LEG-03", ["it is required", "OO UU TT"]),            # 'it'/'TT' soltos
    ("PRO-04", ["编码器 BRK+", "Codificador do servo"]),    # encoder não é codificação ISO 14119
    ("ALM-02", ["门上锁 解锁"]),                             # trava de porta não é bloqueio do seccionador
    ("CAB-04", ["Esteiras rolantes"]),                     # transportador não é esteira porta-cabos
])
def test_sem_falso_positivo(requisitos, id_, linhas):
    assert status(requisitos, id_, linhas).status != CONFORME


@pytest.mark.parametrize("id_,linhas", [
    ("SEG-01", ["Safety function PL d"]),
    ("EMG-05", ["Stop category 1"]),
    ("COR-04", ["LINE COLOURS", "PE = GREEN/YELLOW"]),
    ("LEG-03", ["Power supply system : 3/N/PE"]),
    ("ALM-02", ["Main switch lockable in OFF position"]),
])
def test_positivos(requisitos, id_, linhas):
    assert status(requisitos, id_, linhas).status == CONFORME


def _por_regra(requisitos, regra, *paginas):
    return status(requisitos, next(i["id"] for i in requisitos if i["regra"] == regra), *paginas)


@pytest.mark.parametrize("regra,texto", [
    ("dps", "电涌保护器 40kA"), ("dps", "Dispositivo de protecao contra surtos classe II"), ("dps", "DEHNguard TNS 275"),
    ("dr_tomadas", "剩余电流动作断路器"), ("dr_tomadas", "Interruptor diferencial 2P"),
    ("emergencia", "紧急停止按钮"), ("emergencia", "E STOP -S1"),
])
def test_reprovacao_por_ausencia_reconhece_sinonimos(requisitos, regra, texto):
    """Estas regras reprovam quando não acham o termo: sinônimo fora do léxico vira não conformidade falsa."""
    assert _por_regra(requisitos, regra, ["Tomada de servico -X9", texto]).status == CONFORME
    r = _por_regra(requisitos, regra, ["Tomada de servico -X9", "Surge suppressor da bobina -K1"])
    assert r.status == NAO_CONFORME and r.por_ausencia


@pytest.mark.parametrize("texto", ["漏电流 > 10mA", "泄漏电流 5mA"])
def test_corrente_de_fuga_nao_e_dr(requisitos, texto):
    """'漏电流' (corrente de fuga) não é DR ('漏电保护器'): antes aprovava tomada sem proteção."""
    assert _por_regra(requisitos, "dr_tomadas", ["Tomada de servico -X9", texto]).status == NAO_CONFORME


@pytest.mark.parametrize("texto", ["漏电保护器 30A", "漏电断路器", "漏电开关", "漏电流动作保护器", "漏电流保护器", "漏保"])
def test_dr_em_chines(requisitos, texto):
    assert _por_regra(requisitos, "dr_tomadas", ["Tomada de servico -X9", texto]).status == CONFORME


@pytest.mark.parametrize("texto,esperado", [("Alteração de parâmetros", False), ("Alimentador de arame", True), ("Arame 1,2 mm", True)])
def test_parametros_nao_e_arame_de_solda(texto, esperado):
    assert Contexto(documento([texto])).caracteristicas["solda_arco"] is esperado


def test_termos_parcial_cita_o_requisito(requisitos):
    r = status(requisitos, "LEG-01", ["Drawing no. 1234", "Rev. B"])
    assert r.status == EVIDENCIA_INSUFICIENTE and "(2 of 3)" in r.observacao and "title block" in r.observacao


def test_proibicao_chave_faca(requisitos):
    assert status(requisitos, "ALM-06", ["Chave tipo faca Q0"]).status == NAO_CONFORME


def test_aplicabilidade(requisitos):
    assert status(requisitos, "PNE-01", ["Painel eletrico sem nada aqui"]).status == NAO_APLICAVEL


# ---------- percentual ponderado
def test_percentual_ponderado(requisitos):
    doc = documento(["Power supply 3x400VAC 50Hz", "IP54", "Fonte 24 VDC -G1 disjuntor"])
    sel = [item(requisitos, i) for i in ("LEG-02", "PNL-01")]  # crítico NC (peso 5) + alto C (peso 3)
    _, itens = avaliar(doc, sel)
    ind = indicadores(itens)
    assert ind["percentual"] == round(100 * 3 / 8, 1)
    assert ind["nc_criticos"] == 1
