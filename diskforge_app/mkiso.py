"""ISO ze složky (xorriso v režimu mkisofs, záložně genisoimage/mkisofs)."""
import os
import re

from .i18n import tr
from .images import Cancelled
from .procs import stream, which


class MkisoError(Exception):
    pass


def volume_label(text):
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFKD", text or "DISK") if not unicodedata.combining(c))
    t = re.sub(r"[^A-Za-z0-9_ .-]", "_", t).strip()
    return (t or "DISK")[:32]


def folder_size(folder):
    total = 0
    for d, _dirs, files in os.walk(folder):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return total


def build_command(folder, out, label, dvd_video=False):
    label = volume_label(label)
    if dvd_video:                       # DVD-Video: raději genisoimage s UDF (přehrávače ho čekají)
        exe = which("genisoimage") or which("mkisofs")
        if exe:
            return [exe, "-input-charset", "utf-8", "-dvd-video", "-udf", "-V", label, "-o", out, folder]
        if which("xorriso"):
            # xorriso zná jen ISO 9660 (bez UDF); soubory DVD mají jména 8.3, takže to většina přehrávačů přečte
            return ["xorriso", "-as", "mkisofs", "-input-charset", "UTF-8", "-iso-level", "1", "-V", label, "-o", out, folder]
        return None
    if which("xorriso"):
        return ["xorriso", "-as", "mkisofs", "-input-charset", "UTF-8", "-iso-level", "3", "-r", "-J", "-joliet-long",
                "-V", label, "-o", out, folder]
    exe = which("genisoimage") or which("mkisofs")
    if exe:
        return [exe, "-input-charset", "utf-8", "-iso-level", "3", "-r", "-J", "-joliet-long", "-udf", "-V", label, "-o", out, folder]
    return None


# ---------------------------------------------------------------- vlastní tvorba ISO (pycdlib) – Windows a záloha
def _iso_name(name, used, level, is_dir=False):
    """Jméno vyhovující ISO 9660 (velká písmena, číslice, _), jedinečné v rámci složky."""
    base, ext = ("", "") if is_dir else os.path.splitext(name)
    if is_dir:
        base = name
    clean = lambda s: re.sub(r"[^A-Z0-9_]", "_", s.upper())  # noqa: E731
    b, e = clean(base) or "_", clean(ext.lstrip("."))
    if level == 1:
        b, e = b[:8], e[:3]
    else:
        b = b[:max(1, 30 - len(e) - 1)] if e else b[:30]
    cand, n = b, 1
    while (cand + "." + e).lower() in used:
        n += 1
        suffix = f"_{n}"
        cand = b[:len(b) - len(suffix)] + suffix if len(b) + len(suffix) > (8 if level == 1 else 30) else b + suffix
    used.add((cand + "." + e).lower())
    return cand + ("." + e if e and not is_dir else "") + ("" if is_dir else ";1")


def _short(name, limit):
    if len(name) <= limit:
        return name
    base, ext = os.path.splitext(name)
    return base[:limit - len(ext)] + ext


def pycdlib_iso(entries, out, label, level=3, udf=False, on_progress=None, cancel=None):
    """entries: [(cesta na disku, 'a/b/soubor' v obrazu)] a prázdné složky jako (None, 'a/b').

    Vytvoří ISO 9660 + Joliet + Rock Ridge (volitelně UDF) čistě v Pythonu."""
    try:
        import pycdlib
    except ImportError:
        raise MkisoError(tr('Chybí nástroj pro tvorbu ISO (balíček „xorriso“).'))
    iso = pycdlib.PyCdlib()
    kw = {"interchange_level": level, "vol_ident": volume_label(label)}
    if level < 4:
        kw.update(joliet=3, rock_ridge="1.09")
    if udf:
        kw["udf"] = "2.60"
    iso.new(**kw)
    names = {"": {}}          # složka v obrazu → {původní jméno: iso jméno}
    used = {"": set()}
    total = 0

    def ensure_dir(parts):
        for i in range(1, len(parts) + 1):
            key = "/".join(parts[:i])
            if key in names:
                continue
            parent = "/".join(parts[:i - 1])
            iso_n = _iso_name(parts[i - 1], used.setdefault(parent, set()), level, True)
            names[key] = iso_n
            used.setdefault(key, set())
            iso_path = "/" + "/".join(names["/".join(parts[:j])] for j in range(1, i + 1))
            jp = "/" + "/".join(_short(p, 64) for p in parts[:i])
            extra = {}
            if level < 4:
                extra = {"rr_name": _short(parts[i - 1], 255), "joliet_path": jp}
            if udf:
                extra["udf_path"] = "/" + "/".join(parts[:i])
            iso.add_directory(iso_path, **extra)

    for src, rel in entries:
        parts = [p for p in rel.replace("\\", "/").split("/") if p]
        if not parts:
            continue
        if src is None:
            ensure_dir(parts)
            continue
        ensure_dir(parts[:-1])
        parent = "/".join(parts[:-1])
        iso_n = _iso_name(parts[-1], used.setdefault(parent, set()), level)
        iso_dir = "/" + "/".join(names["/".join(parts[:j])] for j in range(1, len(parts))) if len(parts) > 1 else ""
        extra = {}
        if level < 4:
            extra = {"rr_name": _short(parts[-1], 255), "joliet_path": "/" + "/".join(_short(p, 64) for p in parts)}
        if udf:
            extra["udf_path"] = "/" + "/".join(parts)
        iso.add_file(src, iso_dir + "/" + (iso_n if level < 4 else iso_n.split(";")[0]), **extra)
        total += 1

    def cb(done, tot, _o):
        if cancel and cancel():
            raise Cancelled()
        if on_progress and tot:
            on_progress(min(done / tot, 0.99))
    try:
        iso.write(out, progress_cb=cb)
    except Cancelled:
        iso.close()
        try:
            os.unlink(out)
        except OSError:
            pass
        raise
    except Exception as e:  # noqa: BLE001
        iso.close()
        try:
            os.unlink(out)
        except OSError:
            pass
        raise MkisoError(tr('Vytvoření ISO selhalo. {tail}').format(tail=str(e)[:300]))
    iso.close()
    if on_progress:
        on_progress(1.0)
    return {"path": out, "bytes": os.path.getsize(out)}


def _walk_entries(folder, prefix=""):
    ents = []
    for d, dirs, files in os.walk(folder):
        rel = os.path.relpath(d, folder).replace(os.sep, "/")
        rel = "" if rel == "." else rel
        base = (prefix + "/" + rel).strip("/") if prefix else rel
        dirs.sort()
        if base and not files and not dirs:
            ents.append((None, base))
        for f in sorted(files):
            ents.append((os.path.join(d, f), (base + "/" + f).strip("/")))
    return ents


def item_entries(items):
    ents, used = [], set()
    for arg in graft_args(items):
        name, path = arg.split("=", 1)
        if name.endswith("/"):
            ents += _walk_entries(path, name.rstrip("/")) or [(None, name.rstrip("/"))]
        else:
            ents.append((path, name))
    return ents


def items_size(items):
    total = 0
    for p in items:
        total += folder_size(p) if os.path.isdir(p) else (os.path.getsize(p) if os.path.exists(p) else 0)
    return total


def graft_args(items):
    """Argumenty -graft-points pro soubory a složky z různých míst; shodná jména se přečíslují."""
    used, args = set(), []
    for p in items:
        base = os.path.basename(p.rstrip("/")) or "disk"
        name, n = base, 1
        while name.lower() in used:
            n += 1
            root, ext = os.path.splitext(base)
            name = f"{root} ({n}){ext}"
        used.add(name.lower())
        args.append(f"{name}/={p}" if os.path.isdir(p) else f"{name}={p}")
    return args


def items_to_iso(items, out, label, on_progress=None, on_text=None, cancel=None):
    """ISO ze seznamu souborů a složek (data CD/DVD)."""
    items = [p for p in items if os.path.exists(p)]
    if not items:
        raise MkisoError(tr('Není vybrán žádný soubor.'))
    exe = which("xorriso")
    if exe:
        cmd = [exe, "-as", "mkisofs", "-input-charset", "UTF-8", "-iso-level", "3", "-r", "-J", "-joliet-long", "-V", volume_label(label),
               "-o", out, "-graft-points"] + graft_args(items)
    else:
        exe = which("genisoimage") or which("mkisofs")
        if not exe:
            return pycdlib_iso(item_entries(items), out, label, 3, False, on_progress, cancel)
        cmd = [exe, "-input-charset", "utf-8", "-iso-level", "3", "-r", "-J", "-joliet-long", "-V", volume_label(label), "-o", out,
               "-graft-points"] + graft_args(items)
    return _run_iso(cmd, out, max(items_size(items), 1), on_progress, on_text, cancel)


def folder_to_iso(folder, out, label, on_progress=None, on_text=None, cancel=None, dvd_video=False):
    if not os.path.isdir(folder):
        raise MkisoError(tr('Složka neexistuje.'))
    cmd = build_command(folder, out, label, dvd_video)
    if not cmd:
        return pycdlib_iso(_walk_entries(folder), out, label, 1 if dvd_video else 3, dvd_video, on_progress, cancel)
    return _run_iso(cmd, out, max(folder_size(folder), 1), on_progress, on_text, cancel)


def _run_iso(cmd, out, total, on_progress, on_text, cancel):
    last = []

    def on_line(line):
        last.append(line)
        del last[:-6]
        if on_text:
            on_text(line)

    def tick():
        if on_progress and os.path.exists(out):
            on_progress(min(os.path.getsize(out) / total, 0.99))

    rc, cancelled = stream(cmd, on_line, cancel, tick)
    if cancelled:
        try:
            os.unlink(out)
        except OSError:
            pass
        raise Cancelled()
    if rc != 0 or not os.path.exists(out):
        try:
            os.unlink(out)
        except OSError:
            pass
        raise MkisoError(tr('Vytvoření ISO selhalo. {tail}').format(tail=" ".join(last[-3:])[:300]))
    if on_progress:
        on_progress(1.0)
    return {"path": out, "bytes": os.path.getsize(out)}
