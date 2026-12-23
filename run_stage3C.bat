@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -3 charisma_stage3C_bubble_price.py
) else (
    python charisma_stage3C_bubble_price.py
)
echo.
pause
