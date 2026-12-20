# DiskForge 2.0

A virtual drive **and** disc-burning suite for Linux – think VirtualCloneDrive + Alcohol 120 %, with the modern look of [Strážce](https://github.com/krovak1/strazce) and [Čistič](https://github.com/krovak1/cistic).

[Česky](README.cs.md)

*Formerly named VirtualDrive.*

## Features

| | |
|---|---|
| **Virtual discs** | mount ISO, IMG, BIN/CUE, MDF and NRG as a disc – no root needed; drag & drop, double-click or from the file manager |
| **Create image** | read a CD / DVD / Blu-ray into ISO or BIN/CUE (audio and mixed-mode discs too), skip unreadable sectors, SHA-256 |
| **Burn** | ISO and BIN/CUE to CD-R/RW, DVD±R/RW, BD-R/RE; speed selection, DAO/TAO, test run, **byte-for-byte verification** |
| **Disc copy** | reads the source, asks for a blank disc (works with a single drive) and burns |
| **Library** | catalog of the images in your folders; mount, burn or checksum in one click |
| **Tools** | ISO from folder, BIN/CUE · MDF · NRG → ISO, checksums (SHA-256/512, SHA-1, MD5), erase RW discs |
| **Log** | history of all operations |
| Look | dark, light and “Mussel” themes; colored sidebar icons; Czech and English |

## Installation

Ready-made RPM, DEB and Arch packages are in [Releases](https://github.com/krovak1/diskforge/releases).

```bash
sudo dnf install ./diskforge-2.0.0-1.noarch.rpm      # Fedora
sudo apt install ./diskforge_2.0.0_all.deb           # Debian / Ubuntu / Mint
sudo pacman -U diskforge-2.0.0-1-any.pkg.tar.zst     # Arch / Manjaro
```

Or from source: `sudo ./install.sh` (installs dependencies), uninstall with `sudo ./uninstall.sh`.

### Dependencies

`python3-pyqt6`, `qt6-qtsvg`, `udisks2`, `util-linux`, `xorriso`, `cdrdao`; recommended `bchunk`, `eject`; optional `mdf2iso`, `nrg2iso`.

## Command line

```
diskforge image.iso            mount an image
diskforge --burn image.iso     open the burn page with the image
diskforge --rip                open "create image from disc"
diskforge --iso-from-folder ~/Project
diskforge --checksum image.iso
diskforge --unmount-all
diskforge --tray               start hidden in the tray
```

Dolphin (KDE) and Nemo (Cinnamon) get **Mount image**, **Burn to disc**, **Calculate checksum** and, for folders, **Create ISO from this folder**.

## Notes

* Mounting uses `udisks2` (polkit) – no administrator password for a regular desktop user.
* Writing to a disc cannot be undone – the app always asks before burning.
* Copy-protected discs are not supported.

## Build and release

```bash
./build.sh                    # dist/: tar.gz, DEB, RPM (if rpmbuild), Arch (if makepkg)
./nahraj\ na\ git.sh release  # test, push to GitHub, push the tag → Actions builds the packages
```

Tests: `python3 tests/test_core.py`, `QT_QPA_PLATFORM=offscreen python3 tests/test_gui.py`, `python3 tests/test_i18n.py`.

License: GPL-3.0-or-later.

## Windows

Download `DiskForge-X.Y.Z-setup.exe` from Releases (built by GitHub Actions; ffmpeg is bundled). Burning uses Windows IMAPI2, ISO mounting uses the system (`Mount-DiskImage`). Limits on Windows: no CD-Text and no per-track gap control on audio CDs, no burn progress (elapsed time only), no dummy run, no BIN/CUE or MDF/NRG creation, and DVD-Video burning needs `dvdauthor.exe` in the `tools` folder. The Windows version is new and has not been verified on real hardware yet.
