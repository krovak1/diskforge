# Changelog

## 2.0.0 – 2026-12-20
- Renamed from VirtualDrive to DiskForge (settings and catalog are taken over automatically)
- Complete redesign in the Strážce / Čistič look (dark, light, Mussel), colored sidebar icons, animated disc
- New: create images from CD/DVD/BD (ISO, BIN/CUE incl. audio), burn with byte-for-byte verification, disc copy,
  erase RW discs, ISO from folder, BIN/CUE · MDF · NRG → ISO, checksums, image library, operation log
- New: data discs (files and folders to CD/DVD or ISO), audio CD burning (MP3/FLAC/OGG/WAV, CD-Text, gapless option),
  audio CD ripping to MP3/FLAC/OGG/WAV with title lookup (MusicBrainz, GnuDB/CDDB), DVD-Video burning from MP4/AVI/MKV
  (PAL/NTSC), DVD → H.265/H.264 MP4/MKV with AMD/Intel VAAPI and NVIDIA NVENC (automatic fallback to CPU).
  Copy-protected (CSS) DVDs are not converted.
- Single instance, system tray, Dolphin and Nemo actions (also for folders)
- English localization (automatic by system language)
- Packages for RPM, DEB and Arch built by GitHub Actions

## 1.0.0 – 2026-12-03
- First release: mounting ISO/IMG images through udisks2
