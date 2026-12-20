"""Obrazy disků: rozpoznání typu, informace o ISO, kontrolní součty, převod formátů."""
import datetime
import hashlib
import os
import re

from . import plat
from .config import CACHE_DIR
from .i18n import tr
from .procs import Throttle, run, which

KINDS = {".iso": "ISO", ".img": "IMG", ".udf": "UDF", ".cue": "BIN/CUE", ".bin": "BIN",
         ".mdf": "MDF", ".mds": "MDS", ".nrg": "NRG"}
OPEN_FILTER_EXTS = ("*.iso", "*.img", "*.udf", "*.cue", "*.bin", "*.mdf", "*.nrg")
ALGOS = ("md5", "sha1", "sha256", "sha512")
CONVERT_TOOLS = {".cue": ("bchunk", "bchunk"), ".mdf": ("mdf2iso", "mdf2iso"), ".nrg": ("nrg2iso", "nrg2iso")}


class Cancelled(Exception):
    pass


def kind_of(path):
    return KINDS.get(os.path.splitext(path)[1].lower(), "")


def is_image(path):
    return os.path.splitext(path)[1].lower() in KINDS and os.path.splitext(path)[1].lower() != ".mds"


def human_size(n):
    n = float(n or 0)
    for u in ("B", "kB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}".replace(".", ",")
        n /= 1000


def safe_name(text, default="disk"):
    """Název souboru z popisku disku (bez lomítek a podivných znaků)."""
    t = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "_", (text or "").strip())
    t = re.sub(r"\s+", " ", t).strip(" .")
    return t[:80] or default


def unique_path(folder, name, ext):
    p = os.path.join(folder, name + ext)
    n = 2
    while os.path.exists(p):
        p = os.path.join(folder, f"{name} ({n}){ext}")
        n += 1
    return p


def unique_base(folder, name, exts):
    """Cesta bez přípony, pro kterou žádný ze souborů name+ext ještě neexistuje."""
    base = os.path.join(folder, name)
    n = 2
    while any(os.path.exists(base + e) for e in exts):
        base = os.path.join(folder, f"{name} ({n})")
        n += 1
    return base


def iso_pvd(path_or_fd):
    """Přečte primární popisovač svazku ISO 9660. Vrací dict nebo None."""
    opened = False
    fd = path_or_fd
    try:
        if not isinstance(path_or_fd, int):
            fd = plat.open_device(path_or_fd)
            opened = True
        data = plat.pread(fd, 2048, 16 * 2048)
    except OSError:
        return None
    finally:
        if opened:
            os.close(fd)
    if len(data) < 190 or data[0] != 1 or data[1:6] != b"CD001":
        return None
    blocks = int.from_bytes(data[80:84], "little")
    bs = int.from_bytes(data[128:130], "little") or 2048
    created = data[813:830].decode("ascii", "ignore")
    try:
        created_dt = datetime.datetime.strptime(created[:14], "%Y%m%d%H%M%S").strftime("%Y-%m-%d %H:%M")
    except ValueError:
        created_dt = ""
    return {"label": data[40:72].decode("latin-1").strip(), "blocks": blocks, "block_size": bs,
            "bytes": blocks * bs, "created": created_dt,
            "publisher": data[318:446].decode("latin-1").strip()}


def parse_cue(cue_path):
    """Vrátí (seznam souborů s daty, seznam stop). Soubory hledá bez ohledu na velikost písmen."""
    try:
        text = open(cue_path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return [], []
    files = []
    for m in re.finditer(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))\s+\w+', text, re.I | re.M):
        name = m.group(1) or m.group(2)
        files.append(find_ci(os.path.join(os.path.dirname(cue_path), name)))
    tracks = re.findall(r'^\s*TRACK\s+(\d+)\s+(\S+)', text, re.I | re.M)
    return files, tracks


def find_ci(path):
    """Najde soubor bez ohledu na velikost písmen (CUE často odkazuje na .BIN)."""
    if os.path.exists(path):
        return path
    d = os.path.dirname(path) or "."
    if os.path.isdir(d):
        low = os.path.basename(path).lower()
        for n in os.listdir(d):
            if n.lower() == low:
                return os.path.join(d, n)
    return path


def image_info(path):
    """Souhrn o obrazu pro katalog a okno vypalování."""
    ext = os.path.splitext(path)[1].lower()
    info = {"path": path, "kind": kind_of(path), "exists": os.path.exists(path), "size": 0, "label": "", "tracks": 0}
    if not info["exists"]:
        return info
    if ext == ".cue":
        files, tracks = parse_cue(path)
        info["size"] = sum(os.path.getsize(f) for f in files if os.path.exists(f))
        info["tracks"] = len(tracks)
        info["audio"] = any(t[1].upper() == "AUDIO" for t in tracks)
        info["label"] = os.path.splitext(os.path.basename(path))[0]
    else:
        info["size"] = os.path.getsize(path)
        pvd = iso_pvd(path)
        if pvd:
            info["label"] = pvd["label"]
            info["pvd_bytes"] = pvd["bytes"]
    return info


def checksum(path, algo="sha256", on_progress=None, cancel=None):
    h = hashlib.new(algo)
    total = os.path.getsize(path)
    done = 0
    th = Throttle(0.2)
    with open(path, "rb") as f:
        while True:
            if cancel and cancel():
                raise Cancelled()
            chunk = f.read(4 * 1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if on_progress and th():
                on_progress(done, total)
    if on_progress:
        on_progress(total, total)
    return h.hexdigest()


# způsob uložení datových sektorů ve stopách CUE: (velikost sektoru, posun dat)
SECTOR_LAYOUT = {"MODE1/2352": (2352, 16), "MODE2/2352": (2352, 24), "MODE1/2048": (2048, 0),
                 "MODE2/2048": (2048, 0), "MODE1/2336": (2336, 16), "MODE2/2336": (2336, 8)}


def _msf(text):
    m, s, f = (int(x) for x in text.split(":"))
    return (m * 60 + s) * 75 + f


def cue_to_iso(cue, out, cancel=None):
    """Vlastní převod BIN/CUE → ISO (první datová stopa) bez externích nástrojů. Vrací počet sektorů."""
    try:
        text = open(cue, encoding="utf-8", errors="ignore").read()
    except OSError:
        raise RuntimeError(tr('Soubor s daty odkazovaný v CUE neexistuje.'))
    cur_file, tracks = None, []
    for line in text.splitlines():
        m = re.match(r'\s*FILE\s+(?:"([^"]+)"|(\S+))', line, re.I)
        if m:
            cur_file = find_ci(os.path.join(os.path.dirname(cue), m.group(1) or m.group(2)))
            continue
        m = re.match(r"\s*TRACK\s+(\d+)\s+(\S+)", line, re.I)
        if m:
            tracks.append({"file": cur_file, "mode": m.group(2).upper(), "start": None})
            continue
        m = re.match(r"\s*INDEX\s+01\s+(\d+:\d+:\d+)", line, re.I)
        if m and tracks and tracks[-1]["start"] is None:
            tracks[-1]["start"] = _msf(m.group(1))
    idx = next((i for i, t in enumerate(tracks) if t["mode"] in SECTOR_LAYOUT and t["start"] is not None), None)
    if idx is None:
        raise RuntimeError(tr('Obraz neobsahuje datovou stopu (jen audio?).'))
    t = tracks[idx]
    if not t["file"] or not os.path.exists(t["file"]):
        raise RuntimeError(tr('Soubor s daty odkazovaný v CUE neexistuje.'))
    ssize, skip = SECTOR_LAYOUT[t["mode"]]
    total = os.path.getsize(t["file"]) // ssize
    end = next((n["start"] for n in tracks[idx + 1:] if n["file"] == t["file"] and n["start"] is not None), total)
    count = max(0, min(end, total) - t["start"])
    with open(t["file"], "rb") as src, open(out, "wb") as dst:
        src.seek(t["start"] * ssize)
        for i in range(count):
            if cancel and i % 2048 == 0 and cancel():
                raise Cancelled()
            raw = src.read(ssize)
            if len(raw) < ssize:
                break
            dst.write(raw[skip:skip + 2048])
    return count


def prepare(image, on_text=None):
    """Vrátí cestu k ISO, které jde připojit nebo vypálit. CUE/MDF/NRG se převedou do cache."""
    ext = os.path.splitext(image)[1].lower()
    if ext == ".bin":
        cue = find_ci(os.path.splitext(image)[0] + ".cue")
        if os.path.exists(cue):
            image, ext = cue, ".cue"
        else:
            return image
    if plat.IS_WIN and ext in (".mdf", ".nrg"):
        raise RuntimeError(tr('Formáty MDF a NRG ve Windows nejsou podporované. Převeďte je na ISO.'))
    if plat.IS_WIN and ext in (".img", ".udf"):         # Windows připojí jen soubory s příponou .iso
        os.makedirs(CACHE_DIR, exist_ok=True)
        out = os.path.join(CACHE_DIR, os.path.splitext(os.path.basename(image))[0] + ".iso")
        if not (os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(image)):
            _link_or_copy(image, out)
        return out
    if ext not in CONVERT_TOOLS:
        return image
    os.makedirs(CACHE_DIR, exist_ok=True)
    stem = os.path.splitext(os.path.basename(image))[0]
    out = os.path.join(CACHE_DIR, stem + ".iso")
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(image):
        return out
    if ext == ".cue" and not which("bchunk"):
        cue_to_iso(image, out)
        return out
    tool, pkg = CONVERT_TOOLS[ext]
    exe = which(tool)
    if not exe:
        raise RuntimeError(tr('Pro tento formát chybí nástroj „{tool}“. Nainstalujte balíček „{pkg}“.').format(tool=tool, pkg=pkg))
    if ext == ".cue":
        files, tracks = parse_cue(image)
        if not files or not os.path.exists(files[0]):
            raise RuntimeError(tr('Soubor s daty odkazovaný v CUE neexistuje.'))
        base = os.path.join(CACHE_DIR, stem)
        rc, outp = run([exe, files[0], image, base], timeout=3600)
        first = base + "01.iso"
        if rc != 0 or not os.path.exists(first):
            raise RuntimeError(tr('Obraz neobsahuje datovou stopu (jen audio?).') if rc == 0 else outp.strip()[-300:])
        for extra in os.listdir(CACHE_DIR):
            if re.fullmatch(re.escape(stem) + r"\d\d\.(iso|cdr|wav)", extra) and os.path.join(CACHE_DIR, extra) != first:
                try:
                    os.unlink(os.path.join(CACHE_DIR, extra))
                except OSError:
                    pass
        os.replace(first, out)
    else:
        rc, outp = run([exe, image, out], timeout=3600)
        if rc != 0 or not os.path.exists(out):
            raise RuntimeError(outp.strip()[-300:] or tr('Převod se nezdařil.'))
    return out


def _link_or_copy(src, dst):
    import shutil
    try:
        if os.path.exists(dst):
            os.unlink(dst)
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def scan_dir(root, max_depth=4, limit=2000):
    """Najde obrazy ve složce (BIN, ke kterému existuje CUE, se přeskočí)."""
    found = []
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        return found
    base_depth = root.rstrip(os.sep).count(os.sep)
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        if d.count(os.sep) - base_depth >= max_depth:
            dirs[:] = []
        names = {f.lower() for f in files}
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext in (".mds",) or ext not in KINDS:
                continue
            if ext == ".bin" and os.path.splitext(f)[0].lower() + ".cue" in names:
                continue
            if ext == ".img" and os.path.getsize(os.path.join(d, f)) < 1024 * 1024:
                continue
            found.append(os.path.join(d, f))
            if len(found) >= limit:
                return found
    return found
