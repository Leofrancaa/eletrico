"""Extração de texto de diagramas elétricos.

1. PDF vetorial (EPLAN, AutoCAD, Illustrator...): texto + coordenadas direto do PDF.
2. Página sem texto (escaneada/imagem): OCR, se houver backend instalado
   (PaddleOCR preferido; Tesseract como alternativa). Sem backend, a página é
   marcada como 'sem_texto' e aparece no relatório como não analisada.
3. BOM externo (xlsx/csv) opcional: vira uma pseudo-página (numero 0).
"""
from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

MIN_CARACTERES_VETORIAL = 40
_TRADUCAO = str.maketrans({"×": "x", "*": "x", "²": "2", " ": " "})


def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.translate(_TRADUCAO))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.lower()


@dataclass
class Palavra:
    texto: str
    x0: float
    top: float
    x1: float
    bottom: float

    @property
    def norm(self) -> str:
        return normalizar(self.texto)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class Linha:
    palavras: list[Palavra]

    @property
    def texto(self) -> str:
        return " ".join(p.texto for p in self.palavras)

    @property
    def norm(self) -> str:
        return normalizar(self.texto)


@dataclass
class Pagina:
    numero: int
    origem: str  # 'vetorial' | 'ocr' | 'sem_texto' | 'bom_externo' | 'cad' | 'bom_dwg' | 'atributos_dwg'
    palavras: list[Palavra] = field(default_factory=list)
    linhas: list[Linha] = field(default_factory=list)

    _norm: str | None = None

    @property
    def texto_norm(self) -> str:
        if self._norm is None:
            self._norm = "\n".join(l.norm for l in self.linhas)
        return self._norm


@dataclass
class Documento:
    caminho: Path
    paginas: list[Pagina]
    avisos: list[str] = field(default_factory=list)
    tipo: str = "pdf"  # 'pdf' | 'dwg' | 'dxf'
    folhas: dict[int, str] = field(default_factory=dict)  # DWG/DXF: página -> nome do layout
    componentes: list = field(default_factory=list)  # DWG/DXF: blocos com atributos
    cad_fontes: dict = field(default_factory=dict)  # DWG/DXF: página -> desenho em memória (para os recortes)

    @property
    def paginas_pdf(self) -> list[Pagina]:
        return [p for p in self.paginas if p.numero > 0]


def _agrupar_linhas(palavras: list[Palavra], tol: float = 3.0) -> list[Linha]:
    linhas: list[list[Palavra]] = []
    for w in sorted(palavras, key=lambda w: (round(w.top), w.x0)):
        if linhas and abs(linhas[-1][0].top - w.top) <= tol:
            linhas[-1].append(w)
        else:
            linhas.append([w])
    return [Linha(sorted(l, key=lambda w: w.x0)) for l in linhas]


# ---------------------------------------------------------------- OCR
class _OCR:
    """Backend de OCR carregado sob demanda."""

    def __init__(self):
        self.nome, self._motor = None, None
        try:
            from paddleocr import PaddleOCR  # noqa
            self._motor = PaddleOCR(lang="ch")  # modelo 'ch' lê chinês + latim
            self.nome = "paddleocr"
            return
        except Exception:
            pass
        try:
            import pytesseract
            _configurar_tesseract_portatil(pytesseract)
            pytesseract.get_tesseract_version()
            langs = set(pytesseract.get_languages(config=""))
            self._langs = "+".join(l for l in ("por", "eng", "chi_sim") if l in langs) or "eng"
            self._motor = pytesseract
            self.nome = f"tesseract({self._langs})"
        except Exception:
            pass

    def palavras(self, imagem, escala: float) -> list[Palavra]:
        if self.nome == "paddleocr":
            return self._paddle(imagem, escala)
        if self._motor is not None:
            return self._tesseract(imagem, escala)
        return []

    def _tesseract(self, img, k):
        d = self._motor.image_to_data(img, lang=self._langs, output_type=self._motor.Output.DICT)
        out = []
        for t, x, y, w, h, conf in zip(d["text"], d["left"], d["top"], d["width"], d["height"], d["conf"]):
            if t.strip() and float(conf) >= 40:
                out.append(Palavra(t, x * k, y * k, (x + w) * k, (y + h) * k))
        return out

    def _paddle(self, img, k):
        import numpy as np
        arr = np.array(img.convert("RGB"))
        out = []
        if hasattr(self._motor, "predict"):  # PaddleOCR >= 3
            for r in self._motor.predict(arr):
                for t, poly in zip(r["rec_texts"], r["rec_polys"]):
                    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
                    out.append(Palavra(t, min(xs) * k, min(ys) * k, max(xs) * k, max(ys) * k))
        else:  # PaddleOCR 2.x
            for linha in (self._motor.ocr(arr) or [[]])[0] or []:
                poly, (t, _conf) = linha
                xs, ys = [p[0] for p in poly], [p[1] for p in poly]
                out.append(Palavra(t, min(xs) * k, min(ys) * k, max(xs) * k, max(ys) * k))
        return out


def _configurar_tesseract_portatil(pytesseract) -> None:
    """Usa a pasta 'tesseract' ao lado do .exe (ou do projeto), se existir: OCR sem instalar nada."""
    import os
    import sys
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    exe = base / "tesseract" / ("tesseract.exe" if os.name == "nt" else "tesseract")
    if exe.exists():
        pytesseract.pytesseract.tesseract_cmd = str(exe)
        os.environ.setdefault("TESSDATA_PREFIX", str(exe.parent / "tessdata"))


_ocr_singleton: _OCR | None = None


def _ocr() -> _OCR:
    global _ocr_singleton
    if _ocr_singleton is None:
        _ocr_singleton = _OCR()
    return _ocr_singleton


# ---------------------------------------------------------------- PDF
def _sentido(c: dict) -> str:
    """'h' = texto horizontal; 'ccw' = girado 90° anti-horário (lê de baixo para cima); 'cw' = horário."""
    if c.get("upright", True):
        return "h"
    return "ccw" if c["matrix"][1] > 0 else "cw"


def _palavras_pdf(page) -> list[Palavra]:
    """Palavras do PDF vetorial. Texto girado é lido no sentido correto (o padrão do pdfplumber
    lê tudo de cima para baixo, o que invertia rótulos verticais: '急停' saía '停急')."""
    def conv(ws):
        return [Palavra(w["text"], w["x0"], w["top"], w["x1"], w["bottom"]) for w in ws]

    sentidos = {_sentido(c) for c in page.chars}
    if sentidos <= {"h"}:
        return conv(page.extract_words(keep_blank_chars=False, use_text_flow=False))
    out = []
    for s in ("h", "ccw", "cw"):
        if s not in sentidos:
            continue
        sub = page.filter(lambda o, s=s: o.get("object_type") != "char" or _sentido(o) == s)
        try:
            ws = sub.extract_words(keep_blank_chars=False, use_text_flow=False,
                                   **({} if s == "h" else {"char_dir_rotated": "btt" if s == "ccw" else "ttb"}))
        except TypeError:  # pdfplumber < 0.11 não tem char_dir_rotated
            ws = sub.extract_words(keep_blank_chars=False, use_text_flow=False)
        out += conv(ws)
    return out


def extrair_pdf(caminho: str | Path, usar_ocr: bool = True, dpi_ocr: int = 300,
                forcar_ocr: bool = False, progresso=None) -> Documento:
    """progresso(pagina, total, ocr: bool) é chamado antes de cada página (barra da interface)."""
    caminho = Path(caminho)
    doc = Documento(caminho, [])
    sem_texto = []
    with pdfplumber.open(caminho) as pdf:
        total = len(pdf.pages)
        for i, page in enumerate(pdf.pages, start=1):
            if progresso:
                progresso(i, total, False)
            palavras = [] if forcar_ocr else _palavras_pdf(page)
            origem = "vetorial"
            if sum(len(w.texto) for w in palavras) < MIN_CARACTERES_VETORIAL:
                origem = "sem_texto"
                if usar_ocr and _ocr().nome:
                    if progresso:
                        progresso(i, total, True)
                    img = page.to_image(resolution=dpi_ocr).original
                    palavras = _ocr().palavras(img, 72.0 / dpi_ocr)
                    origem = "ocr" if palavras else "sem_texto"
            if origem == "sem_texto":
                sem_texto.append(i)
            doc.paginas.append(Pagina(i, origem, palavras, _agrupar_linhas(palavras)))
    if sem_texto:
        from .i18n import t
        motivo = t("OCR used: {nome}", nome=_ocr().nome) if usar_ocr and _ocr().nome else t("no OCR engine installed")
        doc.avisos.append(t("Pages without readable text ({motivo}): {pags}", motivo=motivo, pags=sem_texto))
    return doc


def anexar_bom(doc: Documento, caminho: str | Path) -> None:
    """Acrescenta um BOM externo (xlsx/xls/csv) como página 0."""
    caminho = Path(caminho)
    linhas_txt: list[str] = []
    if caminho.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(caminho, data_only=True, read_only=True)
        for ws in wb:
            for row in ws.iter_rows(values_only=True):
                cel = [str(c) for c in row if c not in (None, "")]
                if cel:
                    linhas_txt.append(" | ".join(cel))
    else:
        with open(caminho, newline="", encoding="utf-8-sig", errors="replace") as f:
            amostra = f.readline()
            f.seek(0)
            for row in csv.reader(f, delimiter=";" if amostra.count(";") > amostra.count(",") else ","):
                if any(row):
                    linhas_txt.append(" | ".join(c for c in row if c))
    palavras, linhas = [], []
    for y, t in enumerate(linhas_txt):
        ws_ = [Palavra(tok, 0, y * 10.0, 0, y * 10.0 + 8) for tok in t.split()]
        palavras += ws_
        linhas.append(Linha(ws_))
    doc.paginas.insert(0, Pagina(0, "bom_externo", palavras, linhas))


# ---------------------------------------------------------------- BOM no PDF
_CAB_QTD = re.compile(r"\bqty\b|quantidade|\bqtd|数量|quantity|\bqte\b")
_CAB_MOD = re.compile(r"modelo|\bmodel|型号|part ?n|codigo|order ?n|订货号|artigo|article|规格")
_CAB_DESC = re.compile(r"fabricante|manufacturer|厂家|品牌|brand|marca|descricao|description|名称")


def paginas_bom(doc: Documento) -> list[int]:
    from .lexico import LEX
    out = []
    for p in doc.paginas:
        t = p.texto_norm
        if p.origem in ("bom_externo", "bom_dwg") or LEX["bom_titulo"].search(t) or (
                _CAB_QTD.search(t) and _CAB_MOD.search(t) and _CAB_DESC.search(t)):
            out.append(p.numero)
    return out


# ---------------------------------------------------------------- fornecedor (carimbo)
_EMPRESA = re.compile(r"\b(co\.?\s*,?\s*ltd\.?|ltda\.?|gmbh|inc\.?|corp\.?|corporation|limited|s\.a\.?|s\.p\.a\.?|ag)$", re.I)


def detectar_fornecedor(doc: Documento) -> str:
    """Razão social no carimbo (ex.: 'Mahe Robot Automation Co., LTD'). Heurística: nome com sufixo
    societário no rodapé das folhas (ou na capa). Devolve '' se não achar nada confiável."""
    from collections import Counter
    cont: Counter = Counter()
    for p in doc.paginas_pdf:
        if not p.palavras:
            continue
        alt = max(w.bottom for w in p.palavras)
        for k, l in enumerate(p.linhas):
            ws = l.palavras
            for i in range(len(ws)):
                if not _EMPRESA.search(" ".join(w.texto for w in ws[max(0, i - 2):i + 1])):
                    continue
                if p.numero != 1 and ws[i].top < 0.7 * alt:  # fora do carimbo
                    continue
                h = max(1.0, ws[i].bottom - ws[i].top)
                seg = [ws[i]]
                for j in range(i - 1, -1, -1):  # palavras contíguas à esquerda (mesma célula)
                    if seg[0].x0 - ws[j].x1 > 1.2 * h:
                        break
                    seg.insert(0, ws[j])
                for ant in p.linhas[max(0, k - 2):k][::-1]:  # continuação na linha de cima, mesma coluna
                    cima = [w for w in ant.palavras if w.x1 > seg[0].x0 - h and w.x0 < seg[-1].x1 + h
                            and 0 <= seg[0].top - w.bottom < 1.2 * h]
                    if cima:
                        seg = cima + seg
                        break
                nome = re.sub(r"^[^A-Za-z(]+", "", " ".join(w.texto for w in seg)).strip()
                if len(re.findall(r"[A-Za-z]{2,}", nome)) >= 3:
                    cont[nome] += 1
    if not cont:
        return ""
    melhor = max(cont, key=lambda n: (sum(c for m, c in cont.items() if m.endswith(n) or n.endswith(m)), len(n)))
    return melhor
