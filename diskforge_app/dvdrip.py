"""Čtení titulů z DVD-Video (disk, ISO nebo složka VIDEO_TS) pro převod do MP4/MKV."""
import contextlib
import os
import re

from . import plat
from .i18n import tr
from .images import human_size
from .procs import run, which

VOB = re.compile(r"^VTS_(\d\d)_(\d+)\.VOB$", re.I)


class DvdError(Exception):
    pass


def find_video_ts(root):
    """Vrátí složku VIDEO_TS uvnitř root (nebo root samotný)."""
    for cand in (root, os.path.join(root, "VIDEO_TS"), os.path.join(root, "video_ts")):
        if os.path.isdir(cand) and any(VOB.match(f) for f in os.listdir(cand)):
            return cand
    return None


def titles(video_ts):
    """Tituly = skupiny VTS_xx_1..n.VOB (bez menu _0). Řazeno od největšího."""
    groups = {}
    for f in os.listdir(video_ts):
        m = VOB.match(f)
        if m and m.group(2) != "0":
            groups.setdefault(m.group(1), []).append(f)
    out = []
    for vts, files in groups.items():
        files.sort(key=lambda x: int(VOB.match(x).group(2)))
        paths = [os.path.join(video_ts, f) for f in files]
        out.append({"vts": vts, "files": paths, "bytes": sum(os.path.getsize(p) for p in paths), "duration": 0.0})
    out.sort(key=lambda t: -t["bytes"])
    return out


def probe_duration(files):
    """Délka v sekundách (ffprobe nad spojenými VOB), případně odhad z velikosti."""
    src = "concat:" + "|".join(files) if len(files) > 1 else files[0]
    if which("ffprobe"):
        rc, out = run(["ffprobe", "-v", "error", "-analyzeduration", "100M", "-probesize", "100M",
                       "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", src], timeout=120)
        try:
            return float(out.strip().splitlines()[0])
        except (ValueError, IndexError):
            pass
    return sum(os.path.getsize(f) for f in files) / 1_000_000.0    # ~ 1 MB/s (hrubý odhad)


def audio_streams(files):
    """[(index_mezi_audio, jazyk, kodek, kanály)] pro výběr zvukových stop."""
    src = "concat:" + "|".join(files) if len(files) > 1 else files[0]
    rc, out = run(["ffprobe", "-v", "error", "-analyzeduration", "100M", "-probesize", "100M", "-select_streams", "a",
                   "-show_entries", "stream=codec_name,channels:stream_tags=language", "-of", "csv=p=0", src], timeout=120)
    res = []
    for i, line in enumerate(l for l in out.splitlines() if l.strip()):
        parts = line.split(",")
        res.append((i, parts[2] if len(parts) > 2 else "", parts[0], parts[1] if len(parts) > 1 else ""))
    return res


def describe(t):
    mins = int(t["duration"] // 60)
    return f"VTS {t['vts']} · {mins} min · {human_size(t['bytes'])}"


def looks_encrypted(files, max_sectors=512):
    """Rozpozná zašifrované (CSS) VOB podle příznaku scrambling v PES hlavičkách nebo chyb čtení. Ochranu program neobchází."""
    try:
        with open(files[0], "rb") as f:
            data = f.read(max_sectors * 2048)
    except OSError:
        return True                    # chyba čtení (typicky chráněný disk bez autorizace mechaniky)
    for off in range(0, len(data) - 2048 + 1, 2048):
        sec = data[off:off + 2048]
        for sid in (b"\x00\x00\x01\xe0", b"\x00\x00\x01\xbd"):
            p = sec.find(sid)
            if p >= 0 and p + 7 < len(sec) and (sec[p + 6] & 0x30):
                return True
    return False


def decodes_cleanly(files, duration=0.0, seconds=20):
    """Zkusí dekódovat krátký úsek videa. Zašifrovaná nebo poškozená data vyvolají řadu chyb dekodéru."""
    if not which("ffmpeg"):
        return True
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if duration > 180:
        cmd += ["-ss", "60"]
    cmd += ["-i", files[0], "-map", "0:v:0", "-t", str(seconds), "-f", "null", "-"]
    rc, out = run(cmd, timeout=90)
    if rc == 124:                       # časový limit = nevíme, nebráníme převodu
        return True
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return rc == 0 and len(lines) < 25      # poškozená/zašifrovaná data dávají stovky chyb


def _label_device(source):
    """Cesta /run/media/uživatel/NÁZEV, která už není připojená → zařízení podle popisku disku."""
    if not source.startswith(("/run/media/", "/media/")):
        return ""
    p = "/dev/disk/by-label/" + os.path.basename(source.rstrip("/"))
    return os.path.realpath(p) if os.path.exists(p) else ""


@contextlib.contextmanager
def opened(source):
    """Zpřístupní zdroj (složka, ISO nebo mechanika) a vrátí cestu k VIDEO_TS; připojení po použití zruší."""
    from . import drives, mount
    cleanup = None
    root = source
    try:
        dev = ""
        if os.path.isdir(source):
            root = source
        elif plat.IS_WIN and re.fullmatch(r"[A-Za-z]:\\?", source.strip()):
            root = source.strip()[:2] + "\\"            # mechanika s DVD má písmeno jednotky – žádné připojování
        elif source.startswith("/dev/") or _label_device(source):
            dev = source if source.startswith("/dev/") else _label_device(source)
            root = drives.mountpoint(dev)
            if not root:
                root = mount.parse_mount_output(mount._udisks("mount", "-b", dev)) or drives.mountpoint(dev)
                cleanup = lambda: drives.unmount(dev)  # noqa: E731
        elif os.path.isfile(source):
            root = mount.attach(source)
            info = next((m for m in mount.mounted() if m["mount"] == root), None)
            if info:
                cleanup = lambda: mount.detach(info)  # noqa: E731
        else:
            raise DvdError(tr('Zdroj neexistuje nebo byl odpojen: {p}. Vložte disk znovu a klikněte na Mechanika.').format(p=source))
        vts = find_video_ts(root) if root else None
        if not vts:
            raise DvdError(tr('Na disku nebyla nalezena složka VIDEO_TS – není to DVD-Video.'))
        yield vts
    finally:
        if cleanup:
            try:
                cleanup()
            except Exception:  # noqa: BLE001
                pass


def scan(source):
    """Seznam titulů zdroje (s délkami) pro výběr v GUI."""
    with opened(source) as vts:
        ts = titles(vts)
        if not ts:
            raise DvdError(tr('Na disku nejsou žádné tituly k převodu.'))
        for t in ts:
            t["duration"] = probe_duration(t["files"])
            t["encrypted"] = looks_encrypted(t["files"]) or not decodes_cleanly(t["files"], t["duration"])
        ts.sort(key=lambda t: -t["duration"])
        return ts
