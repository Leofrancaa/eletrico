@echo off
REM Builds the offline distribution package: dist\ElectricalDiagramAnalyzer\ and dist\ElectricalDiagramAnalyzer.zip
REM Run once, from the project root, on a Windows PC with Python and internet access.
cd /d "%~dp0"

python -m pip install -r requirements.txt pyinstaller || goto :error

REM Stops here if any source file does not compile with this Python (PyInstaller would silently leave it out)
python -m compileall -q analisador app_gui.py || goto :error

python -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name ElectricalDiagramAnalyzer ^
  --add-data "dados\requisitos.json;dados" ^
  --add-data "dados\requisitos_i18n.json;dados" ^
  --add-data "ui\index.html;ui" ^
  --collect-all webview --collect-all pythonnet --collect-all clr_loader ^
  --collect-all pypdfium2 --collect-all pypdfium2_raw --collect-all ezdxf --hidden-import matplotlib.backends.backend_agg ^
  --exclude-module paddleocr --exclude-module paddle ^
  app_gui.py || goto :error

set PKG=dist\ElectricalDiagramAnalyzer
xcopy /y /i /q dados\requisitos.json "%PKG%\dados\" >nul
xcopy /y /i /q dados\requisitos_i18n.json "%PKG%\dados\" >nul
copy /y README.txt "%PKG%\" >nul

if exist vendor\webview2\msedgewebview2.exe (
  echo Including portable WebView2...
  xcopy /e /i /y /q vendor\webview2 "%PKG%\webview2" >nul
) else (
  echo [warning] vendor\webview2 not found: PCs without WebView2 installed will not open the interface.
)
if exist vendor\tesseract\tesseract.exe (
  echo Including portable Tesseract ^(OCR^)...
  xcopy /e /i /y /q vendor\tesseract "%PKG%\tesseract" >nul
) else (
  echo [warning] vendor\tesseract not found: scanned PDFs will not be read.
)
if exist vendor\oda\ODAFileConverter.exe (
  echo Including ODA File Converter ^(DWG^)...
  xcopy /e /i /y /q vendor\oda "%PKG%\oda" >nul
) else (
  echo [warning] vendor\oda not found: DWG files need the ODA File Converter installed on each PC ^(DXF works without it^).
)

powershell -NoProfile -Command "Compress-Archive -Path '%PKG%\*' -DestinationPath 'dist\ElectricalDiagramAnalyzer.zip' -Force" || goto :error

echo.
echo OK: package at dist\ElectricalDiagramAnalyzer.zip
echo Distribute the .zip; users extract it and open ElectricalDiagramAnalyzer.exe.
pause
exit /b 0

:error
echo.
echo Failed to build the package.
pause
exit /b 1
