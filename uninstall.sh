#!/bin/bash
set -e
[ "$(id -u)" -eq 0 ] || exec sudo bash "$0" "$@"
rm -rf /usr/share/diskforge /usr/bin/diskforge
rm -f /usr/share/applications/diskforge.desktop /usr/share/icons/hicolor/scalable/apps/diskforge.svg \
      /usr/share/kio/servicemenus/diskforge.desktop /usr/share/kio/servicemenus/diskforge-folder.desktop \
      /usr/share/kservices5/ServiceMenus/diskforge.desktop /usr/share/kservices5/ServiceMenus/diskforge-folder.desktop \
      /usr/share/nemo/actions/diskforge.nemo_action
gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
echo "✔ Odinstalováno. Uživatelská data zůstala v ~/.config/diskforge a ~/.local/share/diskforge."
