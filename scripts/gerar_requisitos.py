"""Converte 'docs/Base normativa NR-10 NR-12.xlsx' em dados/requisitos.json (textos em inglês).

A planilha é a fonte da verdade (aba 'Base normativa', uma linha por requisito, com ID).
Este script acrescenta, por ID, COMO cada requisito é verificado pela ferramenta:

  regra      -> regra determinística de analisador/regras.py (id em `regra`)
  termos     -> busca genérica pelos regex das colunas 'Termos de busca' da planilha
  ia         -> está no diagrama, mas exige interpretação (VLM local / revisão humana)
  documento  -> exige outro documento (memorial, ART, manual, relatório, datasheet)
  campo      -> exige inspeção física / ensaio (FAT/SAT)

`aplicavel_se` = chave do léxico que precisa ser detectada no diagrama para o item valer;
se não for detectada o item sai como NÃO APLICÁVEL. `alvo` = chave do léxico usada pela IA.
Textos em português: scripts/gerar_traducoes.py. Inglês/chinês: scripts/traducao_base.py.

Uso: python scripts/gerar_requisitos.py ["docs/Base normativa NR-10 NR-12.xlsx"]
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from traducao_base import CLAUSULAS, EN, GRUPOS, PARAM_DESC, PARAM_I18N  # noqa: E402

ABA = "Base normativa"
PLANILHA = "Base normativa NR-10 NR-12.xlsx"

# Gatilho da planilha -> característica do léxico (analisador/lexico.py)
GATILHO = {
    "INVERSOR": "servo_ou_inversor", "MOTOR": "motor", "ROBO": "robo", "SOLDA_ARCO": "solda_arco",
    "SOLDA_RESIST": "solda_resistencia", "SOLDA": "solda", "PNEUM": "pneumatica", "ESPE": "cortina",
    "TOMADA": "tomada", "NEUTRO": "neutro", "CIRC_EXCECAO": "circuito_excecao", "MODOS": None,
    "BIMANUAL": "bimanual", "SEM_FIO": "rf", "INERCIA": "inercia", "MOVIMENTO_CABOS": "movimento_cabos",
    "POT_75KW": None,
}

R, T, I, D, C = "regra", "termos", "ia", "documento", "campo"
# ID: (verificacao, regra, alvo). IDs ausentes: DOCUMENTAL -> documento; demais -> termos.
VERIFICACAO = {
    "LEG-02": (R, "dados_alimentacao", None), "LEG-04": (R, "sccr", None), "LEG-06": (R, "unifilar", None),
    "LEG-07": (R, "idioma_portugues", None), "LEG-08": (R, "documentacao_bom", None),
    "ALM-01": (R, "seccionador_geral", None), "ALM-06": (R, "chave_faca", None), "ALM-07": (R, "pe_na_entrada", None),
    "PRT-01": (R, "capacidade_interrupcao", None), "PRT-03": (R, "protecao_motor", None),
    "PRT-04": (R, "sequencia_fase", None), "PRT-05": (R, "dps", None), "PRT-06": (R, "dr_tomadas", None),
    "PRT-07": (R, "fonte_comando", None),
    "CHQ-01": (C, None, None), "CHQ-02": (R, "tensao_residual", None), "CHQ-05": (R, "tensao_interface", None),
    "ATR-01": (R, "equipotencializacao", None), "ATR-02": (R, "secao_pe", None), "ATR-08": (I, None, "solda_arco"),
    "COR-01": (R, "cor_pe", None), "COR-02": (R, "cor_neutro", None), "COR-05": (R, "identificacao_condutores", None),
    "CAB-02": (R, "secao_minima", None), "ENC-02": (C, None, None), "ENC-03": (R, "blindagem", None),
    "ENC-04": (C, None, None), "ENC-05": (R, "tags_componentes", None),
    "PNL-01": (R, "grau_ip", None), "PNL-03": (I, None, "layout"), "PNL-06": (C, None, None), "PNL-07": (D, None, None),
    "CMD-01": (C, None, None), "CMD-02": (I, None, "rearme"), "CMD-03": (R, "cores_botoes", None),
    "CMD-04": (R, "torre_cores", None), "CMD-05": (R, "seletor_modos", None), "CMD-08": (R, "bimanual", None),
    "CMD-09": (I, None, "rf"),
    "EMG-01": (R, "emergencia", None), "EMG-02": (I, None, "emergencia"), "EMG-03": (R, "circuito_seguranca", None),
    "EMG-06": (I, None, "emergencia"), "EMG-07": (R, "rearme", None),
    "SEG-02": (C, None, None), "SEG-03": (R, "seguranca_portugues", None), "SEG-04": (R, "sto", None),
    "PRO-01": (R, "trava_porta", None), "PRO-02": (I, None, "trava_porta"), "PRO-05": (C, None, None),
    "ESP-03": (R, "rearme_espe", None), "ROB-01": (D, None, None), "ROB-03": (R, "habilitacao", None),
    "SLD-01": (D, None, None), "PNE-02": (R, "pressostato", None), "LOT-01": (D, None, None),
    "SIN-01": (C, None, None), "SIN-02": (C, None, None), "SIN-03": (C, None, None), "ERG-01": (C, None, None),
    "ENS-01": (C, None, None), "ENS-02": (C, None, None), "ENS-03": (C, None, None),
}
# aplicabilidade imposta pela regra (sobrepõe o gatilho da planilha)
APLICAVEL = {"PRT-03": "motor", "CHQ-02": "servo_ou_inversor", "ENC-03": "servo_ou_inversor", "SEG-04": "servo_ou_inversor",
             "CMD-08": "bimanual", "ROB-03": "robo", "ESP-03": "cortina", "PNE-02": "pneumatica", "COR-02": "neutro",
             "PRT-06": "tomada", "CMD-07": None, "CMD-05": None}

CABECALHOS = {
    "id": "ID", "grupo": "Grupo", "req": "Requisito técnico", "nr": "Ref. NR vigente",
    "nr10n": "Ref. NR-10 nova redação (vigor 01/06/2027)", "sup": "Normas técnicas de suporte", "laudo": "Laudo",
    "gat": "Gatilho", "tipo": "Tipo de verificação", "rx": "Termos de busca PT/EN (regex)",
    "zh": "Termos de busca ZH (regex)", "sev": "Severidade", "ta": "Texto técnico para o Technical Agreement",
    "evid": "Evidência exigida na entrega", "obs": "Observação / conferência da referência",
}
PESO = {"Crítica": 5, "Alta": 3, "Média": 2, "Baixa": 1}
SEVERIDADE_EN = {"Crítica": "Critical", "Alta": "High", "Média": "Medium", "Baixa": "Low"}


def _txt(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def ler_planilha(xlsx: str):
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    ws = wb[ABA]
    cab = {_txt(c.value): c.column for c in ws[1] if c.value}
    col = {}
    for k, nome in CABECALHOS.items():
        achado = next((c for n, c in cab.items() if n.startswith(nome)), None)
        if achado is None:
            raise ValueError(f"Coluna '{nome}' não encontrada na aba '{ABA}'")
        col[k] = achado
    linhas = []
    for r in range(2, ws.max_row + 1):
        d = {k: _txt(ws.cell(r, c).value) for k, c in col.items()}
        if d["id"]:
            d["linha"] = r
            d["rx"] = str(ws.cell(r, col["rx"]).value or "").strip()  # regex: sem normalizar espaços
            d["zh"] = str(ws.cell(r, col["zh"]).value or "").strip()
            linhas.append(d)
    par, par_desc = {}, {}
    if "Parâmetros" in wb.sheetnames:
        for row in wb["Parâmetros"].iter_rows(min_row=2, values_only=True):
            if row and row[0] and str(row[0]).startswith("P_"):
                par[str(row[0])] = row[2]
                par_desc[str(row[0])] = _txt(row[1])
    ler_planilha.descricoes = par_desc
    clausulas = []
    if "Cláusulas gerais TA" in wb.sheetnames:
        for row in wb["Cláusulas gerais TA"].iter_rows(min_row=2, values_only=True):
            if row and row[0]:
                clausulas.append({"id": row[0], "tema": _txt(row[1]), "texto": _txt(row[2])})
    return linhas, par, clausulas


def termos(rx: str, zh: str) -> list[str]:
    """Grupos separados por ' ; ' são todos obrigatórios; o grupo i do ZH é alternativa do grupo i."""
    g = [s.strip() for s in rx.split(" ; ") if s.strip()]
    # coluna ZH: só alternativas com caractere chinês (termos latinos já estão na coluna PT/EN, com \b)
    gz = [s.strip() if re.search(r"[\u4e00-\u9fff]", s) else "" for s in zh.split(" ; ")]
    out = []
    for k, p in enumerate(g):
        alt = gz[k] if k < len(gz) and gz[k] else ""
        out.append(f"(?:{p})|(?:{alt})" if alt else p)
    if not g and zh:
        out = [s for s in gz if s]
    for p in out:
        re.compile(p)
    return out


REF_EN = (("(prontuário > 75 kW)", "(Record > 75 kW)"), ("(projeto atualizado)", "(updated design)"),
          ("boa prática", "good practice"), ("mín.", "min."), ("Anexo", "Annex"), ("Tabela", "Table"),
          (" e ", " and "), ("(referência)", "(reference)"))
REF_ZH = (("(prontuário > 75 kW)", "（电气设施档案 > 75 kW）"), ("(projeto atualizado)", "（更新的设计）"),
          ("boa prática", "良好实践"), ("mín.", "最低"), ("Anexo", "附录"), ("Tabela", "表"),
          (" e ", " 和 "), ("(referência)", "（参考）"))


def referencia(d: dict, idioma: str) -> str:
    rot = {"pt": "nova NR-10 (01/06/2027)", "en": "new NR-10 (01/06/2027)", "zh": "新版 NR-10（2027-06-01）"}[idioma]
    partes = [d["nr"] if d["nr"] not in ("", "—") else "",
              f"{rot}: {d['nr10n']}" if d["nr10n"] not in ("", "—") else "",
              d["sup"] if d["sup"] not in ("", "—") else ""]
    ref = " | ".join(p for p in partes if p)
    for pt, tr in {"en": REF_EN, "zh": REF_ZH}.get(idioma, ()):
        ref = ref.replace(pt, tr)
    if idioma == "en":
        ref = re.sub(r"([\d)]) a ([\w-])", r"\1 to \2", ref)
    elif idioma == "zh":
        ref = re.sub(r"([\d)]) a ([\w-])", r"\1 至 \2", ref)
    return ref


def classificar(d: dict) -> tuple[str, str | None, str | None, str | None]:
    if d["id"] in VERIFICACAO:
        verif, regra, alvo = VERIFICACAO[d["id"]]
    else:
        verif, regra, alvo = (D if d["tipo"] == "DOCUMENTAL" else T), None, None
    aplic = APLICAVEL[d["id"]] if d["id"] in APLICAVEL else GATILHO.get(d["gat"]) if d["gat"] else None
    return verif, regra, aplic, alvo


def main(xlsx: str, saida: str):
    linhas, par, clausulas = ler_planilha(xlsx)
    faltam = [d["id"] for d in linhas if d["id"] not in EN]
    if faltam:
        raise ValueError(f"Sem tradução em scripts/traducao_base.py: {', '.join(faltam)}")
    itens = []
    for d in linhas:
        verif, regra, aplic, alvo = classificar(d)
        req_en, ta_en = EN[d["id"]]
        itens.append({
            "id": d["id"],
            "linha_excel": d["linha"],
            "categoria": GRUPOS[d["id"][:3]][0],
            "referencia": referencia(d, "en"),
            "exigencia": req_en,
            "especificacao": ta_en,  # {P_...} preenchidos na hora do relatório (analisador/parametros.py)
            "observacoes": d["obs"],
            "verificacao": verif,
            "regra": regra,
            "aplicavel_se": aplic,
            "alvo": alvo,
            "critico": d["sev"] == "Crítica",
            "severidade": SEVERIDADE_EN[d["sev"]],
            "peso": PESO[d["sev"]],
            "laudo": [x for x in ("NR-10", "NR-12") if x in d["laudo"]],
            "termos": termos(d["rx"], d["zh"]) if verif == T else [],
            "proibicao": d["tipo"] == "PROIBICAO",
        })
    cl = [{"id": c["id"], "tema": CLAUSULAS[c["id"]]["en"][0], "texto": CLAUSULAS[c["id"]]["en"][1]}
          for c in clausulas if c["id"] in CLAUSULAS]
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    Path(saida).write_text(json.dumps({"fonte": Path(xlsx).name, "aba": ABA, "gerado_em": dt.date.today().isoformat(),
                                       "parametros": {k: (v if isinstance(v, (int, float)) else str(v)) for k, v in par.items()},
                                       "parametros_info": {k: {"pt": ler_planilha.descricoes.get(k, k), "en": PARAM_DESC.get(k, (k, k))[0],
                                                               "zh": PARAM_DESC.get(k, (k, k))[1]} for k in par},
                                       "parametros_i18n": PARAM_I18N,
                                       "clausulas_gerais": cl, "itens": itens},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(itens), "itens ->", saida, dict(Counter(i["verificacao"] for i in itens)))


if __name__ == "__main__":
    raiz = Path(__file__).resolve().parent.parent
    xlsx = sys.argv[1] if len(sys.argv) > 1 else str(raiz / "docs" / PLANILHA)
    main(xlsx, str(raiz / "dados" / "requisitos.json"))
