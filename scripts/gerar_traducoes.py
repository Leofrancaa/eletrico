"""Gera dados/requisitos_i18n.json: textos dos requisitos em português (aba PT da planilha)
e chinês (scripts/traducao_zh.py). O inglês continua em dados/requisitos.json.

  python scripts/gerar_traducoes.py "docs/Relação de exigências normativas.xlsx"
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from traducao_zh import ZH, ZH_CAT, ZH_REF  # noqa: E402

ABA_PT = "PT- Principais exigências"
# mesmo complemento que gerar_requisitos.py põe no inglês (linhas que só têm a cor)
COMPLEMENTO_PT = {
    37: "Condutor de proteção (PE)", 38: "Condutor neutro (N)", 39: "Circuitos de potência CA/CC",
    40: "Circuitos de comando CA", 41: "Circuitos de comando CC",
    42: "Circuitos de intertravamento alimentados por fonte externa", 43: "Convenção do cliente",
    66: "Cor do botão de emergência", 67: "Cor do botão de intervenção em condição anormal",
    68: "Cor do botão de partida / liga", 69: "Cor do botão de rearme",
    70: "Cor do botão de partida / liga (alternativa)", 71: "Cor do botão de partida / parada (alternativa)",
    72: "Cor do botão de parada / desliga", 73: "Cor da torre luminosa para emergência",
    74: "Cor da torre luminosa para condição anormal", 75: "Cor do sinaleiro para ação obrigatória do operador",
    76: "Cor da torre luminosa para operação normal", 77: "Cor do sinaleiro para outras condições",
}
CATEGORIAS_PT = {"Cortinas de luz., scanner e rearme": "Cortinas de luz, scanner e rearme",
                 "Seção(bitola) e tipo de condutores": "Seção (bitola) e tipo de condutores",
                 "Ergonomia, arranjo fisico e meios de acesso": "Ergonomia, arranjo físico e meios de acesso",
                 "Proteções fisicas e intertravamentos": "Proteções físicas e intertravamentos",
                 "Requisitos especificos do processo de solda": "Requisitos específicos do processo de solda"}


def _txt(v):
    return " ".join(str(v).split()) if v is not None else ""


def _ref_zh(ref: str) -> str:
    if ref in ZH_REF:
        return ZH_REF[ref]
    for en, zh in ((" and ", " 和 "), (" to ", " 至 "), ("Table", "表"), ("Annex", "附录"), ("Tab.", "表")):
        ref = ref.replace(en, zh)
    return re.sub(r"\bitem (\d+)", r"第 \1 项", ref)


def main(xlsx: str):
    raiz = Path(__file__).resolve().parent.parent
    base = json.loads((raiz / "dados" / "requisitos.json").read_text(encoding="utf-8"))["itens"]
    ws = openpyxl.load_workbook(xlsx, data_only=True)[ABA_PT]
    pt_linhas, cat, ref = {}, "", ""
    for r in range(3, ws.max_row + 1):
        a, b, c, d = (ws.cell(r, k).value for k in range(1, 5))
        if a:
            cat = CATEGORIAS_PT.get(_txt(a), _txt(a))
        if b:
            ref = _txt(b)
        pt_linhas[r] = (cat, ref, _txt(c), _txt(d))
    pt, zh = {}, {}
    for it in base:
        n = it["linha_excel"]
        c, rf, ex, es = pt_linhas[n]
        if n in COMPLEMENTO_PT:
            ex = f"{COMPLEMENTO_PT[n]}: {ex}"
        pt[it["id"]] = {"categoria": c, "referencia": rf, "exigencia": ex, "especificacao": es}
        zex, zes = ZH[it["id"]]
        zh[it["id"]] = {"categoria": ZH_CAT[it["categoria"]], "referencia": _ref_zh(it["referencia"]),
                        "exigencia": zex, "especificacao": zes}
    destino = raiz / "dados" / "requisitos_i18n.json"
    destino.write_text(json.dumps({"pt": pt, "zh": zh}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(pt), "itens ->", destino)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/Relação de exigências normativas.xlsx")
