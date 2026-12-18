@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Kino dub: suulgalt ===
where py >nul 2>nul || (echo Python oldsongui. python.org-oos Python 3.11 tataj suulgaad "Add python.exe to PATH"-iig chagtlaarai. & pause & exit /b)
where ffmpeg >nul 2>nul || winget install -e --id Gyan.FFmpeg --source winget --accept-source-agreements --accept-package-agreements
if not exist "%ProgramFiles%\VideoLAN\VLC\vlc.exe" winget install -e --id VideoLAN.VLC --source winget --accept-source-agreements --accept-package-agreements
py -3.11 -m pip install --upgrade pip
py -3.11 -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
py -3.11 -m pip install demucs==4.0.1 soundfile faster-whisper anthropic edge-tts numpy pillow customtkinter==6.0.0 python-vlc yt-dlp rapidocr_onnxruntime telethon qrcode
echo.
call "%~dp0shirend_tavih.bat"
echo Duuslaa. Shireen deer "CineGo Studi" gesen tovch uussen.
pause
