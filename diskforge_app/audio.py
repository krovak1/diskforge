"""Audio CD: příprava skladeb (ffmpeg → WAV), TOC pro cdrdao, čtení audio CD (cdparanoia) a kódování do MP3/FLAC/OGG."""
import json
import os
import re
import shutil

from . import plat
from .i18n import tr
from .images import Cancelled, safe_name, unique_path
from .procs import run, stream, which

AUDIO_EXT = (".mp3", ".flac", ".wav", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wma", ".ape", ".aiff", ".aif")
CD_BYTES_PER_SEC = 176400          # 44,1 kHz · 16 bit · 2 kanály
CD_MAX_SECONDS = 80 * 60
FORMATS = {                         # klíč: (přípona, ffmpeg argumenty podle kvality)
    "mp3": (".mp3", {"V0": ["-c:a", "libmp3lame", "-q:a", "0"], "320": ["-c:a", "libmp3lame", "-b:a", "320k"],
                     "192": ["-c:a", "libmp3lame", "-b:a", "192k"], "128": ["-c:a", "libmp3lame", "-b:a", "128k"]}),
    "flac": (".flac", {"": ["-c:a", "flac"]}),
    "ogg": (".ogg", {"": ["-c:a", "libvorbis", "-q:a", "6"]}),
    "wav": (".wav", {"": ["-c:a", "pcm_s16le"]}),
}


class AudioError(Exception):
    pass


def is_audio(path):
    return os.path.splitext(path)[1].lower() in AUDIO_EXT


def fmt_time(sec):
    sec = int(round(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"


def probe(path):
    """dict(duration, title, artist). Bez ffprobe nebo u nečitelného souboru duration = 0."""
    info = {"duration": 0.0, "title": os.path.splitext(os.path.basename(path))[0], "artist": ""}
    if not which("ffprobe"):
        return info
    rc, out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags=title,artist",
                   "-of", "json", path], timeout=30)
    if rc != 0:
        return info
    try:
        fmt = json.loads(out).get("format", {})
    except ValueError:
        return info
    try:
        info["duration"] = float(fmt.get("duration") or 0)
    except ValueError:
        pass
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    if tags.get("title"):
        info["title"] = tags["title"]
    info["artist"] = tags.get("artist", "")
    return info


def _need_ffmpeg():
    if not which("ffmpeg"):
        raise AudioError(tr('Chybí nástroj „ffmpeg“ (balíček „ffmpeg“).'))


def ffmpeg_run(cmd, duration, on_progress=None, on_text=None, cancel=None):
    """Spustí ffmpeg s průběhem (-progress). on_progress(0–1)."""
    _need_ffmpeg()
    last = []

    def on_line(line):
        m = re.match(r"out_time_(?:us|ms)=(\d+)", line)
        if m:
            if on_progress and duration:
                on_progress(min(int(m.group(1)) / 1e6 / duration, 1.0))
            return
        if "=" in line and line.split("=", 1)[0].replace("_", "").isalnum():
            return                              # ostatní řádky -progress
        last.append(line)
        del last[:-6]
        if on_text:
            on_text(line)

    full = [cmd[0], "-hide_banner", "-nostdin", "-loglevel", "error", "-progress", "pipe:1", "-nostats"] + cmd[1:]
    rc, cancelled = stream(full, on_line, cancel)
    if cancelled:
        raise Cancelled()
    if rc != 0:
        raise AudioError(tr('ffmpeg selhal (kód {rc}). {tail}').format(rc=rc, tail=" ".join(last[-3:])[:300]))


def to_wav(src, dst, duration=0, on_progress=None, cancel=None):
    ffmpeg_run(["ffmpeg", "-y", "-i", src, "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", dst],
               duration, on_progress, None, cancel)
    return dst


def to_pcm(src, dst, duration=0, on_progress=None, cancel=None):
    """Skladba → surové PCM 44,1 kHz / 16 bit / stereo doplněné na celé sektory (pro IMAPI2 ve Windows)."""
    ffmpeg_run(["ffmpeg", "-y", "-i", src, "-vn", "-ac", "2", "-ar", "44100", "-f", "s16le", dst],
               duration, on_progress, None, cancel)
    size = os.path.getsize(dst)
    if size % 2352:
        with open(dst, "ab") as f:
            f.write(bytes(2352 - size % 2352))
    return dst


def _cdtext(s):
    """CD-Text je jen Latin-1 a bez uvozovek. Znaky mimo Latin-1 (ř, č, ě, ů…) se zbaví háčku místo „?“."""
    import unicodedata
    out = []
    for ch in (s or "").replace('"', "'").replace("\\", "/"):
        if ord(ch) < 256:
            out.append(ch)
        else:
            base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
            out.append(base if base and all(ord(c) < 256 for c in base) else "?")
    return "".join(out)[:80]


def _msf(sec):
    f = int(round(sec * 75))
    return f"{f // 4500}:{(f // 75) % 60:02d}:{f % 75:02d}"


def write_toc(tracks, toc_path, title="", performer="", gap=2.0):
    """tracks: seznam dict(wav, title, artist). Vytvoří TOC pro cdrdao (CD-DA + CD-Text)."""
    if not tracks:
        raise AudioError(tr('Přidejte aspoň jednu skladbu.'))
    lines = ["CD_DA", "CD_TEXT {", "  LANGUAGE_MAP { 0 : EN }", "  LANGUAGE 0 {",
             f'    TITLE "{_cdtext(title)}"', f'    PERFORMER "{_cdtext(performer)}"', "  }", "}", ""]
    for i, t in enumerate(tracks):
        lines += ["TRACK AUDIO", "CD_TEXT {", "  LANGUAGE 0 {", f'    TITLE "{_cdtext(t.get("title"))}"',
                  f'    PERFORMER "{_cdtext(t.get("artist") or performer)}"', "  }", "}"]
        if i > 0 and gap > 0:
            lines.append(f"PREGAP {_msf(gap)}")
        # cdrdao se spouští ve složce TOC – relativní název obejde cesty, které nejdou zapsat v Latin-1
        wav = t["wav"]
        if os.path.dirname(os.path.abspath(wav)) == os.path.dirname(os.path.abspath(toc_path)):
            wav = os.path.basename(wav)
        lines += [f'FILE "{wav}" 0', ""]
    with open(toc_path, "w", encoding="latin-1", errors="replace") as f:
        f.write("\n".join(lines))
    return toc_path


# ------------------------------------------------------------------ audio CD → soubory
def cdparanoia():
    return which("cdparanoia") or which("cd-paranoia")


TRACK_LINE = re.compile(r"^\s*(\d+)\.\s+(\d+)\s+\[")


def read_toc(dev):
    """Obsah audio CD: dict(tracks=[(č., délka, začátek)], leadout) v sektorech (z cdparanoia -Q)."""
    if plat.IS_WIN:
        from . import winplat
        toc = winplat.read_toc(dev)
        if not toc:
            raise AudioError(tr('V mechanice není audio CD (nebo ho nelze přečíst).'))
        keep = [t for t, is_data in zip(toc["tracks"], toc["data"]) if not is_data]
        if not keep:
            raise AudioError(tr('V mechanice není audio CD (nebo ho nelze přečíst).'))
        return {"tracks": keep, "leadout": toc["leadout"]}
    from .cddb import parse_toc
    exe = cdparanoia()
    if not exe:
        raise AudioError(tr('Chybí nástroj „cdparanoia“ (balíček „cdparanoia“).'))
    rc, out = run([exe, "-d", dev, "-Q"], timeout=60)
    toc = parse_toc(out)
    if not toc:
        raise AudioError(tr('V mechanice není audio CD (nebo ho nelze přečíst).'))
    return toc


def list_tracks(dev):
    """[(číslo, sektorů)] audio stop."""
    return [(n, ln) for n, ln, _b in read_toc(dev)["tracks"]]


def _win_rip_track(dev, lba, sectors, wav, tick, cancel, reader_cls=None):
    """Windows: přečte stopu přes IOCTL_CDROM_RAW_READ a uloží jako WAV. Vrací (rc, zrušeno)."""
    import struct
    from . import winplat
    reader = (reader_cls or winplat.AudioReader)(dev)
    try:
        size = sectors * 2352
        with open(wav, "wb") as f:
            f.write(b"RIFF" + struct.pack("<I", 36 + size) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 176400, 4, 16)
                    + b"data" + struct.pack("<I", size))
            pos = 0
            while pos < sectors:
                if cancel and cancel():
                    return 1, True
                n = min(24, sectors - pos)
                try:
                    f.write(reader.read(lba + pos, n))
                except OSError:
                    f.write(bytes(n * 2352))        # nečitelné místo → ticho (bez opravy chyb jako cdparanoia)
                pos += n
                if tick:
                    tick()
    finally:
        reader.close()
    return 0, False


def encode_args(fmt, quality):
    ext, q = FORMATS[fmt]
    return ext, q.get(quality) or next(iter(q.values()))


def rip_tracks(dev, outdir, fmt="mp3", quality="V0", album="", artist="", on_progress=None, on_text=None,
               cancel=None, tmpdir=None, tick=None, titles=None, artists=None, year="", genre=""):
    """Přečte audio CD a uloží skladby jako NN - Název.ext. Vrací dict(files, folder)."""
    tracks = list_tracks(dev)
    ext, args = encode_args(fmt, quality)
    album = album.strip() or tr('Audio CD')
    folder = os.path.join(outdir, safe_name(f"{artist} - {album}" if artist else album))
    os.makedirs(folder, exist_ok=True)
    tmpdir = tmpdir or os.path.join(folder, ".tmp")
    os.makedirs(tmpdir, exist_ok=True)
    exe = None if plat.IS_WIN else cdparanoia()
    begins = {num: b for num, _ln, b in read_toc(dev)["tracks"]} if plat.IS_WIN else {}
    files, n = [], len(tracks)
    try:
        for i, (num, sectors) in enumerate(tracks):
            if cancel and cancel():
                raise Cancelled()
            wav = os.path.join(tmpdir, f"t{num:02d}.wav")
            want = sectors * 2352 + 44
            if on_text:
                on_text(tr('Čtu stopu {n} z {total}').format(n=i + 1, total=n))

            def tk(wav=wav, want=want, i=i):
                if on_progress and os.path.exists(wav):
                    on_progress((i + min(os.path.getsize(wav) / want, 1.0) * 0.8) / n)
            if plat.IS_WIN:
                rc, cancelled = _win_rip_track(dev, begins[num], sectors, wav, tk, cancel)
            else:
                rc, cancelled = stream([exe, "-d", dev, "-q", str(num), wav], lambda l: on_text and on_text(l), cancel, tk)
            if cancelled:
                raise Cancelled()
            if rc != 0 or not os.path.exists(wav):
                raise AudioError(tr('Čtení stopy {n} se nezdařilo.').format(n=num))
            ttl = (titles[i].strip() if titles and i < len(titles) and titles[i].strip() else tr('Stopa {n}').format(n=i + 1))
            tart = (artists[i].strip() if artists and i < len(artists) and artists[i].strip() else artist)
            out = unique_path(folder, safe_name(f"{i + 1:02d} - {ttl}"), ext)
            meta = ["-metadata", f"title={ttl}", "-metadata", f"album={album}", "-metadata", f"track={i + 1}/{n}"]
            if tart:
                meta += ["-metadata", f"artist={tart}"]
            if artist:
                meta += ["-metadata", f"album_artist={artist}"]
            if year:
                meta += ["-metadata", f"date={year}"]
            if genre:
                meta += ["-metadata", f"genre={genre}"]
            if fmt == "wav":
                shutil.move(wav, out)
            else:
                ffmpeg_run(["ffmpeg", "-y", "-i", wav, "-vn"] + args + meta + [out], sectors / 75.0,
                           (lambda f, i=i: on_progress and on_progress((i + 0.8 + 0.2 * f) / n)), on_text, cancel)
                os.unlink(wav)
            files.append(out)
            if on_progress:
                on_progress((i + 1) / n)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return {"files": files, "folder": folder}
