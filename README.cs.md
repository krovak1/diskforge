# DiskForge 2.0

Virtuální mechanika **a** vypalování disků pro Linux – něco jako VirtualCloneDrive + Alcohol 120 %, v moderním vzhledu jako [Strážce](https://github.com/krovak1/strazce) a [Čistič](https://github.com/krovak1/cistic).

[English README](README.md)

*Dříve pod názvem VirtualDrive.*

## Co umí

| | |
|---|---|
| **Virtuální disky** | připojení ISO, IMG, BIN/CUE, MDF a NRG jako disk – bez práv správce, přetažením, dvojklikem nebo z Dolphinu |
| **Vytvořit obraz** | přečte CD / DVD / Blu-ray do ISO nebo BIN/CUE (audio i smíšené disky), přeskočí nečitelné sektory, spočítá SHA-256 |
| **Vypálit** | ISO i BIN/CUE na CD-R/RW, DVD±R/RW, BD-R/RE; výběr rychlosti, režim DAO/TAO, zkušební průchod, **ověření bajt po bajtu** |
| **Kopie disku** | přečte zdroj, vyzve k vložení prázdného disku (funguje i s jednou mechanikou) a vypálí |
| **Katalog** | přehled všech obrazů ve vašich složkách, rychlé připojení, vypálení, kontrolní součet |
| **Nástroje** | ISO ze složky, převod BIN/CUE · MDF · NRG → ISO, kontrolní součty (SHA-256/512, SHA-1, MD5), mazání RW disků |
| **Protokol** | historie všech operací |
| Vzhled | tmavý, světlý a Mušle; barevné ikony v postranním menu; čeština a angličtina |

## Instalace

Hotové balíčky (RPM, DEB, Arch) jsou v [Releases](https://github.com/krovak1/diskforge/releases).

```bash
sudo dnf install ./diskforge-2.0.0-1.noarch.rpm      # Fedora
sudo apt install ./diskforge_2.0.0_all.deb           # Debian / Ubuntu / Mint
sudo pacman -U diskforge-2.0.0-1-any.pkg.tar.zst     # Arch / Manjaro
```

Nebo ze zdrojů: `sudo ./install.sh` (doinstaluje závislosti), odinstalace `sudo ./uninstall.sh`.

### Závislosti

`python3-pyqt6`, `qt6-qtsvg`, `udisks2`, `util-linux`, `xorriso`, `cdrdao`; doporučené `bchunk`, `eject`; volitelné `mdf2iso`, `nrg2iso`.

## Spuštění z příkazové řádky

```
diskforge obraz.iso            připojí obraz
diskforge --burn obraz.iso     otevře vypalování s obrazem
diskforge --rip                otevře vytvoření obrazu z disku
diskforge --iso-from-folder ~/Projekt
diskforge --checksum obraz.iso
diskforge --unmount-all
diskforge --tray               spustí skrytě v liště
```

V Dolphinu (KDE) a Nemo (Cinnamon) přibude v nabídce pravého tlačítka **Připojit obraz**, **Vypálit na disk**, **Spočítat kontrolní součet** a u složek **Vytvořit ISO z této složky**.

## Poznámky

* Připojování používá `udisks2` (polkit) – běžný uživatel nepotřebuje heslo správce. K optickým mechanikám přistupuje přes standardní oprávnění přihlášeného uživatele.
* Zápis na disk nelze vrátit zpět – před vypálením se program vždy zeptá.
* Kopírování chráněných disků (kopírovací ochrany) není podporováno.

## Sestavení a vydání

```bash
./build.sh                 # dist/: tar.gz, DEB, RPM (je-li rpmbuild), Arch (je-li makepkg)
./nahraj\ na\ git.sh release   # otestuje, nahraje na GitHub a pošle tag → Actions sestaví balíčky
```

Testy: `python3 tests/test_core.py`, `QT_QPA_PLATFORM=offscreen python3 tests/test_gui.py`, `python3 tests/test_i18n.py`.

Licence: GPL-3.0-or-later.

## Windows

Stáhněte `DiskForge-X.Y.Z-setup.exe` z Releases (sestaví GitHub Actions, ffmpeg je přibalený). Vypalování používá Windows IMAPI2, připojení ISO systém (`Mount-DiskImage`). Omezení na Windows: žádný CD-Text ani nastavení mezer u audio CD, vypalování bez ukazatele průběhu (jen uplynulý čas), bez zkušebního průchodu, nelze vytvářet BIN/CUE ani MDF/NRG a vypálení DVD-Video vyžaduje `dvdauthor.exe` ve složce `tools`. Windows verze je nová a na skutečném hardwaru zatím neověřená.
