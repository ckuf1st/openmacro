@echo off
setlocal
cd /d "%~dp0"

rem ---- Build the portable package -------------------------------------------
rem Produces dist\OpenMacro-portable\ with:
rem   OpenMacro.exe        (onefile, asInvoker - never asks for administrator)
rem   tesseract\           (tesseract.exe + DLLs, used when Tesseract is not installed)
rem   tessdata\            (por/eng/osd, also embedded inside the exe)
rem   README.md, LICENSE
rem Config is written to OpenMacro.config.json next to the exe when that folder
rem is writable; otherwise to %%APPDATA%%\OpenMacro\config.json.

if not exist dist\OpenMacro.exe (
  echo dist\OpenMacro.exe not found - run build_exe.bat first.
  exit /b 1
)

if exist dist\OpenMacro-portable rmdir /s /q dist\OpenMacro-portable
mkdir dist\OpenMacro-portable
mkdir dist\OpenMacro-portable\tesseract

copy /y dist\OpenMacro.exe dist\OpenMacro-portable\ >nul
copy /y README.md dist\OpenMacro-portable\ >nul
copy /y LICENSE dist\OpenMacro-portable\ >nul
xcopy /y /q tessdata\*.traineddata dist\OpenMacro-portable\tessdata\ >nul

set "TESSDIR=%ProgramFiles%\Tesseract-OCR"
if exist "%TESSDIR%\tesseract.exe" (
  copy /y "%TESSDIR%\tesseract.exe" dist\OpenMacro-portable\tesseract\ >nul
  copy /y "%TESSDIR%\*.dll" dist\OpenMacro-portable\tesseract\ >nul
) else (
  echo WARNING: %TESSDIR%\tesseract.exe not found - tesseract\ folder will be incomplete.
)

if exist dist\OpenMacro-portable.zip del /q dist\OpenMacro-portable.zip
powershell -NoProfile -Command "Compress-Archive -Path 'dist\OpenMacro-portable\*' -DestinationPath 'dist\OpenMacro-portable.zip' -Force"

echo Portable package ready: dist\OpenMacro-portable\  (zip: dist\OpenMacro-portable.zip)
