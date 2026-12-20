# Sestavení instalátoru DiskForge pro Windows (spouští se z kořene repozitáře):
#   powershell -ExecutionPolicy Bypass -File packaging\windows\build-windows.ps1
# Potřebuje: Python 3.11+, NSIS (makensis). ffmpeg se stáhne sám.
$ErrorActionPreference = "Stop"
$env:PATH += ";C:\Program Files (x86)\NSIS;C:\Program Files\NSIS"
$ver = (Select-String -Path diskforge_app\config.py -Pattern 'VERSION = "([^"]+)"').Matches[0].Groups[1].Value
python -m pip install --upgrade pip
python -m pip install PyQt6 pycdlib pyinstaller
New-Item -ItemType Directory -Force build\tools | Out-Null
if (-not (Test-Path build\tools\ffmpeg.exe)) {
  $zip = "build\ffmpeg.zip"
  Invoke-WebRequest "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip" -OutFile $zip
  Expand-Archive $zip -DestinationPath build\ffmpeg -Force
  Copy-Item build\ffmpeg\*\bin\ffmpeg.exe, build\ffmpeg\*\bin\ffprobe.exe build\tools\
}
if (Test-Path packaging\windows\extra-tools) { Copy-Item packaging\windows\extra-tools\* build\tools\ -Force }  # např. dvdauthor.exe
python packaging\windows\make_icon.py
python -m PyInstaller --noconfirm --distpath dist --workpath build\pyi packaging\windows\diskforge.spec
New-Item -ItemType Directory -Force dist | Out-Null
makensis /DVERSION=$ver packaging\windows\installer.nsi
Write-Host "Hotovo: dist\DiskForge-$ver-setup.exe"
