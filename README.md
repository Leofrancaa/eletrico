# Electrical Diagram Analyzer – NR-12 / NR-10 / IEC 60204-1

Version 1.5.0 · Conceived by Janecleide Borges Cardoso · Developed by Leonardo Franca Almeida Silva

Reads the electrical diagram PDF, checks it against the standards base `docs/Base normativa NR-10 NR-12.xlsx`
(NR-10 and NR-12 compliance reports, supported by IEC 60204-1 and ABNT NBR 5410) and produces a report (HTML + XLSX) with the
weighted compliance percentage (overall, NR-10 and NR-12), non-compliances, page-level evidence and the ready-to-insert
**Technical Agreement** text for every requirement not demonstrated in the diagram.
Everything runs locally; AI is optional and local (Ollama).

## Setup on a new machine
Requirements: Windows 10/11 64-bit, Python 3.9+ (tested up to 3.13), Git.

```bat
git clone https://github.com/Leofrancaa/eletrico.git
cd eletrico
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app_gui.py
```

- Interface (`app_gui.py`) needs Windows + WebView2. On Linux/macOS use the command line below.
- Supplier diagrams are **not** in the repository (confidential): copy the PDFs to the new machine yourself.
- Optional: local AI → install [Ollama](https://ollama.com) and run `ollama pull qwen2.5vl:7b`.
- Optional: scanned PDFs → Tesseract (see `vendor\tesseract\` below).
- To generate the `.exe` package for other PCs: `build_exe.bat`.

## Offline distribution (all PCs, no internet)
Build the package once, on a PC with Python and internet: `build_exe.bat`
→ `dist\ElectricalDiagramAnalyzer.zip`. Users extract it and open `ElectricalDiagramAnalyzer.exe`; no Python or internet needed.

The package is a folder (onedir), not a single .exe: it starts faster and is not unpacked into `%TEMP%`, which corporate antivirus often blocks.

Optional components, placed in `vendor\` before building and copied into the package:

| Folder | When to include | How to get it |
|---|---|---|
| `vendor\webview2\` | If some PCs lack WebView2 (old/LTSC Windows 10). Windows 11 and updated Windows 10 already have it. | Download **WebView2 Runtime – Fixed Version x64** (.cab) from Microsoft and extract: `expand file.cab -F:* vendor\tmp`; move the contents of the inner folder (the one with `msedgewebview2.exe`) to `vendor\webview2\`. ~180 MB. |
| `vendor\tesseract\` | To read scanned PDFs (no text layer). | Install Tesseract (UB Mannheim build) with the `por` and `chi_sim` languages and copy `C:\Program Files\Tesseract-OCR` to `vendor\tesseract\`. |

Checklist: `dados\requisitos.json` sits next to the .exe and can be replaced without rebuilding.
Target PCs: Windows 10/11 64-bit (.NET Framework 4.6.2+, included in Windows 10/11).

Run without building: `python app_gui.py`.

## Command line
```bash
pip install -r requirements.txt
python -m analisador "path/to/diagram.pdf"                                    # reports in ./reports
python -m analisador diagrams/*.pdf --ia --modelo qwen2.5vl:7b --idioma pt   # local AI, language en|pt|zh
python scripts/gerar_requisitos.py                                              # after editing the spreadsheet (EN texts)
python scripts/gerar_traducoes.py                                               # then regenerate the PT/ZH texts
```

## How it works
| Step | File | What it does |
|---|---|---|
| Checklist | `scripts/gerar_requisitos.py` → `dados/requisitos.json` | Reads the `Base normativa` sheet (one row per requirement, by ID) and the `Parâmetros` sheet (customer values such as prospective short-circuit current and minimum IP, inserted into the TA texts and used by the rules). Tags each ID with its verification type: `regra` (rule, 37), `termos` (generic search with the sheet's PT/EN/ZH regex, 40), `ia` (AI/human, 7), `documento` (document, 20), `campo` (on site, 14), plus applicability, severity/weight and compliance report (NR-10/NR-12). EN/ZH texts: `scripts/traducao_base.py`; PT comes from the sheet (`scripts/gerar_traducoes.py`). |
| Extraction | `analisador/extracao.py` | Vector PDF: text + coordinates (pdfplumber ≥ 0.11; rotated labels are read in the right direction). Page without text: OCR (PaddleOCR or Tesseract). Supplier name from the title block. |
| Lexicon | `analisador/lexico.py` | PT/EN/ZH terms (e.g. `急停`, `E-STOP`, `parada de emergência`). **Tune here for new suppliers.** |
| Rules | `analisador/regras.py` | Deterministic checks (PE size vs Table 1, IP ≥ customer minimum, SCCR and breaking capacity vs prospective short-circuit current, 50/60 Hz, operator interface ≤ 25 VAC / 60 VDC, RCD on sockets, SPD, safety relay, STO, button colors, language, BOM...) and the generic `termos` search. |
| AI | `analisador/ia.py` | `ia` items: sends the requirement + text + one page image (max 1280 px) to a local vision model via Ollama. The AI is a review aid only: it points to the page with related content ("where to look"), flags possible issues or reports nothing conclusive. It never declares compliance and is outside the percentage — tested with qwen2.5vl:7b, its "compliant" answers quoted real but unrelated text. After 3 consecutive Ollama failures the AI is skipped and the error is shown. |
| Report | `analisador/relatorio.py` | Self-contained HTML + filterable XLSX, with the action per status (non-compliant → ART team; insufficient evidence → supplier). Each non-compliance shows Found × Required and an excerpt of the diagram with the evidence highlighted; ready-to-copy texts for the ART team and the supplier (also as Excel sheets); print / save as PDF. |
| Interface | `app_gui.py` + `ui/index.html` + `build_exe.bat` | Native window with an HTML interface (pywebview/WebView2, no server); packaged with PyInstaller. Drag and drop, real progress, local AI status checked at startup, batch summary. |

## Statuses
- **Compliant / Non-compliant**: decided by a rule with page evidence (never by the AI).
- **Insufficient evidence**: the diagram does not demonstrate the item. Counts against the percentage.
- **Human review**: requires interpreting the drawing.
- **Document required / Inspection required**: outside what the diagram can show; listed to request from the supplier.
- **Not applicable**: feature not detected (e.g. no sockets → the RCD item does not apply).

`% = Σ weight(compliant) ÷ Σ weight(compliant + non-compliant + insufficient evidence)`, with weights by severity
(Critical 5 · High 3 · Medium 2 · Low 1), shown overall and separately for NR-10 and NR-12. A critical item without evidence
is flagged: the NR-10/NR-12 compliance report cannot be issued until it is demonstrated.

## Technical Agreement text
Every item that is non-compliant, lacks evidence, or needs a document or inspection produces its technical clause
(column *Texto técnico para o Technical Agreement* of the spreadsheet, in the report language), preceded by the general
clauses (sheet *Cláusulas gerais TA*). It appears in the HTML report (copy button) and in the *Technical Agreement* sheet of the XLSX.
Customer parameters (prospective short-circuit current, earthing system, minimum IP...) are edited in the interface
(**Options › Customer parameters**) and saved in `%LOCALAPPDATA%\ElectricalDiagramAnalyzer\parametros.json`; the
*Parâmetros* sheet only holds the defaults. They are filled in when the report is generated (no need to regenerate the
JSON files). Undefined parameters show as `____` and the report warns which ones are missing.
NR-10: the new wording (Portaria MTE 737/2026) takes effect on 01/06/2027; references to both wordings are included.
Non-compliance is only flagged with positive evidence (e.g. `3x10+1x6`); missing text gives "insufficient evidence",
except where the TA explicitly requires the item (SPD, emergency stop). A missing parts list is "insufficient evidence" (request the BOM from the supplier).

## Known limitations
- Rules read text; they do not follow wiring in the drawing (e.g. whether the E-stop is in series with the safety relay). That is left to AI/review.
- Colors drawn only graphically (a red button without the word "red") are not read from text.
- Cable sizes are only checked when written as `n x mm²` / `3x16+1x16`.

## Tests
```bat
pip install -r requirements-dev.txt
python -m pytest -q tests
```
`tests/` uses synthetic documents (no PDFs): consistency of the generated base, rules (including false positives found
on real supplier diagrams, e.g. `PLC` read as *PL c*, `STO` inside *pistola*, `HZ` and `50` in separate table cells),
weighted percentage, Technical Agreement text in the 3 languages and the HTML/XLSX reports.
