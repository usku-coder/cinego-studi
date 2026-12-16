$dir = $PSScriptRoot
$pyw = (Get-Command pyw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { Write-Host "pyw.exe oldsongui"; exit 1 }
$sh = New-Object -ComObject WScript.Shell
$lnk = $sh.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\CineGo Studi.lnk')
$lnk.TargetPath = $pyw
$lnk.Arguments = '-3.11 "' + (Join-Path $dir 'kino_dub_gui.py') + '"'
$lnk.WorkingDirectory = $dir
$lnk.IconLocation = "$env:SystemRoot\System32\imageres.dll,18"
$lnk.Save()
Write-Host 'Shireen deer "CineGo Studi" tovch uuslee.'
