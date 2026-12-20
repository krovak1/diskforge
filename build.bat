@echo off
chcp 65001 >nul
REM Na Windows se balíčky pro Linux sestaví přes WSL (pokud je k dispozici), jinak přes GitHub Actions.
cd /d "%~dp0"
where wsl >nul 2>&1 && (wsl bash ./build.sh & goto :end)
echo WSL neni k dispozici. Spustte "nahraj na git.bat release" - balicky sestavi GitHub Actions.
:end
pause
