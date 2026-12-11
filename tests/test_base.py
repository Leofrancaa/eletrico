"""Consistência da base normativa gerada (dados/*.json)."""
import json
import re
from pathlib import Path

from analisador.lexico import LEX
from analisador.regras import REGRAS

RAIZ = Path(__file__).resolve().parent.parent
DADOS = json.loads((RAIZ / "dados" / "requisitos.json").read_text(encoding="utf-8"))
I18N = json.loads((RAIZ / "dados" / "requisitos_i18n.json").read_text(encoding="utf-8"))
ITENS = DADOS["itens"]


def test_ids_unicos_e_completos():
    ids = [i["id"] for i in ITENS]
    assert len(ids) == len(set(ids)) == 118
    for i in ITENS:
        for campo in ("categoria", "referencia", "exigencia", "especificacao"):
            assert i[campo].strip(), (i["id"], campo)


def test_verificacao_valida():
    for i in ITENS:
        assert i["verificacao"] in ("regra", "termos", "ia", "documento", "campo"), i["id"]
        if i["verificacao"] == "regra":
            assert i["regra"] in REGRAS, i["id"]
        if i["verificacao"] == "termos":
            assert i["termos"], i["id"]
            for p in i["termos"]:
                re.compile(p)
        if i["aplicavel_se"]:
            assert i["aplicavel_se"] in LEX or i["aplicavel_se"] == "neutro", i["id"]


def test_severidade_peso_laudo():
    peso = {"Critical": 5, "High": 3, "Medium": 2, "Low": 1}
    for i in ITENS:
        assert peso[i["severidade"]] == i["peso"], i["id"]
        assert i["critico"] == (i["severidade"] == "Critical")
        assert set(i["laudo"]) <= {"NR-10", "NR-12"} and i["laudo"], i["id"]


def test_traducoes_pt_zh_completas():
    for lang in ("pt", "zh"):
        for i in ITENS:
            t = I18N[lang][i["id"]]
            for campo in ("categoria", "referencia", "exigencia", "especificacao"):
                assert t[campo].strip(), (lang, i["id"], campo)
        assert len(I18N[lang]["_clausulas"]) == len(DADOS["clausulas_gerais"]) == 8


def test_marcadores_de_parametro_existem():
    codigos = set(DADOS["parametros"])
    textos = [i["especificacao"] for i in ITENS] + [v["especificacao"] for lang in ("pt", "zh")
                                                     for k, v in I18N[lang].items() if k != "_clausulas"]
    for tx in textos:
        for m in re.finditer(r"\{(P_[A-Z0-9_]+)\}", tx):
            assert m[1] in codigos, m[1]
    for k in codigos:
        assert set(DADOS["parametros_info"][k]) == {"pt", "en", "zh"}


def test_termos_zh_sem_latim_solto():
    """Alternativas chinesas não podem casar com siglas latinas soltas (ex.: 'STO' dentro de 'pistola')."""
    armadilhas = "kss1-to2 corte de pistola ++plc 24p.x91a stoc 3p ip54 rfid hz"
    for i in ITENS:
        for p in i["termos"]:
            if ")|(?:" in p:
                zh = p.rsplit(")|(?:", 1)[1][:-1]
                assert re.search(r"[\u4e00-\u9fff]", zh), (i["id"], zh)
                assert not re.search(zh, armadilhas, re.I), (i["id"], zh)
