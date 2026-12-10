"""Orquestra: requisitos.json + documento -> resultados + indicadores."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from .extracao import Documento
from .i18n import t
from .regras import (CONFORME, EVIDENCIA_INSUFICIENTE, NAO_APLICAVEL, NAO_CONFORME, REGRAS,
                     REQUER_DOCUMENTO, REQUER_INSPECAO, REVISAO, CARACTERISTICA_EN, Contexto, Resultado)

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
    from .lexico import LEX
    itens = json.loads(Path(caminho).read_text(encoding="utf-8"))["itens"]
    for it in itens:  # falha cedo se o JSON referenciar regra/léxico inexistente
        if it["verificacao"] == "regra" and it["regra"] not in REGRAS:
            raise ValueError(f"{it['id']}: rule '{it['regra']}' does not exist in regras.py")
        for k in ("alvo", "aplicavel_se"):
            if it.get(k) and it[k] not in LEX and it[k] != "neutro":
                raise ValueError(f"{it['id']}: '{it[k]}' ({k}) does not exist in lexico.py")
    return itens


def info_checklist(caminho: str | Path = REQUISITOS_PADRAO) -> dict:
    """Versão do checklist mostrada no rodapé da interface e no relatório."""
    import datetime as dt
    caminho = Path(caminho)
    d = json.loads(caminho.read_text(encoding="utf-8"))
    data = d.get("gerado_em") or dt.date.fromtimestamp(caminho.stat().st_mtime).isoformat()
    return {"fonte": d.get("fonte", caminho.name), "aba": d.get("aba", ""), "itens": len(d["itens"]), "data": data}


def avaliar(doc: Documento, requisitos: list[dict], ia=None, progresso=None) -> tuple[Contexto, list[ItemAvaliado]]:
    """progresso(k, n) é chamado antes de cada item avaliado pela IA local."""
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
    return ctx, out


def indicadores(itens: list[ItemAvaliado]) -> dict:
    from collections import Counter
    c = Counter(i.resultado.status for i in itens)
    avaliados = c[CONFORME] + c[NAO_CONFORME] + c[EVIDENCIA_INSUFICIENTE]
    nc_criticos = [i for i in itens if i.resultado.status == NAO_CONFORME and i.item.get("critico")]
    return {
        "total": len(itens),
        "contagem": dict(c),
        "avaliados": avaliados,
        "percentual": round(100 * c[CONFORME] / avaliados, 1) if avaliados else None,
        "nc_criticos": len(nc_criticos),
        "pendentes": c[REVISAO],
        "fora_escopo": c[REQUER_DOCUMENTO] + c[REQUER_INSPECAO],
        "nao_aplicavel": c[NAO_APLICAVEL],
    }
