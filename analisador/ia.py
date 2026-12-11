"""Avaliação por modelo de visão LOCAL via Ollama (nada sai da máquina).

A IA é só um apoio à revisão humana:
- nunca define o status: o item continua REVISAO e fica fora do percentual;
- não declara conformidade: no teste com qwen2.5vl:7b (KA25137), 19 de 20 "conformes"
  citavam texto real da página, mas sem relação com a exigência. Por isso o "conforme"
  da IA vira só "onde olhar" (página + trecho), sem a justificativa do modelo;
- sugestões em Resultado.sugestao_ia: "local" (onde olhar), "problema" (possível
  problema, com justificativa) e "incerto" (nada conclusivo na página).

Modelos sugeridos (ollama pull <nome>): qwen2.5vl:7b (≈ 8 GB VRAM),
qwen2.5vl:32b (melhor, ≈ 24 GB VRAM), llama3.2-vision:11b.
"""
from __future__ import annotations

import base64
import io
import json
import re
import time
import urllib.error
import urllib.request

import pdfplumber

from .extracao import normalizar
from .i18n import atual, t
from .parametros import substituir
from .regras import (CONFORME, EVIDENCIA_INSUFICIENTE, NAO_CONFORME, REVISAO, Contexto, Evidencia,
                     Resultado)

PROMPT = """You are an electrical engineer reviewing ONE page of a machine electrical diagram against NR-12, NR-10 and IEC 60204-1.

REQUIREMENT ({ref}): {exig}
EXPECTED SPECIFICATION: {espec}

Text extracted from this page (may be noisy):
{texto}

Rules:
- Judge ONLY what is drawn or written on this page. Do not assume anything.
- "evidencia" must be an EXACT quote copied from the extracted text above (max 100 characters).
  Never use words from the requirement or the specification as evidence.
- If the page does not clearly show that the requirement is met, answer EVIDENCIA_INSUFICIENTE.
- Answer NAO_CONFORME only if the page shows something that contradicts the requirement.

Answer ONLY with JSON:
{{"status": "CONFORME" | "NAO_CONFORME" | "EVIDENCIA_INSUFICIENTE",
  "evidencia": "<exact quote from the extracted text, or empty>",
  "justificativa": "<1-2 sentences in {lingua}>"}}"""

LINGUA = {"en": "English", "pt": "Brazilian Portuguese", "zh": "Simplified Chinese"}

ROTULO_SUGESTAO = {"local": "where to look", "problema": "possible issue", "incerto": "nothing conclusive"}
MAX_LADO_PX = 1280        # imagem enviada: lado maior em pixels (A3 inteiro estoura a VRAM)
MAX_TEXTO = 4000          # caracteres de texto da página no prompt
FALHAS_PARA_DESISTIR = 3  # falhas seguidas de comunicação -> para de chamar a IA nesta análise


def _sem_espaco(s: str) -> str:
    return re.sub(r"\s+", "", normalizar(s))


class AvaliadorIA:
    def __init__(self, modelo: str = "qwen2.5vl:7b", url: str = "http://localhost:11434",
                 timeout: int = 300, num_ctx: int = 8192):
        self.modelo, self.url, self.timeout, self.num_ctx = modelo, url.rstrip("/"), timeout, num_ctx
        self._falhas_seguidas = 0
        self._parou = False
        self.disponivel = self._ping()

    def _ping(self) -> bool:
        """Também guarda em self.motivo por que a IA não está disponível (mostrado na interface)."""
        self.motivo = ""
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=3) as r:
                nomes = [m["name"] for m in json.load(r).get("models", [])]
        except Exception:
            self.motivo = t("Ollama is not installed or not running on this computer.")
            return False
        if any(n.startswith(self.modelo.split(":")[0]) for n in nomes):
            return True
        self.motivo = t("Ollama is running, but the model {m} is not downloaded (ollama pull {m}).", m=self.modelo)
        return False

    # ------------------------------------------------------------ chamada
    def _imagem(self, pdf_path, pagina: int) -> str:
        with pdfplumber.open(pdf_path) as pdf:
            pg = pdf.pages[pagina - 1]
            dpi = min(150, 72 * MAX_LADO_PX / max(pg.width, pg.height))
            img = pg.to_image(resolution=dpi).original
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()

    def _gerar(self, prompt: str, imagem: str) -> str:
        corpo = {"model": self.modelo, "prompt": prompt, "stream": False, "format": "json", "keep_alive": "15m",
                 "options": {"temperature": 0, "num_ctx": self.num_ctx}, "images": [imagem]}
        req = urllib.request.Request(f"{self.url}/api/generate", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json"})
        ultimo = None
        for tentativa in range(2):  # 1 nova tentativa: o Ollama às vezes recarrega o modelo
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.load(r)["response"]
            except urllib.error.HTTPError as e:
                try:
                    detalhe = json.loads(e.read().decode("utf-8", "replace")).get("error", "")
                except Exception:
                    detalhe = ""
                ultimo = RuntimeError(f"Ollama HTTP {e.code}{': ' + detalhe[:160] if detalhe else ''}")
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                ultimo = RuntimeError(f"no response from Ollama ({type(e).__name__})")
            time.sleep(3)
        raise ultimo

    # ------------------------------------------------------------ avaliação
    def avaliar(self, ctx: Contexto, item: dict) -> Resultado:
        if not self.disponivel:
            if self._parou:
                return Resultado(REVISAO, t("AI {motivo}; human review.", motivo=self.motivo), origem="ia", confianca="baixa")
            return Resultado(REVISAO, t("Requires interpreting the drawing (local AI not available): human review."),
                             origem="classificacao")
        alvo = item.get("alvo")
        pags = [p for p in (ctx.paginas_com(alvo, False) if alvo else []) if p.numero > 0]
        if not pags:
            return Resultado(REVISAO, t("[AI] No related page found in the diagram; human review."),
                             origem="ia", confianca="baixa", sugestao_ia="incerto")
        pag = max(pags, key=lambda p: len(ctx.buscar(alvo, [p], limite=0)))
        texto = "\n".join(l.texto for l in pag.linhas)[:MAX_TEXTO]
        prompt = PROMPT.format(ref=item["referencia"], exig=item["exigencia"], espec=substituir(item["especificacao"], "en"), texto=texto,
                               lingua=LINGUA.get(atual(), "English"))
        try:
            resp = self._gerar(prompt, self._imagem(ctx.doc.caminho, pag.numero))
            self._falhas_seguidas = 0
        except Exception as e:
            self._falhas_seguidas += 1
            if self._falhas_seguidas >= FALHAS_PARA_DESISTIR:
                self.disponivel = False
                self._parou = True
                self.motivo = t("stopped after {n} consecutive failures ({e})", n=FALHAS_PARA_DESISTIR, e=e)
            return Resultado(REVISAO, t("AI could not evaluate this item ({e}); human review.", e=e),
                             origem="ia", confianca="baixa")
        m = re.search(r"\{.*\}", resp or "", re.S)
        try:
            d = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            d = None
        if not isinstance(d, dict):
            return Resultado(REVISAO, t("AI returned an invalid answer; human review."), origem="ia", confianca="baixa")
        return self._interpretar(ctx, item, pag, d)

    def _interpretar(self, ctx: Contexto, item: dict, pag, d: dict) -> Resultado:
        status = d.get("status")
        citacao = str(d.get("evidencia") or "").strip().strip('"“”')
        just = str(d.get("justificativa") or "").strip()
        ev = []
        ancorada = False
        if len(_sem_espaco(citacao)) >= 3:
            alvo_norm = _sem_espaco(citacao)
            # a citação precisa estar no texto da página e não pode ser cópia da exigência
            copia = alvo_norm in _sem_espaco(item["exigencia"] + " " + item["especificacao"])
            if not copia and alvo_norm in _sem_espaco(" ".join(l.texto for l in pag.linhas)):
                ancorada = True
                rx = re.compile(r"\s*".join(map(re.escape, normalizar(citacao).split())))
                achados = ctx.buscar(rx, [pag], limite=1)
                ev = achados or [Evidencia(pag.numero, citacao[:200])]
        if status == CONFORME and ancorada:
            # não repassa a justificativa: o modelo pequeno "confirma" com qualquer texto do assunto
            sug, nota = "local", t("Related content on page {p}. Check it to confirm the requirement.", p=pag.numero)
        elif status == CONFORME:
            sug, nota = "incerto", t("Nothing conclusive found on page {p}.", p=pag.numero)
        elif status == NAO_CONFORME:
            sug, nota = "problema", just
        else:
            sug, nota = "incerto", t("Nothing conclusive found on page {p}.", p=pag.numero)
        if not ev:
            ev = [Evidencia(pag.numero, t("page analyzed by the AI") + (": " + citacao[:150] if citacao and not ancorada else ""))]
        return Resultado(REVISAO, t("[AI suggestion: {rot}] {nota}", rot=t(ROTULO_SUGESTAO[sug]), nota=nota).strip(), ev, "baixa", "ia",
                         sugestao_ia=sug)
