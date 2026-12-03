@echo off
rem Arranca la aplicacion local de metadatos ISO 19139 (crea el entorno la primera vez).
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Preparando el entorno por primera vez. Esto tarda unos minutos...
    py -3 -m venv .venv || python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)
".venv\Scripts\python.exe" -m metadatos_orto %*
goto :eof
:error
echo.
echo No se pudo preparar el entorno. Verifique que Python 3.10 o superior este instalado.
pause
exit /b 1
