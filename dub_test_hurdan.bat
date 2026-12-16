@echo off
chcp 65001 >nul
if "%~1"=="" (echo Kinogoo ene file deer chirj tavina uu. & pause & exit /b)
py -3.11 "%~dp0kino_dub.py" "%~1" --start 600 --duration 600 --mode duck
pause
