"""Orquestra: requisitos.json + documento -> resultados + indicadores."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from .extracao import Documento
from .i18n import t
from .regras import (CONFORME, EVIDENCIA_INSUFICIENTE, NAO_APLICAVEL, NAO_CONFORME, REGRAS,
                     REQUER_DOCUMENTO, REQUER_INSPECAO, REVISAO, CARACTERISTICA_EN, Contexto, Resultado,
                     avaliar_termos)

def _requisitos_padrao() -> Path:
    """Fonte: dados/requisitos.json do projeto. No executável, um dados/requisitos.json
    ao lado do .exe tem prioridade (permite atualizar o checklist sem recompilar)."""
    if getattr(sys, "frozen", False):
        externo = Path(sys.executable).parent / "dados" / "requisitos.json"
        return externo if externo.exists() else Path(sys._MEIPASS) / "dados" / "requisitos.json"
    return Path(__file__).resolve().parent.parent / "dados" / "requisitos.json"


REQUISITOS_PADRAO = _requisitos_padrao()


@dataclass
class ItemAvaliado:
    item: dict
    resultado: Resultado


def carregar_requisitos(caminho: str | Path = REQUISITOS_PADRAO) -> list[dict]:
    import re
    from .lexico import LEX
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    itens = dados["itens"]
    from .parametros import configurar
    configurar(dados)
    for it in itens:  # falha cedo se o JSON referenciar regra/léxico inexistente
        if it["verificacao"] == "regra" and it["regra"] not in REGRAS:
            raise ValueError(f"{it['id']}: rule '{it['regra']}' does not exist in regras.py")
        if it["verificacao"] == "termos":
            for p in it.get("termos") or []:
                re.compile(p)
        for k in ("alvo", "aplicavel_se"):
            if it.get(k) and it[k] not in LEX and it[k] != "neutro":
                raise ValueError(f"{it['id']}: '{it[k]}' ({k}) does not exist in lexico.py")
    return itens


def clausulas_gerais(caminho: str | Path = REQUISITOS_PADRAO) -> list[dict]:
    """Cláusulas gerais do TA (sempre inseridas) no idioma atual."""
    from .i18n import atual, clausulas_traduzidas
    base = json.loads(Path(caminho).read_text(encoding="utf-8")).get("clausulas_gerais", [])
    return clausulas_traduzidas() if atual() != "en" and clausulas_traduzidas() else base


def info_checklist(caminho: str | Path = REQUISITOS_PADRAO) -> dict:
    """Versão do checklist mostrada no rodapé da interface e no relatório."""
    import datetime as dt
    caminho = Path(caminho)
    d = json.loads(caminho.read_text(encoding="utf-8"))
    data = d.get("gerado_em") or dt.date.fromtimestamp(caminho.stat().st_mtime).isoformat()
    return {"fonte": d.get("fonte", caminho.name), "aba": d.get("aba", ""), "itens": len(d["itens"]), "data": data}


def avaliar(doc: Documento, requisitos: list[dict], ia=None, progresso=None,
            progresso_busca=None) -> tuple[Contexto, list[ItemAvaliado]]:
    """progresso(k, n) é chamado antes de cada item avaliado pela IA local;
    progresso_busca(k, n, confirmando) durante a segunda leitura dos itens não identificados."""
    ctx = Contexto(doc)
    out = []
    usar_ia = ia is not None and getattr(ia, "disponivel", False)
    n_ia = sum(1 for it in requisitos if it["verificacao"] == "ia") if usar_ia else 0
    k_ia = 0
    for it in requisitos:
        aplic = it.get("aplicavel_se")
        if aplic and not ctx.caracteristicas.get(aplic, False):
            r = Resultado(NAO_APLICAVEL, t("'{feat}' not detected in the diagram.", feat=t(CARACTERISTICA_EN.get(aplic, aplic))), origem="classificacao", confianca="media")
        elif it["verificacao"] == "regra":
            r = REGRAS[it["regra"]](ctx)
        elif it["verificacao"] == "termos":
            r = avaliar_termos(ctx, it)
        elif it["verificacao"] == "ia":
            if usar_ia and progresso:
                k_ia += 1
                progresso(k_ia, n_ia)
            r = ia.avaliar(ctx, it) if ia else Resultado(
                REVISAO, t("Requires interpreting the drawing: human review (or run with local AI)."), origem="classificacao")
        elif it["verificacao"] == "documento":
            r = Resultado(REQUER_DOCUMENTO, t("Not verifiable from the diagram: requires a document (design calculation, ART, manual, report, datasheet)."),
                          origem="classificacao")
        else:
            r = Resultado(REQUER_INSPECAO, t("Not verifiable from the diagram: requires on-site inspection/testing."), origem="classificacao")
        out.append(ItemAvaliado(it, r))
    if usar_ia and getattr(ia, "disponivel", False):
        ia.procurar_indicios(ctx, out, progresso_busca)
    return ctx, out


AVALIADOS = (CONFORME, NAO_CONFORME, EVIDENCIA_INSUFICIENTE)  # verificáveis pelo diagrama
IDENTIFICADOS = (CONFORME, NAO_CONFORME)                       # base do percentual
ACAO_TA = (NAO_CONFORME, EVIDENCIA_INSUFICIENTE, REQUER_DOCUMENTO, REQUER_INSPECAO)


def _pct_ponderado(itens: list[ItemAvaliado], laudo: str | None = None) -> float | None:
    """% = Σ peso(conforme) ÷ Σ peso(conforme + não conforme); peso pela severidade.
    Itens não identificados no diagrama não contam: vão para verificação do time de ART."""
    sel = [i for i in itens if i.resultado.status in IDENTIFICADOS and (laudo is None or laudo in i.item.get("laudo", [laudo]))]
    den = sum(i.item.get("peso", 1) for i in sel)
    num = sum(i.item.get("peso", 1) for i in sel if i.resultado.status == CONFORME)
    return round(100 * num / den, 1) if den else None


def acoes_ta(itens: list[ItemAvaliado]) -> list[ItemAvaliado]:
    """Itens cujo texto técnico entra no Technical Agreement (NC, sem evidência, documento, inspeção)."""
    return sorted([i for i in itens if i.resultado.status in ACAO_TA],
                  key=lambda i: (ACAO_TA.index(i.resultado.status), -i.item.get("peso", 1), i.item["linha_excel"]))


def indicadores(itens: list[ItemAvaliado]) -> dict:
    from collections import Counter
    c = Counter(i.resultado.status for i in itens)
    avaliados = c[CONFORME] + c[NAO_CONFORME]  # identificados no diagrama (base do percentual)
    nc_criticos = [i for i in itens if i.resultado.status == NAO_CONFORME and i.item.get("critico")]
    ei_criticos = [i for i in itens if i.resultado.status == EVIDENCIA_INSUFICIENTE and i.item.get("critico")]
    return {
        "total": len(itens),
        "contagem": dict(c),
        "avaliados": avaliados,
        "verificaveis": avaliados + c[EVIDENCIA_INSUFICIENTE],
        "nao_identificados": c[EVIDENCIA_INSUFICIENTE],
        "percentual": _pct_ponderado(itens),
        "percentual_nr10": _pct_ponderado(itens, "NR-10"),
        "percentual_nr12": _pct_ponderado(itens, "NR-12"),
        "nc_criticos": len(nc_criticos),
        "ei_criticos": len(ei_criticos),
        "acoes_ta": len(acoes_ta(itens)),
        "pendentes": c[REVISAO],
        "fora_escopo": c[REQUER_DOCUMENTO] + c[REQUER_INSPECAO],
        "nao_aplicavel": c[NAO_APLICAVEL],
    }
