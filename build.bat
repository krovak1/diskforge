@echo off
chcp 65001 >nul
REM Sestaví instalátor pro Windows (DiskForge-X.Y.Z-setup.exe ve složce dist).
REM Potřebuje Python 3.11+ a NSIS (makensis v PATH). Bez nich použijte "nahraj na git.bat release" - sestaví to GitHub Actions.
cd /d "%~dp0"
where python >nul 2>&1 || (echo Chybi Python 3.11+ & goto :end)
where makensis >nul 2>&1 || (echo Chybi NSIS - https://nsis.sourceforge.io/ - nebo pouzijte GitHub Actions & goto :end)
powershell -ExecutionPolicy Bypass -File packaging\windows\build-windows.ps1
:end
pause
