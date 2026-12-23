@echo off
setlocal
rem Creates a private Python environment here and installs Varikal into it.
cd /d "%~dp0"

set "PY="
for %%V in (3.12 3.13 3.11 3.10) do if not defined PY py -%%V -c "pass" >nul 2>nul && set "PY=py -%%V"
if not defined PY python -c "import sys; sys.exit(not (3,10) <= sys.version_info[:2] <= (3,13))" >nul 2>nul && set "PY=python"
if not defined PY goto nopython

%PY% -m venv .venv || goto failed
set "VPY=.venv\Scripts\python.exe"
%VPY% -m pip install --upgrade pip
%VPY% -m pip install -r requirements.txt || goto failed

rem On Windows the ordinary PyTorch download has no GPU support, so NVIDIA users get the CUDA one.
rem Torch and torchaudio are a matched pair: newer CUDA folders have no torchaudio for Windows.
where nvidia-smi >nul 2>nul || goto speech
%VPY% -m pip install torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu128
if errorlevel 1 echo The GPU version of PyTorch could not be installed. The processor will be used.

:speech
%VPY% -m pip install -r requirements-ml.txt || goto failed

echo.
%VPY% -m varikal.ml.device
echo.
echo Done. Double-click run.bat to start Varikal.
pause
exit /b 0

:nopython
echo Python 3.10 to 3.13 is needed. Get it from https://www.python.org/downloads/
pause
exit /b 1

:failed
echo.
echo Something could not be installed. The reason is a few lines up.
pause
exit /b 1
