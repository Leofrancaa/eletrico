ELECTRICAL DIAGRAM ANALYZER – NR-12 / NR-10 / IEC 60204-1

How to use
1. Extract this whole folder anywhere (e.g. C:\Tools\ElectricalDiagramAnalyzer).
   Do not run it from inside the .zip.
2. Open ElectricalDiagramAnalyzer.exe.
3. Click "Add diagrams" (or drag the PDF, DWG or DXF files into the window) and click "Analyze".
   The result shows up in the window. The full report (HTML + Excel) is saved in the
   "reports" folder next to each diagram; use "Print / Save as PDF" in the report to send it.
   DWG files need the free ODA File Converter (included in the "oda" folder when available,
   or installed on the PC). DXF files need nothing extra.

Works without internet. No file leaves the computer.
Requirements: Windows 10 or 11, 64-bit. Nothing to install, no Python needed.

If it does not open
- "Windows protected your PC" warning: click "More info" > "Run anyway"
  (the program is not digitally signed). If IT blocks it, ask them to allow the folder.
- WebView2 message: use the package that includes the "webview2" folder, or ask IT to install
  the "Microsoft Edge WebView2 Runtime".
- Other errors: send the startup_error.log file (created in this folder) to the tool owner.

Requirements checklist
- dados\requisitos.json and dados\requisitos_i18n.json are the requirements used in the analysis
  (generated from the standards base spreadsheet). To update them, replace both files; no reinstall needed.

Conceived by Janecleide Borges Cardoso. Developed by Leonardo Franca Almeida Silva.
