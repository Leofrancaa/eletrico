"""Apoio de IA LOCAL via Ollama (nada sai da máquina; modelos "cloud" do Ollama são recusados).

Dois usos:
1. avaliar(): itens "ia" da planilha, que exigem interpretar o desenho (imagem da página + texto);
2. procurar_indicios(): segunda leitura dos itens que as regras não identificaram. O modelo recebe
   as linhas do diagrama numeradas e responde só com o NÚMERO da linha, então o trecho mostrado
   sempre existe no diagrama. Cada achado passa por uma segunda pergunta de confirmação.

A IA é só um apoio à revisão humana:
- nunca define o status: o item continua REVISAO e fica fora do percentual;
- não declara conformidade: no teste com qwen2.5vl:7b (KA25137), 19 de 20 "conformes"
  citavam texto real da página, mas sem relação com a exigência. Por isso o "conforme"
  da IA vira só "onde olhar" (página + trecho), sem a justificativa do modelo;
- sugestões em Resultado.sugestao_ia: "local" (onde olhar), "problema" (possível
  problema, com justificativa) e "incerto" (nada conclusivo na página).

- os indícios de procurar_indicios() também não mudam status nem percentual: só dizem ao time de
  ART em que página conferir primeiro.

O modelo é escolhido entre os que já estão baixados no Ollama (ver VISAO e TEXTO).
Sugestão para 12 GB de VRAM: ollama pull qwen3.5:9b (lê imagem e texto).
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

from .extracao import Linha, normalizar
from .i18n import atual, t
from .parametros import substituir
from .regras import (bbox_trecho, CONFORME, EVIDENCIA_INSUFICIENTE, NAO_CONFORME, REVISAO, Contexto, Evidencia,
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
  Something that is simply not shown (a layout, a nameplate, dimensions, a value) is EVIDENCIA_INSUFICIENTE, never NAO_CONFORME.

Answer ONLY with JSON:
{{"status": "CONFORME" | "NAO_CONFORME" | "EVIDENCIA_INSUFICIENTE",
  "evidencia": "<exact quote from the extracted text, or empty>",
  "justificativa": "<1-2 sentences in {lingua}>"}}"""

LINGUA = {"en": "English", "pt": "Brazilian Portuguese", "zh": "Simplified Chinese"}

ROTULO_SUGESTAO = {"local": "where to look", "problema": "possible issue", "incerto": "nothing conclusive"}
# ordem de preferência das famílias; dentro da família vale a maior versão que caiba em TAM_MAX
VISAO = ("qwen3.5", "qwen3-vl", "gemma4", "qwen2.5vl", "gemma3", "llama3.2-vision")
TEXTO = ("qwen3.5", "qwen3", "gemma4", "qwen2.5", "qwen3-vl", "qwen2.5vl", "gemma3", "llama3.2-vision")
MODELO_SUGERIDO = "qwen3.5:9b"
TAM_MIN, TAM_MAX = 2.5e9, 11e9  # bytes do modelo: menor erra demais, maior não cabe em 12 GB de VRAM

PROMPT_BUSCA = """You help an electrical engineer find information in the electrical diagram of a machine.
The diagram text is in Portuguese, English or Chinese, often abbreviated. A keyword search did NOT find the items below;
the supplier may have used other words, abbreviations, brands or part numbers.

ITEMS:
{itens}

Below are numbered lines of the diagram. For each line that by itself states the device, value or information an item asks for,
return the item id and the line number.
- Do not return lines that are only about the same subject.
- Most lines match nothing. If no line matches, return an empty list.

LINES:
{linhas}

Answer ONLY with JSON: {{"achados": [{{"item": "<item id>", "linha": <line number>}}]}}"""

PROMPT_CONFIRMA = """Text written in the electrical diagram of a machine (Portuguese, English or Chinese):
"{trecho}"

REQUIREMENT: {exig}

Does this text, by itself, show the device, value or information the requirement asks for?
Being about the same subject is NOT enough. If in doubt, answer false.
Answer ONLY with JSON: {{"prova": true | false, "termo": "<the exact word(s) of the text that show it, or empty>"}}"""

MAX_BLOCO = 4500          # caracteres de diagrama por pergunta da busca
MAX_INDICIOS = 2          # indícios mostrados por item
MAX_CONFIRMAR = 4         # candidatos confirmados por item (limita o tempo)
SEM_BUSCA = {"idioma_portugues", "seguranca_portugues"}  # medem o documento todo: não há linha a procurar
MAX_LADO_PX = 1280        # imagem enviada: lado maior em pixels (A3 inteiro estoura a VRAM)
MAX_TEXTO = 4000          # caracteres de texto da página no prompt
FALHAS_PARA_DESISTIR = 3  # falhas seguidas de comunicação -> para de chamar a IA nesta análise


def _sem_espaco(s: str) -> str:
    return re.sub(r"\s+", "", normalizar(s))


def _segmentos(linha) -> list[list]:
    """Parte a linha nos vãos grandes: a 'linha' extraída junta células de colunas diferentes da folha."""
    segs = []
    for w in linha.palavras:
        if segs and w.x0 - segs[-1][-1].x1 <= 1.5 * max(4.0, w.bottom - w.top):
            segs[-1].append(w)
        else:
            segs.append([w])
    return segs


def _blocos(ctx: Contexto) -> list[list[tuple]]:
    """Texto do diagrama em blocos de até MAX_BLOCO caracteres: [(página, Linha), ...].
    Texto repetido (carimbo, cabeçalho) e trechos sem palavra (cotas, números de fio) entram uma vez só ou nenhuma."""
    vistos, blocos, tam = set(), [[]], 0
    for p in ctx.doc.paginas:
        if p.numero in ctx.sumario:
            continue
        for linha in p.linhas:
            for seg in _segmentos(linha):
                seg = Linha(seg)
                chave = seg.norm.strip()
                if chave in vistos or not re.search(r"[a-z]{2}|[\u4e00-\u9fff]", chave) or len(chave) < 2:
                    continue
                vistos.add(chave)
                if tam + len(chave) > MAX_BLOCO and blocos[-1]:
                    blocos.append([])
                    tam = 0
                blocos[-1].append((p, seg))
                tam += len(chave) + 6
    return [b for b in blocos if b]


class AvaliadorIA:
    def __init__(self, modelo: str | None = None, url: str = "http://localhost:11434",
                 timeout: int = 300, num_ctx: int = 8192):
        """modelo=None escolhe entre os modelos já baixados no Ollama."""
        self.pedido, self.url, self.timeout, self.num_ctx = modelo, url.rstrip("/"), timeout, num_ctx
        self.modelo_visao = self.modelo_texto = None
        self._falhas_seguidas = 0
        self._parou = False
        self.disponivel = self._ping()

    def _ping(self) -> bool:
        """Também guarda em self.motivo por que a IA não está disponível (mostrado na interface)."""
        self.motivo = ""
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=3) as r:
                modelos = json.load(r).get("models", [])
        except Exception:
            self.motivo = t("Ollama is not installed or not running on this computer.")
            return False
        # modelo "cloud" roda nos servidores do Ollama: o desenho sairia da empresa
        locais = {m["name"]: m.get("size") or 0 for m in modelos
                  if "cloud" not in m["name"] and not m.get("remote_host") and not m.get("remote_model")}
        if self.pedido:
            iguais = [n for n in locais if n == self.pedido or n.split(":")[0] == self.pedido]
            if iguais:
                self.modelo_texto = iguais[0]
                self.modelo_visao = iguais[0] if self._le_imagem(iguais[0]) else None
        else:
            self.modelo_visao = next((n for n in self._preferidos(locais, VISAO) if self._le_imagem(n)), None)
            self.modelo_texto = next(iter(self._preferidos(locais, TEXTO)), None) or self.modelo_visao
        if self.modelo_texto:
            return True
        self.motivo = t("Ollama is running, but the model {m} is not downloaded (ollama pull {m}).",
                        m=self.pedido or MODELO_SUGERIDO)
        return False

    @staticmethod
    def _preferidos(locais: dict, familias: tuple) -> list[str]:
        return [n for f in familias
                for n in sorted((n for n, tam in locais.items() if n.split(":")[0] == f and TAM_MIN <= tam <= TAM_MAX),
                                key=lambda n: -locais[n])]

    def _le_imagem(self, nome: str) -> bool:
        try:
            req = urllib.request.Request(f"{self.url}/api/show", data=json.dumps({"model": nome}).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                cap = json.load(r).get("capabilities")
            if cap is not None:
                return "vision" in cap
        except Exception:
            pass
        return nome.split(":")[0] in VISAO  # Ollama antigo não informa "capabilities"

    @property
    def modelo(self) -> str:
        """Nome(s) em uso, para a interface."""
        if not self.modelo_texto:
            return self.pedido or MODELO_SUGERIDO
        return " + ".join(dict.fromkeys(m for m in (self.modelo_visao, self.modelo_texto) if m))

    # ------------------------------------------------------------ chamada
    def _imagem(self, pdf_path, pagina: int) -> str:
        with pdfplumber.open(pdf_path) as pdf:
            pg = pdf.pages[pagina - 1]
            dpi = min(150, 72 * MAX_LADO_PX / max(pg.width, pg.height))
            img = pg.to_image(resolution=dpi).original
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()

    def _gerar(self, prompt: str, imagem: str | None = None, modelo: str | None = None, formato="json") -> str:
        # think=False: sem isso os modelos que "pensam" gastam minutos por pergunta (os demais ignoram)
        corpo = {"model": modelo or self.modelo_visao or self.modelo_texto, "prompt": prompt, "stream": False,
                 "format": formato, "think": False, "keep_alive": "15m",
                 "options": {"temperature": 0, "num_ctx": self.num_ctx, "num_predict": 800}}
        if imagem:  # DWG/DXF: só o texto extraído (sem imagem renderizada da página)
            corpo["images"] = [imagem]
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

    def _falhou(self, e: Exception) -> None:
        self._falhas_seguidas += 1
        if self._falhas_seguidas >= FALHAS_PARA_DESISTIR:
            self.disponivel = False
            self._parou = True
            self.motivo = t("stopped after {n} consecutive failures ({e})", n=FALHAS_PARA_DESISTIR, e=e)

    def _perguntar(self, prompt: str, formato: dict) -> dict | None:
        """Pergunta só de texto com resposta em JSON; None se falhar ou vier algo inválido."""
        try:
            resp = self._gerar(prompt, modelo=self.modelo_texto, formato=formato)
            self._falhas_seguidas = 0
        except Exception as e:
            self._falhou(e)
            return None
        m = re.search(r"\{.*\}", resp or "", re.S)
        try:
            d = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            return None
        return d if isinstance(d, dict) else None

    # ------------------------------------------------------------ segunda leitura (itens não identificados)
    def procurar_indicios(self, ctx: Contexto, avaliados: list, progresso=None) -> int:
        """Procura no texto do diagrama os itens que as regras não acharam (não identificados e não
        conformes por ausência). Preenche Resultado.indicios; não muda status. Devolve quantos itens ganharam indício."""
        pend = {i.item["id"]: i for i in avaliados if i.item.get("regra") not in SEM_BUSCA and
                (i.resultado.status == EVIDENCIA_INSUFICIENTE or i.resultado.por_ausencia)}
        blocos = _blocos(ctx) if pend else []
        if not blocos or not self.disponivel:
            return 0
        lista = "\n".join(f"{k}: {i.item['exigencia']}" for k, i in pend.items())
        formato = {"type": "object", "required": ["achados"], "properties": {"achados": {
            "type": "array", "maxItems": 15, "items": {"type": "object", "required": ["item", "linha"], "properties": {
                "item": {"type": "string", "enum": list(pend)}, "linha": {"type": "integer"}}}}}}
        cand: dict[str, list] = {k: [] for k in pend}
        for n, bloco in enumerate(blocos, 1):
            if progresso:
                progresso(n, len(blocos), False)
            linhas = "\n".join(f"{k}: {l.texto}" for k, (_, l) in enumerate(bloco, 1))
            d = self._perguntar(PROMPT_BUSCA.format(itens=lista, linhas=linhas), formato)
            if not self.disponivel:
                break
            achados = (d or {}).get("achados")
            for a in achados if isinstance(achados, list) else []:
                if not isinstance(a, dict) or a.get("item") not in cand or not isinstance(a.get("linha"), int):
                    continue
                if 1 <= a["linha"] <= len(bloco) and bloco[a["linha"] - 1] not in cand[a["item"]]:
                    cand[a["item"]].append(bloco[a["linha"] - 1])
        fila = [(k, p, l) for k, c in cand.items() for p, l in c[:MAX_CONFIRMAR]]
        conf = {"type": "object", "required": ["prova", "termo"],
                "properties": {"prova": {"type": "boolean"}, "termo": {"type": "string"}}}
        for n, (k, p, l) in enumerate(fila, 1):
            if not self.disponivel:
                break
            if progresso:
                progresso(n, len(fila), True)
            r = pend[k].resultado
            if len(r.indicios) >= MAX_INDICIOS:
                continue
            d = self._perguntar(PROMPT_CONFIRMA.format(trecho=l.texto, exig=pend[k].item["exigencia"]), conf)
            if not d or d.get("prova") is not True:
                continue
            termo = _sem_espaco(str(d.get("termo") or "").strip(" \"'“”"))
            if len(termo) < 2 or termo not in _sem_espaco(l.texto):  # não soube apontar o que prova: descarta
                continue
            r.indicios.append(Evidencia(p.numero, l.texto[:200], bbox_trecho(l, 0, len(l.norm))))
        if self._parou:
            ctx.doc.avisos.append(t("AI {motivo}; human review.", motivo=self.motivo))
        return sum(1 for i in pend.values() if i.resultado.indicios)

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
            img = self._imagem(ctx.doc.caminho, pag.numero) if ctx.doc.tipo == "pdf" and self.modelo_visao else None
            resp = self._gerar(prompt, img)
            self._falhas_seguidas = 0
        except Exception as e:
            self._falhou(e)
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
        elif status == NAO_CONFORME and ancorada:
            sug, nota = "problema", just
        elif status == NAO_CONFORME:  # "não conforme" sem trecho que comprove = só não foi possível identificar
            sug, nota = "incerto", t("Nothing conclusive found on page {p}.", p=pag.numero)
        else:
            sug, nota = "incerto", t("Nothing conclusive found on page {p}.", p=pag.numero)
        if not ev:
            ev = [Evidencia(pag.numero, t("page analyzed by the AI") + (": " + citacao[:150] if citacao and not ancorada else ""))]
        return Resultado(REVISAO, t("[AI suggestion: {rot}] {nota}", rot=t(ROTULO_SUGESTAO[sug]), nota=nota).strip(), ev, "baixa", "ia",
                         sugestao_ia=sug)
