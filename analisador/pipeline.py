"""Análise de um diagrama (PDF, DWG ou DXF) de ponta a ponta (usado pela CLI e pela interface gráfica)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .avaliacao import avaliar, indicadores
from .dwg import eh_cad, extrair_dwg, extrair_projeto, nome_projeto
from .extracao import anexar_bom, extrair_pdf
from .i18n import t
from .relatorio import fornecedor, gerar_html, gerar_xlsx


@dataclass
class ResultadoArquivo:
    pdf: Path
    html: Path
    xlsx: Path
    ind: dict
    avisos: list[str] = field(default_factory=list)
    itens: list = field(default_factory=list)  # ItemAvaliado
    fornecedor: str = ""
    paginas: int = 0

    def resumo(self) -> str:
        c = self.ind["contagem"]
        pct = "—" if self.ind["percentual"] is None else f"{self.ind['percentual']:.0f}%"
        return t("{nome}: {pct} compliance ({n} items identified) · {nc} non-compliant ({crit} critical) · "
                 "{ei} not identified (ART team)", nome=self.pdf.name, pct=pct, n=self.ind["avaliados"],
                 nc=c.get("NAO_CONFORME", 0), crit=self.ind["nc_criticos"], ei=c.get("EVIDENCIA_INSUFICIENTE", 0))


def analisar_pdf(pdf: Path | list[Path], saida: Path, requisitos: list[dict], bom: Path | None = None,
                 ia=None, usar_ocr: bool = True, progresso=None) -> ResultadoArquivo:
    """pdf: um PDF/DWG/DXF, ou uma lista de DWG/DXF (uma folha por arquivo) analisada como um projeto só.
    progresso(fracao 0–1, mensagem) alimenta a barra da interface."""
    projeto = [Path(p) for p in pdf] if isinstance(pdf, (list, tuple)) else None
    if projeto is not None and len(projeto) == 1:
        pdf, projeto = projeto[0], None
    if projeto:
        pdf = nome_projeto(projeto)
    pdf, saida = Path(pdf), Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    avisar = progresso or (lambda f, m: None)
    com_ia = ia is not None and getattr(ia, "disponivel", False)
    w_ext = 0.30 if com_ia else 0.85  # com IA, a maior parte do tempo vai para ela

    def p_ext(i, n, ocr):
        avisar(w_ext * (i - 1) / n, t("Reading scanned page (OCR) {i} of {n}" if ocr else "Reading page {i} of {n}", i=i, n=n))

    def p_cad(i, n, _ocr):
        if projeto:
            if i == 1:
                msg = t("Converting the DWG") if any(p.suffix.lower() == ".dwg" for p in projeto) else t("Reading the drawing")
            else:
                msg = t("Reading sheet {i} of {n}", i=i - 1, n=n - 1)
        else:
            msg = t("Converting the DWG" if i == 1 and pdf.suffix.lower() == ".dwg" else "Reading the drawing")
        avisar(w_ext * (i - 1) / n, msg)

    def p_ia(k, n):
        avisar(w_ext + 0.15 * (k - 1) / n, t("Local AI: item {k} of {n}", k=k, n=n))

    def p_busca(k, n, confirmando):
        ini, fim = (0.75, 0.95) if confirmando else (w_ext + 0.15, 0.75)
        avisar(ini + (fim - ini) * (k - 1) / n,
               t("Local AI: checking finding {k} of {n}" if confirmando else
                 "Local AI: searching for the items not identified, part {k} of {n}", k=k, n=n))

    if projeto:
        doc = extrair_projeto(projeto, progresso=p_cad)
    elif eh_cad(pdf):
        doc = extrair_dwg(pdf, progresso=p_cad)
    else:
        doc = extrair_pdf(pdf, usar_ocr=usar_ocr, progresso=p_ext)
    if bom:
        anexar_bom(doc, bom)
    avisar(w_ext, t("Checking the requirements"))
    ctx, itens = avaliar(doc, requisitos, ia, progresso=p_ia, progresso_busca=p_busca)
    avisar(0.95, t("Writing the report"))
    base = saida / f"report_{pdf.stem}"
    html, xlsx = Path(f"{base}.html"), Path(f"{base}.xlsx")
    gerar_html(ctx, itens, html)
    gerar_xlsx(ctx, itens, xlsx)
    avisar(1.0, t("Done"))
    return ResultadoArquivo(pdf, html, xlsx, indicadores(itens), list(doc.avisos), itens,
                            fornecedor(ctx), len(doc.paginas_pdf))


analisar_arquivo = analisar_pdf  # nome neutro: aceita .pdf, .dwg e .dxf
