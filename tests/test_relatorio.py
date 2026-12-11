"""Texto do Technical Agreement, parâmetros do usuário e geração dos arquivos."""
import json

from analisador import i18n, parametros
from analisador.avaliacao import acoes_ta, avaliar
from analisador.relatorio import gerar_html, gerar_xlsx, texto_ta

from conftest import documento


def test_parametros_salvos_sobrepoem_planilha(requisitos):
    assert "P_ICC_KA" in parametros.pendentes()
    assert parametros.salvar({"P_ICC_KA": "25 kA", "P_IP_PAINEL": "IP54"}) == len(parametros.pendentes())
    salvo = json.loads(parametros.arquivo_local().read_text(encoding="utf-8"))
    assert salvo == {"P_ICC_KA": "25 kA"}  # igual ao padrão não é gravado
    assert parametros.numero("P_ICC_KA") == 25
    assert parametros.valor("P_SEC_FORCA_EXT", "en") == "1.5 mm²" and parametros.valor("P_SEC_FORCA_EXT", "pt") == "1,5 mm²"


def test_texto_ta_preenche_parametros_nos_3_idiomas(requisitos):
    parametros.salvar({"P_ICC_KA": "25 kA"})
    doc = documento(["Main switch -Q0 3P"])
    _, itens = avaliar(doc, requisitos)
    acoes = acoes_ta(itens)
    assert acoes and all(a.resultado.status in ("NAO_CONFORME", "EVIDENCIA_INSUFICIENTE", "REQUER_DOCUMENTO", "REQUER_INSPECAO")
                         for a in acoes)
    for lang, geral in (("en", "General clauses"), ("pt", "Cláusulas gerais"), ("zh", "一般条款")):
        i18n.definir(lang)
        tx = texto_ta("teste.pdf", acoes)
        assert geral in tx and "TA-G08" in tx and "{P_" not in tx
        assert "25 kA" in tx


def test_html_e_xlsx(tmp_path, requisitos):
    import openpyxl
    doc = documento(["Power supply 3x400VAC 50Hz", "Main switch -Q0"])
    ctx, itens = avaliar(doc, requisitos)
    for lang in ("en", "pt", "zh"):
        i18n.definir(lang)
        html = gerar_html(ctx, itens, tmp_path / f"r_{lang}.html").read_text(encoding="utf-8")
        assert 'id="txt-ta"' in html and "{P_" not in html
        wb = openpyxl.load_workbook(gerar_xlsx(ctx, itens, tmp_path / f"r_{lang}.xlsx"))
        assert len(wb.sheetnames) == 5
        ta = wb.worksheets[3]
        assert ta.max_row > 8 and ta["A2"].value == "TA-G01"
