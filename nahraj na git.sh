#!/bin/bash
# DiskForge – nahrání na GitHub jedním příkazem:
#   ./nahraj\ na\ git.sh            nahraje kód
#   ./nahraj\ na\ git.sh release    nahraje kód + tag vX.Y.Z → GitHub Actions sestaví RPM, DEB a Arch balíček
#   ./nahraj\ na\ git.sh "zpráva"   vlastní text commitu (lze kombinovat: "zpráva" release)
set -u
cd "$(dirname "$(readlink -f "$0")")"
REPO="${DISKFORGE_REPO:-krovak1/diskforge}"
URL="https://github.com/$REPO.git"
say() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
ok()  { printf '\033[1;32m✔ %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

command -v git >/dev/null     || die "Chybí git (sudo dnf install git / sudo apt install git)"
command -v python3 >/dev/null || die "Chybí python3"
VER=$(python3 -c "import re;print(re.search(r'VERSION = \"([^\"]+)\"', open('diskforge_app/config.py').read()).group(1))") \
  || die "Nelze přečíst verzi z diskforge_app/config.py"
RELEASE=0; MSG=""
for a in "$@"; do if [ "$a" = "release" ]; then RELEASE=1; else MSG="$a"; fi; done
MSG="${MSG:-DiskForge $VER}"

say "1/5  Testy"
for t in tests/test_*.py; do
  QT_QPA_PLATFORM=offscreen python3 "$t" >/dev/null 2>&1 || { QT_QPA_PLATFORM=offscreen python3 "$t"; die "Test $t selhal – nic se nenahrává."; }
done
ok "Všechny testy prošly"

say "2/5  Git repozitář a přihlášení"
[ -d .git ] || git init -q -b main
git config core.autocrlf input
git config user.name  >/dev/null || git config user.name  "Marek Chromý"
git config user.email >/dev/null || git config user.email "marekchromy@seznam.cz"
if git remote get-url origin >/dev/null 2>&1; then git remote set-url origin "$URL"; else git remote add origin "$URL"; fi
HAVE_GH=0; command -v gh >/dev/null && HAVE_GH=1
if [ "$HAVE_GH" = 1 ]; then
  gh auth status >/dev/null 2>&1 || gh auth login -p https -w || echo "(přihlášení přes gh se nepovedlo – zkusím uložené přihlášení gitu)"
  gh auth setup-git >/dev/null 2>&1 || true
fi
ok "Remote: $URL"

say "3/5  Synchronizace s GitHubem"
if git ls-remote --exit-code --heads origin main >/dev/null 2>&1; then
  git fetch -q origin main || die "Nelze stáhnout z GitHubu (přihlášení / síť?)."
  # navázat na historii z GitHubu a zachovat všechny lokální soubory tak, jak jsou
  git update-ref refs/heads/main FETCH_HEAD
  git symbolic-ref HEAD refs/heads/main
  ok "Navázáno na origin/main ($(git rev-parse --short FETCH_HEAD))"
else
  git symbolic-ref HEAD refs/heads/main
  if [ "$HAVE_GH" = 1 ] && ! gh repo view "$REPO" >/dev/null 2>&1; then
    gh repo create "$REPO" --public --source . --remote origin >/dev/null 2>&1 || true
  fi
  ok "Repozitář je prázdný nebo neexistuje – vytvářím první commit"
fi
git add -A
git commit -q -m "$MSG" && ok "Commit: $MSG" || echo "Žádné nové změny k uložení."

say "4/5  Nahrávám kód"
if ! git push -u origin main; then
  git fetch -q origin main && git rebase origin/main && git push -u origin main \
    || die "Nahrání se nepovedlo. Zkontroluj přihlášení (gh auth login) a oprávnění k $REPO."
fi
ok "Kód je na GitHubu"

if [ "$RELEASE" = 1 ]; then
  say "5/5  Tag v$VER → GitHub Actions sestaví balíčky"
  git tag -f "v$VER" >/dev/null
  OUT=$(git push -f origin "v$VER" 2>&1) || { echo "$OUT"; die "Tag se nepodařilo odeslat."; }
  echo "$OUT"
  if echo "$OUT" | grep -q "up-to-date" && [ "$HAVE_GH" = 1 ]; then
    gh workflow run release.yml -R "$REPO" --ref main || true
  fi
  ok "Tag v$VER odeslán"
fi
ok "Hotovo: https://github.com/$REPO"
