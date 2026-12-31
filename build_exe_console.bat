@echo off
setlocal
cd /d "%~dp0"
echo === Building OpenMacro_console.exe (debug console) ===
python -m PyInstaller --noconfirm --clean --onefile --console --name OpenMacro_console ^
  --icon "assets\openmacro.ico" --version-file "version_info.txt" ^
  --add-data "tessdata;tessdata" ^
  --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 ^
  --hidden-import PIL.ImageGrab ^
  --collect-submodules cv2 ^
  --exclude-module tensorflow --exclude-module torch --exclude-module torchvision ^
  --exclude-module scipy --exclude-module sklearn --exclude-module pandas ^
  --exclude-module matplotlib --exclude-module sympy --exclude-module numba ^
  --exclude-module llvmlite --exclude-module pyarrow --exclude-module av ^
  --exclude-module skimage --exclude-module h5py --exclude-module yt_dlp ^
  --exclude-module Crypto --exclude-module mutagen --exclude-module sqlalchemy ^
  --exclude-module aiohttp --exclude-module shapely --exclude-module onnxruntime ^
  --exclude-module IPython --exclude-module jupyter --exclude-module pytest ^
  --exclude-module numba --exclude-module PIL.ImageQt ^
  openmacro.py
if errorlevel 1 (
  echo BUILD FAILED
  exit /b 1
)
echo.
echo Build OK: dist\OpenMacro_console.exe
for %%F in (dist\OpenMacro.exe) do echo Size: %%~zF bytes
