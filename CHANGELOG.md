# Changelog

## 2.3.6
- Windows: the language setting is read from %APPDATA%\DiskForge and "Automatic" follows the Windows locale, so Czech can be selected.
- The Overview page no longer shows the spinning disc; NSIS installer fixed.
- New vse.sh: tests, packages, upload and release in one command.

## 2.3.5
- Data discs and ISO images keep Czech and other non-ASCII file names in Joliet (Windows) instead of replacing them with "_".
- Volume labels drop diacritics instead of replacing letters with "_" (Dovolená → Dovolena).
- DVD → video: title length is read from the IFO, so titles with several films in one VTS show the right length and progress.
- DVD → video: profile names say H.264, lengths are shown as m:ss / h:mm:ss, the longest title is marked as the main film,
  manual changes switch the profile to custom, a typed resolution is used, and an empty output folder or an unscanned source is reported.
- Audio CD: CD-Text strips diacritics outside Latin-1 (ř → r) instead of "?", and the TOC uses relative WAV names, so burning works
  even when the user's folder path contains such characters. cdrdao now runs in the CUE/TOC folder.
- "Save as ISO" always adds the .iso extension.

## 2.3.3
- Convert DVD titles without an audio track and verify that tiny output files contain a decodable frame.
- Try alternate AMD HEVC VAAPI settings when applicable before falling back to CPU. Reuse probe results within each DVD batch.
- CPU fallback and silent titles tested locally. AMD hardware verification is pending.

## 2.3.2
- Reject GPU video with decoder errors even when FFmpeg returns success.
- Compare the first three seconds of AMD VAAPI HEVC output with the source and retry on CPU if validation fails.
- Align resized AMD HEVC frames to 64-pixel widths and preserve display aspect ratio. Hardware verification is pending.

## 2.3.1
- Preserve native DVD dimensions for AMD HEVC and let FFmpeg select the rate control mode.

## 2.3.0
- GPU: H.264 detection, vendor-aware VAAPI selection, explicit CQP, even frame dimensions and improved probe diagnostics.
- Preview regression workflow passed; AMD RX 6600 HEVC conversion verified on short DVD titles.
- Data disc layout and application error handling improved.

## 2.1.0 – 2026-12-21
- Data disc: new K3b-style disc structure (medium capacity bar, empty-state drop zone, file-type icons, sizes, context menu / Delete key) and a Dolphin-style file manager (places with icons, breadcrumbs, details / compact / icons views, hidden files, new folder, drag and drop)
- DVD → MP4: more settings (CRF and bitrate presets, resolution incl. custom, H.264/H.265, MP4/MKV, speed, deinterlacing, audio, subtitles); tolerant VOB joining; finds the inserted disc by itself and re-mounts it by label if the mount disappears
- DVD → MP4: unreadable or copy-protected (CSS) discs are detected before conversion with a trial decode, so no damaged video is produced (DiskForge still does not circumvent copy protection)
- GPU encoding: the GPU is used only after a successful test encode and the output is checked for decoding errors, otherwise the conversion falls back to the processor automatically (fixes green / corrupted video from HEVC VAAPI on some AMD cards); frame size aligned to multiples of 16 for hardware encoders
- UI: drop-down arrows on all combo boxes, responsive layout (window sized to the screen, compact file manager, adaptive side panels, no horizontal scrolling, margin on the right edge of side panels)
- English translations for all new texts

## 2.0.1 – 2026-12-20
- Three-panel layout on all job pages: navigation | content | parameters (right panel)
- Progress ring is hidden until a job runs, smaller, with percentage
- "Audio CD" split into "MP3 → Audio CD" and "Audio CD → MP3"; "DVD-Video" is now "MP4 → DVD Video", "DVD → video" is "DVD → MP4"
- Windows version (installer built by GitHub Actions: PyInstaller + NSIS, IMAPI2 burning, ISO mounting, audio CD reading, AMF/QSV/NVENC); untested on real Windows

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
