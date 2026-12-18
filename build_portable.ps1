# CineGo Studi — portable (Python-гүй) хувилбар бүтээх
$ErrorActionPreference = "Continue"
$dir = $PSScriptRoot
Set-Location $dir
$name = "CineGo Studi"
$out = Join-Path $dir "dist\$name"
$work = Join-Path $env:TEMP "cinego_portable"

Write-Host "=== 1/5 PyInstaller суулгаж байна ===" -ForegroundColor Cyan
py -3.11 -m pip install --quiet pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Host "pip алдаа" -ForegroundColor Red; exit 1 }

Write-Host "=== 2/5 Программыг багцалж байна (5-10 мин) ===" -ForegroundColor Cyan
$pyiArgs = @("--noconfirm", "--onedir", "--noconsole", "--name", $name,
  "--icon", (Join-Path $dir "cinego.ico"),
  "--distpath", (Join-Path $dir "dist"), "--workpath", $work, "--specpath", $work,
  "--add-data", "$(Join-Path $dir 'cinego.ico');.",
  "--hidden-import", "kino_dub", "--hidden-import", "cinego_tools", "--hidden-import", "kino_dub_gui",
  "--hidden-import", "player", "--hidden-import", "editor", "--hidden-import", "mnkeys", "--hidden-import", "logo_placer",
  "--hidden-import", "vlc", "--collect-submodules", "yt_dlp", "--collect-submodules", "telethon", "--hidden-import", "qrcode", "--hidden-import", "remote", "--hidden-import", "inapp", 
  "--collect-all", "customtkinter", "--collect-all", "edge_tts", "--collect-data", "certifi",
  "--collect-submodules", "anthropic",
  "--exclude-module", "torch", "--exclude-module", "torchaudio", "--exclude-module", "demucs",
  "--paths", $dir)
py -3.11 -m pip install --quiet -U yt-dlp rapidocr_onnxruntime telethon qrcode
foreach ($m in @("faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "rapidocr_onnxruntime")) {
  py -3.11 -c "import $m" 2>$null
  if ($LASTEXITCODE -eq 0) { $pyiArgs += @("--collect-all", $m) }
}
py -3.11 -m PyInstaller @pyiArgs (Join-Path $dir "main.py")
if (-not (Test-Path (Join-Path $out "$name.exe"))) { Write-Host "Exe үүссэнгүй — дээрх алдааны зургийг явуулна уу" -ForegroundColor Red; exit 1 }

Write-Host "=== 3/5 ffmpeg хуулж байна ===" -ForegroundColor Cyan
New-Item -ItemType Directory -Force (Join-Path $out "bin") | Out-Null
foreach ($t in @("ffmpeg", "ffprobe")) {
  $c = Get-Command "$t.exe" -ErrorAction SilentlyContinue
  if (-not $c) { Write-Host "$t олдсонгүй — install.bat-ийг ажиллуулна уу" -ForegroundColor Red; exit 1 }
  $src = $c.Source
  $item = Get-Item $src
  if ($item.LinkType -and $item.Target) { $src = @($item.Target)[0] }
  Copy-Item $src (Join-Path $out "bin\$t.exe") -Force
}

Write-Host "=== 4/5 VLC (видео тоглуулагч) хуулж байна ===" -ForegroundColor Cyan
$vlc = @("$env:ProgramFiles\VideoLAN\VLC", "${env:ProgramFiles(x86)}\VideoLAN\VLC") | Where-Object { Test-Path "$_\libvlc.dll" } | Select-Object -First 1
if ($vlc) {
  New-Item -ItemType Directory -Force (Join-Path $out "vlc") | Out-Null
  Copy-Item "$vlc\libvlc.dll", "$vlc\libvlccore.dll" (Join-Path $out "vlc") -Force
  Copy-Item "$vlc\plugins" (Join-Path $out "vlc\plugins") -Recurse -Force
} else { Write-Host "VLC олдсонгүй — тоглуулагч дуугүй горимоор ажиллана" -ForegroundColor Yellow }
Copy-Item (Join-Path $dir "ЗААВАР.txt") $out -Force -ErrorAction SilentlyContinue

Write-Host "=== 5/5 ZIP болгож байна ===" -ForegroundColor Cyan
$zip = Join-Path $dir "CineGo_Studi_portable.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $out -DestinationPath $zip -CompressionLevel Optimal

$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + "\$name.lnk")
$s.TargetPath = Join-Path $out "$name.exe"; $s.WorkingDirectory = $out; $s.Save()

$mb = [math]::Round((Get-Item $zip).Length / 1MB)
Write-Host ""
Write-Host "Duuslaa!" -ForegroundColor Green
Write-Host "  Программ:  $out\$name.exe"
Write-Host "  Бусдад өгөх ZIP ($mb MB):  $zip"
Write-Host "  Ширээн дээр товч үүслээ."
