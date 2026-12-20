@echo off
chcp 65001 >nul
REM Nahraje DiskForge na GitHub z Windows. "nahraj na git.bat release" vytvori i tag a release.
cd /d "%~dp0"
set REPO=krovak1/diskforge
for /f "delims=" %%v in ('powershell -NoProfile -Command "(Select-String -Path diskforge_app\config.py -Pattern 'VERSION = \"(.+)\"').Matches[0].Groups[1].Value"') do set VER=%%v
if not exist .git (
  git init -q -b main
)
git config core.autocrlf input
git config user.name >nul 2>&1 || git config user.name "Marek Chromý"
git config user.email >nul 2>&1 || git config user.email "marekchromy@seznam.cz"
git remote get-url origin >nul 2>&1 && (git remote set-url origin https://github.com/%REPO%.git) || (git remote add origin https://github.com/%REPO%.git)
where gh >nul 2>&1 && (gh auth status >nul 2>&1 || gh auth login -p https -w & gh auth setup-git >nul 2>&1)
REM navazat na historii z GitHubu (zachova lokalni soubory)
git ls-remote --exit-code --heads origin main >nul 2>&1 && (
  git fetch -q origin main || (echo Nelze stahnout z GitHubu & pause & exit /b 1)
  git update-ref refs/heads/main FETCH_HEAD
  git symbolic-ref HEAD refs/heads/main
) || (
  git symbolic-ref HEAD refs/heads/main
  where gh >nul 2>&1 && gh repo view %REPO% >nul 2>&1 || gh repo create %REPO% --public --source . --remote origin >nul 2>&1
)
git add -A
git commit -q -m "DiskForge %VER%" || echo Zadne nove zmeny.
git push -u origin main || (git fetch -q origin main && git rebase origin/main && git push -u origin main) || (echo Nahrani se nepovedlo & pause & exit /b 1)
if /i "%1"=="release" (
  git tag -f v%VER%
  git push -f origin v%VER%
  echo Tag v%VER% odeslan - GitHub Actions sestavi balicky.
)
echo Hotovo: https://github.com/%REPO%
pause
