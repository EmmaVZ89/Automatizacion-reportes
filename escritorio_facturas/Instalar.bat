@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto sin_python
python -c "import sys; assert sys.version_info >= (3,10)" >nul 2>nul
if errorlevel 1 goto sin_python
python -m venv .venv
if errorlevel 1 goto fallo
".venv\Scripts\python.exe" -m pip install -r requirements-facturas-escritorio.txt
if errorlevel 1 goto fallo
echo Instalacion terminada. Abri Iniciar descarga de facturas.vbs.
pause
exit /b 0
:sin_python
echo Necesitas Python 3.10 o posterior. Tambien podes usar el paquete ejecutable de Windows.
pause
exit /b 1
:fallo
echo No se pudo completar la instalacion. Revisa tu conexion y los permisos de esta carpeta.
pause
exit /b 1
