#!/bin/bash
# Nainstaluje soubory DiskForge do DESTDIR (používají ho balíčky RPM/DEB/Arch i install.sh)
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
D="${1:-}"
install -d "$D/usr/share/diskforge" "$D/usr/bin"
cp -r "$SRC/diskforge_app" "$D/usr/share/diskforge/"
find "$D/usr/share/diskforge" -name "__pycache__" -type d -prune -exec rm -rf {} +
install -m 0644 "$SRC/diskforge.py" "$D/usr/share/diskforge/diskforge.py"
install -m 0755 "$SRC/data/diskforge.sh" "$D/usr/bin/diskforge"
install -Dm 0644 "$SRC/data/diskforge.desktop" "$D/usr/share/applications/diskforge.desktop"
install -Dm 0644 "$SRC/data/diskforge.svg" "$D/usr/share/icons/hicolor/scalable/apps/diskforge.svg"
install -Dm 0755 "$SRC/data/diskforge-dolphin.desktop" "$D/usr/share/kio/servicemenus/diskforge.desktop"
install -Dm 0755 "$SRC/data/diskforge-dolphin.desktop" "$D/usr/share/kservices5/ServiceMenus/diskforge.desktop"
install -Dm 0755 "$SRC/data/diskforge-dolphin-folder.desktop" "$D/usr/share/kio/servicemenus/diskforge-folder.desktop"
install -Dm 0755 "$SRC/data/diskforge-dolphin-folder.desktop" "$D/usr/share/kservices5/ServiceMenus/diskforge-folder.desktop"
install -Dm 0644 "$SRC/data/diskforge.nemo_action" "$D/usr/share/nemo/actions/diskforge.nemo_action"
