@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==========================================
echo   Bilibili Video Parser (subtitle + summary)
echo ==========================================
set /p URL=Enter Bilibili URL or BV id: 
if "%URL%"=="" (
    echo No input, exit.
    pause
    exit /b 1
)
python "%~dp0cli.py" "%URL%" --summary
echo.
echo Output folder: D:\bilibili解析
pause
