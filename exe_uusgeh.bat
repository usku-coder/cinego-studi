@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === CineGo Studi.exe beltgej baina ===
py -3.11 -m pip install --quiet pyinstaller
py -3.11 -m PyInstaller --noconfirm --onefile --noconsole --name "CineGo Studi" --icon "%~dp0cinego.ico" --distpath "%~dp0." --workpath "%TEMP%\cinego_build" --specpath "%TEMP%\cinego_build" "%~dp0launcher.py"
if exist "%~dp0CineGo Studi.exe" (
  powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\CineGo Studi.lnk'); $s.TargetPath='%~dp0CineGo Studi.exe'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0CineGo Studi.exe,0'; $s.Save()"
  echo.
  echo Duuslaa! "CineGo Studi.exe" ene havtsand, shireen deer tovch uuslee.
) else (
  echo Aldaa garlaa. Deerh bichverijn zurgiig yavuulna uu.
)
pause
