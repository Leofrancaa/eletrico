"""Parâmetros do cliente usados nas regras e nos textos do Technical Agreement ({P_...}).

Valores padrão: aba 'Parâmetros' da planilha (gravados em dados/requisitos.json).
Valores do usuário: definidos na interface (Opções › Parâmetros do cliente) e salvos em
%LOCALAPPDATA%/ElectricalDiagramAnalyzer/parametros.json — sobrepõem os padrões.
Os textos ficam com os marcadores {P_...} no JSON e são preenchidos na hora do relatório,
então mudar um parâmetro não exige gerar os JSON de novo.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

PARAMETROS: dict = {}  # código -> valor efetivo (padrão + usuário); mesmo objeto usado em regras.py
_PADRAO: dict = {}
_INFO: dict = {}       # código -> {"pt": descrição, "en": ..., "zh": ...}
_VALOR_I18N: dict = {}  # valor em português -> {"en": ..., "zh": ...}
_RX = re.compile(r"\{(P_[A-Z0-9_]+)\}")


def arquivo_local() -> Path:
    """Fica no perfil do Windows: a pasta do .exe pode ser somente leitura."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "ElectricalDiagramAnalyzer" / "parametros.json"


def _ler_local() -> dict:
    try:
        d = json.loads(arquivo_local().read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(k, str) and k.startswith("P_")}
    except Exception:
        return {}


def configurar(dados_requisitos: dict) -> None:
    """Chamado por carregar_requisitos(): padrões do JSON + valores salvos pelo usuário."""
    _PADRAO.clear(); _PADRAO.update(dados_requisitos.get("parametros", {}))
    _INFO.clear(); _INFO.update(dados_requisitos.get("parametros_info", {}))
    _VALOR_I18N.clear(); _VALOR_I18N.update(dados_requisitos.get("parametros_i18n", {}))
    PARAMETROS.clear(); PARAMETROS.update(_PADRAO)
    PARAMETROS.update({k: v for k, v in _ler_local().items() if k in _PADRAO and str(v).strip()})


def indefinido(v) -> bool:
    return v is None or not str(v).strip() or str(v).strip().upper().startswith("DEFINIR")


def pendentes() -> list[str]:
    """Códigos ainda sem valor ('DEFINIR' ou vazio)."""
    return [k for k, v in PARAMETROS.items() if indefinido(v)]


def numero(nome: str) -> float | None:
    v = PARAMETROS.get(nome)
    if indefinido(v):
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", str(v))
    return float(m[0].replace(",", ".")) if m else None


def valor(nome: str, idioma: str) -> str:
    """Valor para inserir no texto; parâmetro indefinido vira lacuna '____'."""
    v = PARAMETROS.get(nome)
    if indefinido(v):
        return "____"
    s = str(v)
    if s in _VALOR_I18N and idioma in _VALOR_I18N[s]:
        return _VALOR_I18N[s][idioma]
    if idioma != "pt":
        s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    return s


def substituir(texto: str, idioma: str) -> str:
    return _RX.sub(lambda m: valor(m[1], idioma), texto) if texto and "{P_" in texto else texto


def usados(textos) -> list[str]:
    """Códigos de parâmetro citados nos textos (ordem de aparição, sem repetição)."""
    vistos = []
    for tx in textos:
        for m in _RX.finditer(tx or ""):
            if m[1] not in vistos:
                vistos.append(m[1])
    return vistos


def listar(idioma: str) -> list[dict]:
    """Para a interface: código, descrição no idioma, valor atual, padrão da planilha e se está pendente."""
    out = []
    for k, padrao in _PADRAO.items():
        info = _INFO.get(k, {})
        v = PARAMETROS.get(k, padrao)
        out.append({"codigo": k, "descricao": info.get(idioma) or info.get("en") or info.get("pt") or k,
                    "valor": "" if indefinido(v) else str(v), "padrao": "" if indefinido(padrao) else str(padrao),
                    "pendente": indefinido(v)})
    return out


def salvar(valores: dict) -> int:
    """Grava os valores do usuário (só os diferentes do padrão) e recarrega. Devolve nº de pendentes."""
    local = {k: str(v).strip() for k, v in valores.items()
             if k in _PADRAO and str(v).strip() and str(v).strip() != str(_PADRAO[k])}
    destino = arquivo_local()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(local, ensure_ascii=False, indent=1), encoding="utf-8")
    PARAMETROS.clear(); PARAMETROS.update(_PADRAO); PARAMETROS.update(local)
    return len(pendentes())
