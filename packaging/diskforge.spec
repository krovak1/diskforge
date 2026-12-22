Name:           diskforge
Version:        2.2.0
Release:        1%{?dist}
Summary:        DiskForge – virtual drive and disc burning for Linux
License:        GPL-3.0-or-later
URL:            https://github.com/krovak1/diskforge
Source0:        diskforge-%{version}.tar.gz
BuildArch:      noarch
Requires:       python3 python3-pyqt6 qt6-qtsvg udisks2 util-linux polkit
Requires:       xorriso cdrdao /usr/bin/ffmpeg cdparanoia
Recommends:     dvdauthor bchunk eject genisoimage
Suggests:       mdf2iso nrg2iso libnotify

%description
Mount ISO, IMG, BIN/CUE, MDF and NRG images as virtual discs (no root needed),
create images from CD/DVD/Blu-ray, burn images with verification, copy discs,
erase rewritable discs, build an ISO from a folder, calculate checksums and keep
a catalog of your images. Includes Dolphin and Nemo context menu actions.

%prep
%autosetup

%build

%install
bash packaging/install-files.sh %{buildroot}

%files
%{_bindir}/diskforge
%{_datadir}/diskforge
%{_datadir}/applications/diskforge.desktop
%{_datadir}/icons/hicolor/scalable/apps/diskforge.svg
%attr(0755,root,root) %{_datadir}/kio/servicemenus/diskforge.desktop
%attr(0755,root,root) %{_datadir}/kio/servicemenus/diskforge-folder.desktop
%attr(0755,root,root) %{_datadir}/kservices5/ServiceMenus/diskforge.desktop
%attr(0755,root,root) %{_datadir}/kservices5/ServiceMenus/diskforge-folder.desktop
%{_datadir}/nemo/actions/diskforge.nemo_action

%post
gtk-update-icon-cache -q %{_datadir}/icons/hicolor 2>/dev/null || :
update-desktop-database -q 2>/dev/null || :

%changelog
* Mon Dec 21 2026 Marek Chromý <marekchromy@seznam.cz> - 2.1.0-1
- New data disc page (K3b-style structure, Dolphin-style file manager), DVD → MP4 fixes and settings, safer GPU encoding with automatic CPU fallback, responsive layout
* Sun Dec 20 2026 Marek Chromý <marekchromy@seznam.cz> - 2.0.1-1
- Nóvé rozložení do tří panelů, rozdělené stránky Audio CD, přejmenované sekce
* Sun Dec 20 2026 Marek Chromý <marekchromy@seznam.cz> - 2.0.0-1
- Complete redesign in the Strážce / Čistič look with colored sidebar icons
- New: create images from CD/DVD/BD (ISO, BIN/CUE), burn with verification, disc copy,
  erase RW, ISO from folder, checksums, image library, activity log
- English localization

* Thu Dec 03 2026 Marek Chromý <marekchromy@seznam.cz> - 1.0.0-1
- First release
