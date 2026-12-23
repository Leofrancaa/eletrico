"""Leitura de diagramas em DWG/DXF (AutoCAD, AutoCAD Electrical, EPLAN exportado...).

- DXF: lido direto pelo ezdxf.
- DWG: formato fechado; é convertido para DXF pelo ODA File Converter (gratuito, roda offline)
  e depois lido pelo ezdxf. Procura o conversor em: pasta 'oda' ao lado do .exe/projeto,
  variável de ambiente ODA_FILE_CONVERTER e instalações em C:\\Program Files\\ODA.

Saída: o mesmo Documento usado para PDF, para as regras funcionarem sem mudança.
- Model space = página 1; cada layout (paper space) com texto vira uma página a mais.
- Textos (TEXT, MTEXT, atributos visíveis, textos dentro de blocos, cotas, tabelas) viram
  Palavras com coordenadas na mesma convenção do PDF (y cresce para baixo) e escala
  normalizada (altura típica do texto ≈ 8 unidades, como fonte de ~8 pt no PDF).
- Atributos de blocos (TAG, DESC, MFG, CAT... do AutoCAD Electrical, inclusive os invisíveis)
  formam a página 0 'componentes': se houver fabricante/código, ela conta como lista de peças.
"""
from __future__ import annotations

import glob
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from statistics import median

from .extracao import Documento, Linha, Pagina, Palavra, _agrupar_linhas
from .i18n import t

EXTENSOES = (".dwg", ".dxf")
ALTURA_ALVO = 8.0          # altura de texto normalizada (≈ fonte do PDF em pt)
PROFUNDIDADE_MAX = 8       # blocos dentro de blocos
_CJK = re.compile(r"[\u2e80-\u9fff\uff00-\uffef]")

# atributos de componente (AutoCAD Electrical e variações usuais de fornecedores)
_ATR_TAG = re.compile(r"^(tag\d*|tagstrip|item|ref|refdes|位号|代号)$", re.I)
_ATR_DESC = re.compile(r"^(desc\d*|description|descricao|名称|描述)$", re.I)
_ATR_MFG = re.compile(r"^(mfg|manufacturer|fabricante|maker|brand|厂家|品牌|制造商)$", re.I)
_ATR_CAT = re.compile(r"^(cat|catalog|part_?no|partnumber|codigo|model|modelo|型号|订货号|规格)$", re.I)


def eh_cad(caminho: str | Path) -> bool:
    return Path(caminho).suffix.lower() in EXTENSOES


# ---------------------------------------------------------------- ODA File Converter
def _base_app() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent


def localizar_oda() -> Path | None:
    nome = "ODAFileConverter.exe" if os.name == "nt" else "ODAFileConverter"
    candidatos = [_base_app() / "oda" / nome]
    if os.environ.get("ODA_FILE_CONVERTER"):
        candidatos.insert(0, Path(os.environ["ODA_FILE_CONVERTER"]))
    if os.name == "nt":
        for raiz in {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")} - {""}:
            # versões mais novas primeiro (pastas 'ODAFileConverter 25.x.0')
            candidatos += [Path(p) for p in sorted(glob.glob(os.path.join(raiz, "ODA", "ODAFileConverter*", nome)), reverse=True)]
    else:
        achado = shutil.which("ODAFileConverter")
        if achado:
            candidatos.append(Path(achado))
    return next((c for c in candidatos if c.is_file()), None)


def _dwg_para_dxf(dwgs: list[Path], pasta_tmp: Path) -> dict[Path, Path]:
    """Converte vários DWG numa única chamada ao conversor. Devolve {dwg: dxf} dos que converteram."""
    exe = localizar_oda()
    if exe is None:
        raise RuntimeError(t("DWG files need the ODA File Converter (free, works offline). Install it, or put it in the "
                             "'oda' folder next to the analyzer, or save the drawing as DXF in AutoCAD."))
    entrada, saida = pasta_tmp / "in", pasta_tmp / "out"
    entrada.mkdir()
    saida.mkdir()
    # copia com nomes simples: o conversor trabalha por pasta + filtro e falha com alguns caracteres
    for k, dwg in enumerate(dwgs):
        shutil.copy2(dwg, entrada / f"d{k:03d}.dwg")
    args = [str(exe), str(entrada), str(saida), "ACAD2018", "DXF", "0", "1", "*.DWG"]
    kw = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0  # SW_HIDE: o conversor abriria uma janela
        kw = {"startupinfo": si, "creationflags": subprocess.CREATE_NO_WINDOW}
    subprocess.run(args, capture_output=True, timeout=600 + 60 * len(dwgs), check=False, **kw)
    out = {}
    for k, dwg in enumerate(dwgs):
        dxf = saida / f"d{k:03d}.dxf"
        if dxf.exists():
            out[dwg] = dxf
    if not out:
        erro = next(iter(saida.glob("*.err")), None)
        detalhe = erro.read_text(errors="replace").strip()[:300] if erro else ""
        raise RuntimeError(t("ODA File Converter could not convert the DWG{d}.", d=f" ({detalhe})" if detalhe else ""))
    return out


def _ler_dxf(caminho: Path):
    import ezdxf
    from ezdxf import recover
    try:
        return recover.readfile(caminho)  # tolera DXF de fornecedor com pequenos erros
    except ezdxf.DXFStructureError:
        raise RuntimeError(t("Invalid or damaged DXF file."))


# ---------------------------------------------------------------- textos
@dataclass
class _Texto:
    texto: str
    x: float          # canto esquerdo da linha de base (unidades do desenho)
    y: float          # linha de base
    h: float          # altura do texto
    rot: float        # graus
    w: float          # largura estimada


@lru_cache(maxsize=64)
def _medidor(fonte: str):
    try:
        from ezdxf.fonts import fonts
        return fonts.make_font(fonte or "txt.shx", 1.0)
    except Exception:
        return None


def _fonte_de(e) -> str:
    try:
        return e.doc.styles.get(e.dxf.get("style", "Standard")).dxf.font
    except Exception:
        return "txt.shx"


def _largura(s: str, h: float, fonte: str = "txt.shx") -> float:
    """Largura do texto com a mesma fonte que o ezdxf usa para desenhar (o destaque do recorte bate com a imagem)."""
    m = _medidor(fonte)
    if m is not None:
        try:
            return m.text_width(s) * h
        except Exception:
            pass
    return sum((1.0 if _CJK.match(c) else 0.7) * h for c in s)


def _limpar(s: str) -> str:
    s = re.sub(r"%%[cC]", "Ø", s)
    s = re.sub(r"%%[dD]", "°", s)
    s = re.sub(r"%%[pP]", "±", s)
    s = re.sub(r"%%[uUoO]", "", s)
    return s.replace("\u00a0", " ").strip()


def _texto_simples(e) -> list[_Texto]:
    """TEXT / ATTRIB / ATTDEF."""
    try:
        s = _limpar(e.plain_text())
    except Exception:
        s = _limpar(e.dxf.get("text", ""))
    if not s:
        return []
    h = float(e.dxf.get("height", 2.5)) or 2.5
    rot = float(e.dxf.get("rotation", 0.0))
    w = _largura(s, h, _fonte_de(e)) * float(e.dxf.get("width", 1.0) or 1.0)
    x, y = e.dxf.insert.x, e.dxf.insert.y
    halign, valign = e.dxf.get("halign", 0), e.dxf.get("valign", 0)
    if (halign or valign) and e.dxf.hasattr("align_point"):
        ax, ay = e.dxf.align_point.x, e.dxf.align_point.y
        if halign in (3, 5):            # aligned / fit: insert..align_point é a linha de base inteira
            w = math.hypot(ax - x, ay - y) or w
        else:
            frac = {1: 0.5, 2: 1.0, 4: 0.5}.get(halign, 0.0)
            desce = {2: h / 2, 3: h}.get(valign, h / 2 if halign == 4 else 0.0)  # middle / top -> linha de base
            c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
            x, y = ax - frac * w * c + desce * s_, ay - frac * w * s_ - desce * c
    return [_Texto(s, x, y, h, rot, w)]


def _mtext(e) -> list[_Texto]:
    try:
        linhas = [_limpar(l) for l in e.plain_text(split=True)]
    except Exception:
        return []
    linhas = [l for l in linhas if l]
    if not linhas:
        return []
    h = float(e.dxf.get("char_height", 2.5)) or 2.5
    try:
        rot = float(e.get_rotation())
    except Exception:
        rot = float(e.dxf.get("rotation", 0.0))
    passo = 1.667 * h * float(e.dxf.get("line_spacing_factor", 1.0) or 1.0)
    fonte = _fonte_de(e)
    larg = max(_largura(l, h, fonte) for l in linhas)
    alto = h + passo * (len(linhas) - 1)
    ap = e.dxf.get("attachment_point", 1)
    dx = {1: 0, 2: -0.5, 3: -1}[(ap - 1) % 3 + 1] * larg
    dy = [0, alto / 2, alto][(ap - 1) // 3]          # do ponto de inserção até o topo do bloco
    c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    ix, iy = e.dxf.insert.x, e.dxf.insert.y
    out = []
    for k, l in enumerate(linhas):
        # deslocamento no sistema do texto: (dx, dy - h - k*passo) -> girado
        lx, ly = dx, dy - h - k * passo
        out.append(_Texto(l, ix + lx * c - ly * s_, iy + lx * s_ + ly * c, h, rot, _largura(l, h, fonte)))
    return out


@dataclass
class _Fonte:
    """Desenho de uma página + transformação página -> coordenadas do desenho (para recortar a imagem)."""
    cad: object
    layout: str
    xmin: float
    ymax: float
    k: float


@dataclass
class _Componente:
    bloco: str
    atributos: dict[str, str]


class _Coletor:
    def __init__(self, doc):
        self.textos: list[_Texto] = []
        self.componentes: list[_Componente] = []
        self._camadas_ocultas = {l.dxf.name.lower() for l in doc.layers if l.is_off() or l.is_frozen()}

    def _oculto(self, e) -> bool:
        return e.dxf.get("layer", "0").lower() in self._camadas_ocultas or bool(e.dxf.get("invisible", 0))

    def percorrer(self, entidades, nivel: int = 0):
        for e in entidades:
            try:
                self._entidade(e, nivel)
            except Exception:
                continue  # uma entidade estranha não derruba a leitura do desenho

    def _entidade(self, e, nivel):
        tipo = e.dxftype()
        if tipo in ("TEXT", "ATTRIB"):
            if not self._oculto(e) and not (tipo == "ATTRIB" and e.is_invisible):
                self.textos += _texto_simples(e)
        elif tipo == "MTEXT":
            if not self._oculto(e):
                self.textos += _mtext(e)
        elif tipo == "INSERT":
            if self._oculto(e):
                return
            atr = {}
            for a in e.attribs:
                self._entidade(a, nivel)
                valor = _limpar(a.dxf.get("text", ""))
                if valor:
                    atr[a.dxf.tag] = valor
            if atr:
                self.componentes.append(_Componente(e.dxf.name, atr))
            if nivel < PROFUNDIDADE_MAX:
                self.percorrer(e.virtual_entities(), nivel + 1)  # ATTDEF não entra: só os valores dos ATTRIB
        elif tipo in ("DIMENSION", "ARC_DIMENSION", "LARGE_RADIAL_DIMENSION", "LEADER", "MULTILEADER",
                      "MLEADER", "ACAD_TABLE", "ACAD_PROXY_ENTITY"):
            if not self._oculto(e) and nivel < PROFUNDIDADE_MAX and hasattr(e, "virtual_entities"):
                self.percorrer(e.virtual_entities(), nivel + 1)


# ---------------------------------------------------------------- conversão para Palavras
def _palavras(textos: list[_Texto], k: float, folha: tuple[float, float] | None = None) -> tuple[list[Palavra], float, float]:
    """Coordenadas do desenho (y para cima) -> convenção do PDF (y para baixo), escala k.
    folha = (xmin, ymax) do papel do layout: mantém a posição real na folha (carimbo embaixo)."""
    if not textos:
        return [], 0.0, 0.0
    ymax = max(tx.y + tx.h + abs(tx.w * math.sin(math.radians(tx.rot))) for tx in textos)
    xmin = min(tx.x - abs(tx.w * math.sin(math.radians(tx.rot))) for tx in textos)
    if folha:
        xmin, ymax = min(xmin, folha[0]), max(ymax, folha[1])
    out = []
    for tx in textos:
        rot = tx.rot % 360
        horizontal = min(rot, 360 - rot, abs(rot - 180)) <= 10
        if horizontal:
            # quebra em palavras, distribuindo a largura pelo número de caracteres
            total = max(1, len(tx.texto))
            top, bot = (ymax - (tx.y + tx.h)) * k, (ymax - tx.y) * k
            for m in re.finditer(r"\S+", tx.texto):
                x0 = tx.x + tx.w * m.start() / total
                x1 = tx.x + tx.w * m.end() / total
                out.append(Palavra(m.group(0), (x0 - xmin) * k, top, (x1 - xmin) * k, bot))
        else:
            # texto girado (ex.: rótulo vertical): mantém o rótulo inteiro numa palavra só
            c, s_ = math.cos(math.radians(tx.rot)), math.sin(math.radians(tx.rot))
            xs = [tx.x, tx.x + tx.w * c, tx.x - tx.h * s_, tx.x + tx.w * c - tx.h * s_]
            ys = [tx.y, tx.y + tx.w * s_, tx.y + tx.h * c, tx.y + tx.w * s_ + tx.h * c]
            out.append(Palavra(tx.texto, (min(xs) - xmin) * k, (ymax - max(ys)) * k,
                               (max(xs) - xmin) * k, (ymax - min(ys)) * k))
    return out, xmin, ymax


def _pagina_componentes(componentes: list[_Componente]) -> Pagina | None:
    linhas_txt, tem_peca = [], False
    for c in componentes:
        a = c.atributos

        def pegar(rx, a=a):
            return " ".join(v for kk, v in sorted(a.items()) if rx.match(kk))
        tag, desc, mfg, cat = pegar(_ATR_TAG), pegar(_ATR_DESC), pegar(_ATR_MFG), pegar(_ATR_CAT)
        tem_peca |= bool(mfg or cat)
        outros = " | ".join(f"{kk}={v}" for kk, v in a.items()
                            if not any(rx.match(kk) for rx in (_ATR_TAG, _ATR_DESC, _ATR_MFG, _ATR_CAT)))
        linhas_txt.append(" | ".join(x for x in (tag, desc, mfg, cat, outros) if x))
    if not linhas_txt:
        return None
    if tem_peca:
        linhas_txt.insert(0, "TAG | DESCRIPTION | MANUFACTURER | PART NUMBER | QTY")
    palavras, linhas = [], []
    for y, s in enumerate(dict.fromkeys(linhas_txt)):  # sem repetir componentes idênticos
        ws = [Palavra(tok, 0, y * 10.0, 0, y * 10.0 + 8) for tok in s.split()]
        palavras += ws
        linhas.append(Linha(ws))
    return Pagina(0, "bom_dwg" if tem_peca else "atributos_dwg", palavras, linhas)


def _limites_folha(layout) -> tuple[float, float] | None:
    """(xmin, ymax) do papel do layout, se definido."""
    try:
        (x0, y0), (x1, y1) = layout.get_paper_limits()
        if x1 > x0 and y1 > y0:
            return x0, y1
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- entrada
def _ler_desenho(cad, auditoria, caminho: Path) -> Documento:
    _fonte_cjk(cad)  # mesma fonte na medição do texto e no desenho do recorte
    doc = Documento(caminho, [], tipo="dwg" if caminho.suffix.lower() == ".dwg" else "dxf")
    if auditoria.has_errors:
        doc.avisos.append(t("The drawing had {n} structural error(s); it was read in recovery mode.", n=len(auditoria.errors)))
    espacos = [("Model", cad.modelspace())] + [(l.name, l) for l in cad.layouts if l.name != "Model"]
    coletados, componentes = [], []
    for nome, espaco in espacos:
        col = _Coletor(cad)
        col.percorrer(espaco)
        componentes += col.componentes
        if col.textos:
            coletados.append((nome, col.textos, _limites_folha(espaco) if nome != "Model" else None))
    alturas = [tx.h for _, ts, _ in coletados for tx in ts if tx.h > 0]
    k = ALTURA_ALVO / median(alturas) if alturas else 1.0
    for n, (nome, textos, folha) in enumerate(coletados, start=1):
        palavras, xmin, ymax = _palavras(textos, k, folha)
        doc.paginas.append(Pagina(n, "cad", palavras, _agrupar_linhas(palavras)))
        doc.folhas[n] = nome
        doc.cad_fontes[n] = _Fonte(cad, nome, xmin, ymax, k)
    doc.componentes = componentes  # usado ao juntar folhas de um projeto
    comp = _pagina_componentes(componentes)
    if comp:
        doc.paginas.insert(0, comp)
    if not coletados:
        doc.avisos.append(t("No text found in the drawing (it may contain only geometry or exploded text)."))
    return doc


def extrair_dwg(caminho: str | Path, progresso=None) -> Documento:
    """Um arquivo DWG/DXF. progresso(etapa, total, ocr=False) – mesma assinatura usada para o PDF."""
    caminho = Path(caminho)
    if progresso:
        progresso(1, 2, False)
    if caminho.suffix.lower() == ".dwg":
        with tempfile.TemporaryDirectory(prefix="eda_dwg_") as tmp:
            cad, auditoria = _ler_dxf(_dwg_para_dxf([caminho], Path(tmp))[caminho])
    else:
        cad, auditoria = _ler_dxf(caminho)
    if progresso:
        progresso(2, 2, False)
    return _ler_desenho(cad, auditoria, caminho)


def _ordem_natural(p: Path):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", p.name)]


def nome_projeto(caminhos: list[Path]) -> Path:
    """Caminho "virtual" do projeto: pasta dos arquivos + nome da pasta (os relatórios saem com esse nome)."""
    pasta = Path(caminhos[0]).parent
    return pasta / f"{pasta.name} ({len(caminhos)} {t('sheets')})"


def extrair_projeto(caminhos: list[str | Path], progresso=None) -> Documento:
    """Vários DWG/DXF (um por folha, como no AutoCAD Electrical / exportação do EPLAN) num documento só.
    As folhas seguem a ordem natural dos nomes (Drawing2 antes de Drawing10)."""
    caminhos = sorted((Path(c) for c in caminhos), key=_ordem_natural)
    total = len(caminhos) + 1
    proj = Documento(nome_projeto(caminhos), [], tipo="dwg" if any(c.suffix.lower() == ".dwg" for c in caminhos) else "dxf")
    componentes = []
    with tempfile.TemporaryDirectory(prefix="eda_dwg_") as tmp:
        dwgs = [c for c in caminhos if c.suffix.lower() == ".dwg"]
        if progresso:
            progresso(1, total, False)
        convertidos = _dwg_para_dxf(dwgs, Path(tmp)) if dwgs else {}
        for c in dwgs:
            if c not in convertidos:
                proj.avisos.append(t("{f}: could not be converted; left out of the analysis.", f=c.name))
        n = 0
        for k, c in enumerate(caminhos, start=2):
            if progresso:
                progresso(k, total, False)
            fonte = convertidos.get(c, c if c.suffix.lower() == ".dxf" else None)
            if fonte is None:
                continue
            try:
                d = _ler_desenho(*_ler_dxf(fonte), c)
            except Exception as e:
                proj.avisos.append(f"{c.name}: {type(e).__name__}: {e}")
                continue
            proj.avisos += [f"{c.name}: {a}" for a in d.avisos]
            componentes += d.componentes
            for p in d.paginas_pdf:
                layout = d.folhas.get(p.numero, "")
                if p.numero in d.cad_fontes:
                    proj.cad_fontes[n + 1] = d.cad_fontes[p.numero]
                n += 1
                p.numero = n
                proj.paginas.append(p)
                proj.folhas[n] = c.stem if len(d.folhas) == 1 else f"{c.stem} / {layout}"
    comp = _pagina_componentes(componentes)
    if comp:
        proj.paginas.insert(0, comp)
    return proj


# ---------------------------------------------------------------- recortes (imagem da evidência no relatório)
_FONTES_CJK = ("msyh.ttc", "msyh.ttf", "simhei.ttf", "simsun.ttc", "NotoSansCJK-Regular.ttc", "NotoSansSC-Regular.otf")


def _fonte_cjk(cad):
    """Fontes SHX chinesas (gbcbig.shx...) não vêm no Windows: sem isso o texto chinês sai como quadradinhos.
    Troca a fonte dos estilos de texto (só no desenho em memória) por uma TTF com chinês, se houver no PC."""
    if getattr(cad, "_eda_cjk", False):
        return
    cad._eda_cjk = True
    try:
        from ezdxf.fonts import fonts
        fonte = next((n for n in _FONTES_CJK if fonts.font_manager.has_font(n)), None)
        if not fonte:
            return
        for st in cad.styles:
            st.dxf.font = fonte
            st.dxf.bigfont = ""
    except Exception:
        pass


class Recortador:
    """Renderiza cada folha uma vez (ezdxf + matplotlib) e recorta em volta da evidência.
    Sem matplotlib instalado, recortar() devolve None e o relatório sai sem imagem."""

    def __init__(self, doc: Documento):
        self.doc = doc
        self._figs = {}

    def _figura(self, pagina: int):
        if pagina in self._figs:
            return self._figs[pagina]
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
        f = self.doc.cad_fontes[pagina]
        _fonte_cjk(f.cad)
        layout = f.cad.modelspace() if f.layout == "Model" else f.cad.layouts.get(f.layout)
        fig = plt.figure(figsize=(8, 4))
        ax = fig.add_axes([0, 0, 1, 1])
        cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR)
        Frontend(RenderContext(f.cad), MatplotlibBackend(ax), config=cfg).draw_layout(layout, finalize=True)
        ax.set_axis_off()
        self._figs[pagina] = (fig, ax, f)
        return self._figs[pagina]

    def recortar(self, pagina: int, bbox, mx: float = 150, my: float = 70) -> str | None:
        if pagina not in self.doc.cad_fontes:
            return None
        try:
            import base64
            import io
            from matplotlib.patches import Rectangle
            fig, ax, f = self._figura(pagina)
        except Exception:
            return None
        x0, top, x1, bot = bbox
        # página -> desenho (inverso de _palavras)
        X0, X1 = x0 / f.k + f.xmin, x1 / f.k + f.xmin
        Y0, Y1 = f.ymax - bot / f.k, f.ymax - top / f.k
        mX, mY = mx / f.k, my / f.k
        ax.set_xlim(X0 - mX, X1 + mX)
        ax.set_ylim(Y0 - mY, Y1 + mY)
        ax.set_aspect("equal", adjustable="datalim")
        larg, alt = (X1 - X0) + 2 * mX, (Y1 - Y0) + 2 * mY
        fig.set_size_inches(8, max(2.0, min(6.0, 8 * alt / larg)))
        pad = 3 / f.k
        marca = Rectangle((X0 - pad, Y0 - pad), X1 - X0 + 2 * pad, Y1 - Y0 + 2 * pad,
                          facecolor=(1, 0.77, 0, 0.27), edgecolor=(0.78, 0.2, 0.17), linewidth=2, zorder=1000)
        ax.add_patch(marca)
        buf = io.BytesIO()
        try:
            fig.savefig(buf, format="png", dpi=110, facecolor="white")
        finally:
            marca.remove()
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    def fechar(self):
        try:
            import matplotlib.pyplot as plt
            for fig, _, _ in self._figs.values():
                plt.close(fig)
        except Exception:
            pass
        self._figs.clear()
