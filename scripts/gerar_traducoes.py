"""Gera dados/requisitos_i18n.json: textos dos requisitos em português (da própria planilha)
e chinês (scripts/traducao_base.py). O inglês fica em dados/requisitos.json.

  python scripts/gerar_traducoes.py ["docs/Base normativa NR-10 NR-12.xlsx"]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gerar_requisitos import PLANILHA, ler_planilha, referencia, substituir  # noqa: E402
from traducao_base import CLAUSULAS, GRUPOS, ZH  # noqa: E402


def main(xlsx: str):
    raiz = Path(__file__).resolve().parent.parent
    linhas, par, clausulas = ler_planilha(xlsx)
    pt, zh = {}, {}
    for d in linhas:
        pt[d["id"]] = {"categoria": d["grupo"], "referencia": referencia(d, "pt"), "exigencia": d["req"],
                       "especificacao": substituir(d["ta"], par, "pt")}
        req_zh, ta_zh = ZH[d["id"]]
        zh[d["id"]] = {"categoria": GRUPOS[d["id"][:3]][1], "referencia": referencia(d, "zh"), "exigencia": req_zh,
                       "especificacao": substituir(ta_zh, par, "zh")}
    pt["_clausulas"] = [{"id": c["id"], "tema": c["tema"], "texto": c["texto"]} for c in clausulas]
    zh["_clausulas"] = [{"id": c["id"], "tema": CLAUSULAS[c["id"]]["zh"][0], "texto": CLAUSULAS[c["id"]]["zh"][1]}
                        for c in clausulas if c["id"] in CLAUSULAS]
    destino = raiz / "dados" / "requisitos_i18n.json"
    destino.write_text(json.dumps({"pt": pt, "zh": zh}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(linhas), "itens ->", destino)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent / "docs" / PLANILHA))
