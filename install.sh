#!/bin/bash
# Instalace DiskForge bez balíčku (doinstaluje i závislosti)
set -e
cd "$(dirname "$(readlink -f "$0")")"
[ "$(id -u)" -eq 0 ] || exec sudo bash "$0" "$@"
. /etc/os-release
case "$ID $ID_LIKE" in
  *fedora*|*rhel*) dnf install -y python3-pyqt6 qt6-qtsvg udisks2 util-linux polkit xorriso cdrdao cdparanoia; dnf install -y ffmpeg || dnf install -y ffmpeg-free || true; dnf install -y dvdauthor bchunk eject genisoimage || true ;;
  *debian*|*ubuntu*) apt-get update; apt-get install -y python3-pyqt6 python3-pyqt6.qtsvg udisks2 util-linux xorriso cdrdao eject ffmpeg dvdauthor cdparanoia; apt-get install -y pkexec || apt-get install -y policykit-1; apt-get install -y bchunk genisoimage || true ;;
  *arch*|*manjaro*) pacman -S --needed --noconfirm python-pyqt6 qt6-svg udisks2 util-linux polkit libisoburn cdrdao; pacman -S --needed --noconfirm bchunk eject || true ;;
  *) echo "Neznámá distribuce – nainstalujte závislosti ručně (viz README)." ;;
esac
bash packaging/install-files.sh ""
gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q 2>/dev/null || true
echo "✔ DiskForge nainstalován. Spusťte ho z nabídky aplikací (příkaz: diskforge)."
