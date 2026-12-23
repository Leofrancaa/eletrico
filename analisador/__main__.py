"""CLI.

  python -m analisador diagrama.pdf|.dwg|.dxf [outro ...] [--bom bom.xlsx] [--saida relatorios] [--ia] [--idioma en|pt|zh]
"""
import argparse
import sys
from pathlib import Path

from .avaliacao import REQUISITOS_PADRAO, carregar_requisitos
from .pipeline import analisar_pdf


def main(argv=None):
    ap = argparse.ArgumentParser(prog="analisador", description="Standards compliance analysis (NR-12/NR-10/IEC 60204-1) of electrical diagrams")
    ap.add_argument("pdfs", nargs="+", type=Path, metavar="diagram", help="PDF, DWG or DXF files")
    ap.add_argument("--bom", type=Path, help="external BOM (xlsx/csv) – only with a single diagram")
    ap.add_argument("--requisitos", type=Path, default=REQUISITOS_PADRAO)
    ap.add_argument("--saida", type=Path, default=Path("reports"))
    ap.add_argument("--sem-ocr", action="store_true", help="do not run OCR on pages without text")
    ap.add_argument("--ia", action="store_true", help="use a local model (Ollama): 'ia' items + second reading of the items not identified")
    ap.add_argument("--modelo", help="Ollama model (default: the best one already downloaded)")
    ap.add_argument("--ollama", default="http://localhost:11434")
    ap.add_argument("--idioma", choices=("en", "pt", "zh"), default="en", help="report language")
    a = ap.parse_args(argv)
    from .i18n import definir
    definir(a.idioma)

    reqs = carregar_requisitos(a.requisitos)
    ia = None
    if a.ia:
        from .ia import AvaliadorIA
        ia = AvaliadorIA(a.modelo, a.ollama)
        if not ia.disponivel:
            print(f"[warning] {ia.motivo} AI items are left for human review.")
    for pdf in a.pdfs:
        r = analisar_pdf(pdf, a.saida, reqs, a.bom, ia, usar_ocr=not a.sem_ocr)
        print(r.resumo(), "->", r.html)
        for aviso in r.avisos:
            print("   [warning]", aviso)


if __name__ == "__main__":
    sys.exit(main())
