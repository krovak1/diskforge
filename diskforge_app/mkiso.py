"""ISO ze složky (xorriso v režimu mkisofs, záložně genisoimage/mkisofs)."""
import os
import re

from .i18n import tr
from .images import Cancelled
from .procs import stream, which


class MkisoError(Exception):
    pass


def volume_label(text):
    t = re.sub(r"[^A-Za-z0-9_ .-]", "_", text or "DISK").strip()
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
            return [exe, "-dvd-video", "-udf", "-V", label, "-o", out, folder]
        if which("xorriso"):
            # xorriso zná jen ISO 9660 (bez UDF); soubory DVD mají jména 8.3, takže to většina přehrávačů přečte
            return ["xorriso", "-as", "mkisofs", "-iso-level", "1", "-V", label, "-o", out, folder]
        return None
    if which("xorriso"):
        return ["xorriso", "-as", "mkisofs", "-iso-level", "3", "-r", "-J", "-joliet-long",
                "-V", label, "-o", out, folder]
    exe = which("genisoimage") or which("mkisofs")
    if exe:
        return [exe, "-iso-level", "3", "-r", "-J", "-joliet-long", "-udf", "-V", label, "-o", out, folder]
    return None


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
        cmd = [exe, "-as", "mkisofs", "-iso-level", "3", "-r", "-J", "-joliet-long", "-V", volume_label(label),
               "-o", out, "-graft-points"] + graft_args(items)
    else:
        exe = which("genisoimage") or which("mkisofs")
        if not exe:
            raise MkisoError(tr('Chybí nástroj pro tvorbu ISO (balíček „xorriso“).'))
        cmd = [exe, "-iso-level", "3", "-r", "-J", "-joliet-long", "-V", volume_label(label), "-o", out,
               "-graft-points"] + graft_args(items)
    return _run_iso(cmd, out, max(items_size(items), 1), on_progress, on_text, cancel)


def folder_to_iso(folder, out, label, on_progress=None, on_text=None, cancel=None, dvd_video=False):
    if not os.path.isdir(folder):
        raise MkisoError(tr('Složka neexistuje.'))
    cmd = build_command(folder, out, label, dvd_video)
    if not cmd:
        raise MkisoError(tr('Chybí nástroj pro tvorbu ISO (balíček „xorriso“).'))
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
