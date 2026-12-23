"""IA local: escolha do modelo e segunda leitura dos itens não identificados, com um Ollama simulado."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from analisador import i18n
from analisador.avaliacao import avaliar, indicadores
from analisador.ia import AvaliadorIA, _blocos
from analisador.regras import EVIDENCIA_INSUFICIENTE, NAO_CONFORME, Contexto
from analisador.relatorio import gerar_html, gerar_xlsx

from conftest import documento

GB = 10 ** 9


class Ollama:
    """Servidor mínimo: /api/tags, /api/show e /api/generate (resposta dada por self.responder)."""

    def __init__(self, modelos, visao=()):
        self.modelos, self.visao, self.pedidos = modelos, set(visao), []
        self.responder = lambda corpo: {}
        eu = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, d, cod=200):
                b = json.dumps(d).encode()
                self.send_response(cod)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self._json({"models": eu.modelos})

            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    return self._json({"capabilities": ["completion"] + (["vision"] if corpo["model"] in eu.visao else [])})
                eu.pedidos.append(corpo)
                r = eu.responder(corpo)
                if r is None:
                    return self._json({"error": "sem memoria"}, 500)
                self._json({"response": r if isinstance(r, str) else json.dumps(r)})

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def ollama(monkeypatch):
    monkeypatch.setattr("analisador.ia.time.sleep", lambda s: None)
    abertos = []

    def criar(*modelos, visao=()):
        o = Ollama([{"name": n, "size": int(tam * GB)} if not isinstance(n, dict) else n for n, tam in modelos], visao)
        abertos.append(o)
        return o
    yield criar
    for o in abertos:
        o.srv.shutdown()


# ---------- escolha do modelo
def test_escolhe_modelos_instalados(ollama):
    o = ollama(("qwen2.5vl:7b", 6), ("qwen2.5:14b", 9), ("nomic-embed-text:latest", 0.3), visao=["qwen2.5vl:7b"])
    ia = AvaliadorIA(url=o.url)
    assert ia.disponivel and ia.modelo_visao == "qwen2.5vl:7b" and ia.modelo_texto == "qwen2.5:14b"


def test_um_modelo_para_tudo_e_limite_de_tamanho(ollama):
    o = ollama(("qwen3.5:27b", 17), ("qwen3.5:9b", 6.6), ("qwen3.5:0.8b", 1), visao=["qwen3.5:9b", "qwen3.5:27b", "qwen3.5:0.8b"])
    assert AvaliadorIA(url=o.url).modelo == "qwen3.5:9b"


def test_recusa_modelo_na_nuvem(ollama):
    o = ollama(("qwen3.5:cloud", 5), ({"name": "qwen3:x", "size": 5 * GB, "remote_host": "https://ollama.com"}, 0))
    assert not AvaliadorIA(url=o.url).disponivel
    assert not AvaliadorIA("qwen3.5:cloud", o.url).disponivel


def test_modelo_pedido_nao_baixado(ollama):
    ia = AvaliadorIA("qwen3:8b", ollama(("qwen2.5vl:7b", 6)).url)
    assert not ia.disponivel and "ollama pull qwen3:8b" in ia.motivo


# ---------- segunda leitura
PAGINAS = (["Alimentacao 380 V 60 Hz", "-F9 Varistor de entrada 40kA classe 2", "Rele -K5"],
           ["-S1 botao emergencia", "Alimentacao 380 V 60 Hz", "1234", "R1 S1 T1"])


def _num(corpo, texto):
    """Número que a linha 'texto' recebeu no prompt da busca (None se não está neste bloco)."""
    for l in corpo["prompt"].split("LINES:")[-1].splitlines():
        n, _, resto = l.partition(": ")
        if resto.strip() == texto:
            return int(n)


def _rodar(o, requisitos, ids=("PRT-05", "PNL-01")):
    doc = documento(*PAGINAS)
    ia = AvaliadorIA(url=o.url)
    ctx, itens = avaliar(doc, [i for i in requisitos if i["id"] in ids], ia)
    return ctx, itens, {i.item["id"]: i.resultado for i in itens}


@pytest.fixture
def id_dps(requisitos):
    return next(i["id"] for i in requisitos if i["regra"] == "dps")


def test_indicio_vem_do_texto_e_nao_muda_o_status(ollama, requisitos, id_dps, tmp_path):
    alvo = "-F9 Varistor de entrada 40kA classe 2"

    def responder(corpo):
        if "LINES:" in corpo["prompt"]:
            return {"achados": [{"item": id_dps, "linha": _num(corpo, alvo)}, {"item": id_dps, "linha": 999},
                                {"item": "INVENTADO", "linha": 1}, "lixo"]}
        return {"prova": True, "termo": "Varistor de entrada"}
    o = ollama(("qwen3:8b", 5))
    o.responder = responder
    ctx, itens, r = _rodar(o, requisitos, (id_dps, "PNL-01"))
    assert r[id_dps].status == NAO_CONFORME and r["PNL-01"].status == EVIDENCIA_INSUFICIENTE
    assert [(e.pagina, e.trecho) for e in r[id_dps].indicios] == [(11, alvo)] and r[id_dps].indicios[0].bbox
    assert not r["PNL-01"].indicios
    assert all(c["think"] is False and c["model"] == "qwen3:8b" for c in o.pedidos)
    ind = indicadores(itens)
    assert ind["percentual"] == 0 and ind["contagem"] == {NAO_CONFORME: 1, EVIDENCIA_INSUFICIENTE: 1}
    for lang, txt in (("en", "possible match"), ("pt", "possível indício"), ("zh", "可能的匹配")):
        i18n.definir(lang)
        assert txt in gerar_html(ctx, itens, tmp_path / f"{lang}.html").read_text(encoding="utf-8")
        gerar_xlsx(ctx, itens, tmp_path / f"{lang}.xlsx")


@pytest.mark.parametrize("confirma", [
    {"prova": False, "termo": "varistor"},               # a segunda pergunta não confirmou
    {"prova": True, "termo": "dispositivo de protecao"},     # "prova" que não está escrita na linha
    {"prova": True, "termo": ""},
    "isto não é json",
])
def test_achado_nao_confirmado_e_descartado(ollama, requisitos, id_dps, confirma):
    o = ollama(("qwen3:8b", 5))
    o.responder = lambda c: {"achados": [{"item": id_dps, "linha": 2}]} if "LINES:" in c["prompt"] else confirma
    assert not _rodar(o, requisitos, (id_dps,))[2][id_dps].indicios


def test_falha_do_ollama_nao_derruba_a_analise(ollama, requisitos):
    o = ollama(("qwen3:8b", 5))
    o.responder = lambda c: None
    ctx, itens, _ = _rodar(o, requisitos, [i["id"] for i in requisitos])
    assert len(itens) == len(requisitos) and not any(i.resultado.indicios for i in itens)
    assert len(o.pedidos) <= 6  # 3 falhas x 2 tentativas: para de chamar


def test_blocos_sem_repeticao_nem_ruido():
    textos = [l.texto for b in _blocos(Contexto(documento(*PAGINAS))) for _, l in b]
    assert textos.count("Alimentacao 380 V 60 Hz") == 1 and "1234" not in textos and "-S1 botao emergencia" in textos
