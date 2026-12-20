#!/bin/bash
# Sestaví balíčky DiskForge do dist/: tar.gz + DEB (+ RPM a Arch, pokud jsou k dispozici nástroje)
#   FORCE_PY_DEB=1 ./build.sh   vynutí sestavení DEB v Pythonu (bez dpkg-deb, např. na Fedoře)
set -e
cd "$(dirname "$(readlink -f "$0")")"
VER=$(python3 -c "import re;print(re.search(r'VERSION = \"([^\"]+)\"', open('diskforge_app/config.py').read()).group(1))")
DIST="$PWD/dist"; rm -rf "$DIST"; mkdir -p "$DIST"
echo "== DiskForge $VER =="

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# zdrojový archiv
mkdir "$TMP/diskforge-$VER"
cp -r diskforge.py diskforge_app data packaging README.md README.cs.md CHANGELOG.md LICENSE install.sh uninstall.sh "$TMP/diskforge-$VER/"
find "$TMP" -name "__pycache__" -type d -prune -exec rm -rf {} +
tar -C "$TMP" -czf "$DIST/diskforge-$VER.tar.gz" "diskforge-$VER"
echo "✔ diskforge-$VER.tar.gz"

# DEB
R="$TMP/deb"; mkdir -p "$R/DEBIAN" "$R/usr/share/doc/diskforge"
bash packaging/install-files.sh "$R"
install -m 0644 LICENSE "$R/usr/share/doc/diskforge/copyright"
sed "s/@VERSION@/$VER/" packaging/debian/control.in > "$R/DEBIAN/control"
echo "Installed-Size: $(du -sk "$R/usr" | cut -f1)" >> "$R/DEBIAN/control"
install -m 0755 packaging/debian/postinst packaging/debian/postrm "$R/DEBIAN/"
(cd "$R" && find usr -type f -exec md5sum {} + > DEBIAN/md5sums)
find "$R" -type d -exec chmod 755 {} +
OUT="$DIST/diskforge_${VER}_all.deb"
if command -v dpkg-deb >/dev/null && [ -z "${FORCE_PY_DEB:-}" ]; then
  dpkg-deb --root-owner-group --build "$R" "$OUT" >/dev/null
else
  python3 packaging/debian/mkdeb.py "$R" "$OUT"
fi
echo "✔ diskforge_${VER}_all.deb"

# RPM
if command -v rpmbuild >/dev/null; then
  RB="$TMP/rpmbuild"; mkdir -p "$RB"/{SOURCES,SPECS,BUILD,RPMS,SRPMS}
  cp "$DIST/diskforge-$VER.tar.gz" "$RB/SOURCES/"
  NODEPS=""; command -v dnf >/dev/null || command -v zypper >/dev/null || NODEPS="--nodeps"
  sed "s/^Version:.*/Version:        $VER/" packaging/diskforge.spec > "$RB/SPECS/diskforge.spec"
  rpmbuild $NODEPS --define "_topdir $RB" --define "dist %{nil}" -bb "$RB/SPECS/diskforge.spec" >/dev/null
  cp "$RB"/RPMS/noarch/*.rpm "$DIST/"
  echo "✔ $(basename "$(ls "$DIST"/*.rpm)")"
else
  echo "! RPM přeskočen (chybí rpmbuild; Fedora: sudo dnf install rpm-build)"
fi

# Arch
if command -v makepkg >/dev/null && [ "$(id -u)" -ne 0 ]; then
  A="$TMP/arch"; mkdir -p "$A"
  sed "s/^pkgver=.*/pkgver=$VER/" packaging/PKGBUILD > "$A/PKGBUILD"
  cp "$DIST/diskforge-$VER.tar.gz" "$A/"
  (cd "$A" && makepkg -f --nodeps >/dev/null)
  cp "$A"/*.pkg.tar.zst "$DIST/"
  echo "✔ $(basename "$(ls "$DIST"/*.pkg.tar.zst)")"
fi
(cd "$DIST" && sha256sum * > SHA256SUMS.txt)
echo "Hotovo → $DIST"
