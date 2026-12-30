@echo off
setlocal
set "HERE=%~dp0"
set "VENV=%~dp0.venv"
"%VENV%\Scripts\python.exe" -c "import uvicorn" >nul 2>&1 && fc /b "%HERE%requirements.txt" "%VENV%\installed.txt" >nul 2>&1 && goto run
where py >nul 2>&1 && (set "PY=py -3") || (set "PY=python")
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" || (
  echo Python 3.11 or newer is needed: https://www.python.org/downloads/
  goto end
)
echo Installing...
%PY% -m venv --clear "%VENV%" || goto end
"%VENV%\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r "%HERE%requirements.txt" || goto end
copy /y "%HERE%requirements.txt" "%VENV%\installed.txt" >nul
:run
"%VENV%\Scripts\python.exe" "%HERE%nas_tidy.py" %*
:end
if errorlevel 1 pause
