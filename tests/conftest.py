"""Fixtures: documentos sintéticos (sem PDF) e isolamento dos parâmetros salvos pelo usuário."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analisador import i18n  # noqa: E402
from analisador.extracao import Documento, Linha, Pagina, Palavra, _agrupar_linhas  # noqa: E402


def pagina(numero: int, linhas: list[str], y0: float = 100, dy: float = 30) -> Pagina:
    """Uma página com uma linha de texto por item (palavras com bbox aproximado)."""
    palavras = []
    for k, texto in enumerate(linhas):
        x = 40.0
        for w in texto.split():
            palavras.append(Palavra(w, x, y0 + k * dy, x + 7 * len(w), y0 + k * dy + 12))
            x += 7 * len(w) + 6
    return Pagina(numero, "vetorial", palavras, _agrupar_linhas(palavras))


def documento(*paginas_texto: list[str]) -> Documento:
    return Documento(Path("teste.pdf"), [pagina(n, p) for n, p in enumerate(paginas_texto, start=11)])


@pytest.fixture(autouse=True)
def ambiente(tmp_path, monkeypatch):
    """Parâmetros do usuário num diretório temporário e idioma inglês em cada teste."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    i18n.definir("en")
    yield
    i18n.definir("en")


@pytest.fixture
def requisitos():
    from analisador.avaliacao import carregar_requisitos
    return carregar_requisitos()
