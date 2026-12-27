#!/bin/bash
# DiskForge – všechno jedním příkazem (bez Windows):
# testy → commit → push na GitHub → tag vX.Y.Z → GitHub Actions sestaví RPM, DEB, Arch balíček
# i Windows instalátor DiskForge-X.Y.Z-setup.exe a připojí je k release. Nakonec počká na výsledek (je-li gh).
#   ./vse.sh            vše
#   ./vse.sh "zpráva"   vlastní text commitu
set -u
cd "$(dirname "$(readlink -f "$0")")"
bash "./nahraj na git.sh" ${1:+"$1"} release || exit 1
REPO="${DISKFORGE_REPO:-krovak1/diskforge}"
if command -v gh >/dev/null; then
  printf '\n\033[1;36m== Čekám na GitHub Actions (Ctrl+C = přestat čekat, build běží dál)\033[0m\n'
  sleep 8
  RID=$(gh run list -R "$REPO" -w release.yml -L 1 --json databaseId -q '.[0].databaseId' 2>/dev/null)
  [ -n "${RID:-}" ] && gh run watch "$RID" -R "$REPO" --exit-status && \
    echo "Hotovo – instalátory najdeš tady: https://github.com/$REPO/releases/latest"
fi
