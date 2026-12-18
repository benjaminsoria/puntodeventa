@echo off
REM Diagnostico paso a paso de la impresora de tickets (LPT1).
REM Cierre el punto de venta antes de ejecutarlo.
cd /d "%~dp0"
if exist "C:\Python34\python.exe" (
    "C:\Python34\python.exe" diagnostico_impresora.py LPT1
) else (
    python diagnostico_impresora.py LPT1
)
pause
