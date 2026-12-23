"""Vypalování obrazů (xorriso / cdrdao), vymazání přepisovatelných disků a ověření zápisu."""
import os
import re
import time

from . import plat
from .drives import drive_info, eject, unmount
from .i18n import tr
from .images import Cancelled, human_size
from .procs import Throttle, run, stream, which

SECTOR = 2048
# xorriso: "xorriso : UPDATE :   16 of   57 MB written (fifo 99%) [buf  50%]   7.5x."
XORRISO_PROGRESS = re.compile(r"(\d+)\s+of\s+(\d+)\s+MB written(?:.*?\]\s*([\d.]+)x)?")
CDRDAO_PROGRESS = re.compile(r"Wrote\s+(\d+)\s+of\s+(\d+)\s+MB(?:.*?,\s*([\d.]+)x)?")


class BurnError(Exception):
    pass


def parse_progress(line):
    """Vrátí (zapsáno_MB, celkem_MB, rychlost_x|None) nebo None."""
    for rx in (XORRISO_PROGRESS, CDRDAO_PROGRESS):
        m = rx.search(line)
        if m:
            speed = float(m.group(3)) if m.group(3) else None
            return int(m.group(1)), int(m.group(2)), speed
    return None


def burn_command(image, dev, speed="auto", mode="sao", dummy=False, eject_after=False):
    """Sestaví příkaz pro vypálení. .cue → cdrdao (zachová audio stopy a sektory), vše ostatní → xorriso."""
    ext = os.path.splitext(image)[1].lower()
    spd = str(speed) if str(speed).isdigit() and int(speed) > 0 else ""
    if ext in (".cue", ".toc"):
        cmd = ["cdrdao", "write", "--device", dev, "-n"]
        if spd:
            cmd += ["--speed", spd]
        if dummy:
            cmd += ["--simulate"]
        if eject_after:
            cmd += ["--eject"]
        return cmd + [image]
    cmd = ["xorriso", "-as", "cdrecord", "-v", f"dev={dev}", "-sao" if mode != "tao" else "-tao"]
    if spd:
        cmd.append(f"speed={spd}")
    if dummy:
        cmd.append("-dummy")
    if eject_after:
        cmd.append("-eject")
    return cmd + [image]


def tool_for(image):
    return "cdrdao" if os.path.splitext(image)[1].lower() in (".cue", ".toc") else "xorriso"


def check_media(drive, image_size=0, kind_audio=False):
    """Posoudí, zda lze na vložený disk zapisovat. Vrací (úroveň 'ok'|'warn'|'error', text)."""
    if not drive:
        return "error", tr('Nenalezena žádná optická mechanika.')
    if not drive.get("can_write"):
        return "error", tr('Tato mechanika neumí vypalovat (jen čte).')
    if not drive["has_media"]:
        return "error", tr('Vložte prázdný zapisovatelný disk (CD-R, DVD±R, BD-R) nebo přepisovatelný disk.')
    if not drive["writable_type"]:
        return "error", tr('Vložený disk ({media}) je jen pro čtení. Vložte prázdný disk.').format(media=drive["media"])
    cap = drive.get("capacity") or 0
    if cap and image_size and image_size > cap:
        return "error", tr('Obraz ({img}) se na tento disk nevejde ({cap}). Použijte větší disk.').format(
            img=human_size(image_size), cap=human_size(cap))
    if drive["blank"]:
        return "ok", tr('{media} – prázdný disk, připraveno k vypálení.').format(media=drive["media"])
    if drive["rewritable"]:
        return "warn", tr('{media} obsahuje data. Před vypálením bude potřeba disk vymazat (Nástroje → Vymazat disk).').format(media=drive["media"])
    if kind_audio and drive["kind"] != "cd":
        return "error", tr('Audio obraz lze vypálit jen na CD.')
    return "error", tr('{media} už je zapsaný a nelze ho přepsat. Vložte prázdný disk.').format(media=drive["media"])


def _win_burn(image, dev, dummy, eject_after, on_text, cancel, on_busy):
    """Windows: ISO přes IMAPI2. BIN/CUE s daty se nejdřív převede na ISO; audio CUE nejde."""
    from . import images, winplat
    if os.path.splitext(image)[1].lower() in (".cue", ".toc"):
        files, tracks = images.parse_cue(image) if image.lower().endswith(".cue") else ([], [])
        if not tracks or all(t[1].upper() == "AUDIO" for t in tracks):
            raise BurnError(tr('Audio obrazy BIN/CUE ve Windows vypálit nelze. Použijte stránku Audio CD.'))
        image = images.prepare(image, on_text)
    if dummy and on_text:
        on_text(tr('Zkušební průchod Windows nepodporuje – disk se zapíše doopravdy.'))
    rc, out, cancelled = winplat.run_burn_script(winplat.burn_iso_script(dev, image, eject_after), dev,
                                                 on_text, cancel, on_busy)
    if cancelled:
        raise Cancelled()
    if rc != 0 or "DF:DONE" not in out:
        raise BurnError(tr('Vypalování selhalo. {tail}').format(tail=winplat.friendly(out, dev)))
    return {"image": image, "dummy": False}


def burn(image, dev, speed="auto", mode="sao", dummy=False, eject_after=False, on_progress=None,
         on_text=None, cancel=None, on_busy=None):
    """Vypálí obraz. on_progress(zapsáno_MB, celkem_MB, rychlost). Vrací dict."""
    if plat.IS_WIN:
        return _win_burn(image, dev, dummy, eject_after, on_text, cancel, on_busy)
    tool = tool_for(image)
    if not which(tool):
        raise BurnError(tr('Chybí nástroj „{tool}“ (balíček „{pkg}“).').format(
            tool=tool, pkg="xorriso" if tool == "xorriso" else "cdrdao"))
    unmount(dev)
    cmd = burn_command(image, dev, speed, mode, dummy, eject_after)
    last = []

    def on_line(line):
        last.append(line)
        del last[:-8]
        p = parse_progress(line)
        if p and on_progress:
            on_progress(*p)
        elif on_text:
            on_text(line)

    # cdrdao hledá soubory z CUE/TOC relativně k aktuální složce
    cwd = os.path.dirname(os.path.abspath(image)) if tool == "cdrdao" else None
    rc, cancelled = stream(cmd, on_line, cancel, cwd=cwd)
    if cancelled:
        raise Cancelled()
    if rc != 0:
        raise BurnError(tr('Vypalování selhalo (kód {rc}). {tail}').format(rc=rc, tail=" ".join(last[-3:])[:300]))
    return {"image": image, "dummy": dummy}


def verify(image, dev, on_progress=None, cancel=None, wait=90, pread=plat.pread):
    """Porovná obraz s vypáleným diskem. Vrací dict(ok, bytes, mismatch_at)."""
    ext = os.path.splitext(image)[1].lower()
    if ext in (".cue", ".toc"):
        return {"ok": None, "bytes": 0, "mismatch_at": None, "skipped": True}
    size = os.path.getsize(image)
    size -= size % SECTOR
    if dev.startswith("stdio:"):      # xorriso umí zapisovat i do souboru (testy)
        dev = dev[6:]
    # po vypálení trvá, než jádro znovu načte disk
    end = time.monotonic() + wait
    fd = None
    while time.monotonic() < end:
        if cancel and cancel():
            raise Cancelled()
        try:
            fd = plat.open_device(plat.raw_path(dev))
            if plat.fd_size(fd) >= size:
                break
            os.close(fd)
            fd = None
        except OSError:
            fd = None
        time.sleep(1.5)
    if fd is None:
        raise BurnError(tr('Disk se nepodařilo znovu načíst k ověření.'))
    th = Throttle(0.25)
    pos = 0
    try:
        with open(image, "rb") as f:
            while pos < size:
                if cancel and cancel():
                    raise Cancelled()
                n = min(4 * 1024 * 1024, size - pos)
                want = f.read(n)
                try:
                    got = pread(fd, n, pos)
                except OSError:
                    return {"ok": False, "bytes": pos, "mismatch_at": pos}
                if got != want[:len(got)] or len(got) < len(want):
                    at = pos
                    for i in range(0, min(len(got), len(want)), SECTOR):
                        if got[i:i + SECTOR] != want[i:i + SECTOR]:
                            at = pos + i
                            break
                    else:
                        at = pos + len(got)
                    return {"ok": False, "bytes": pos, "mismatch_at": at}
                pos += n
                if on_progress and th():
                    on_progress(pos, size)
    finally:
        os.close(fd)
    if on_progress:
        on_progress(size, size)
    return {"ok": True, "bytes": size, "mismatch_at": None}


def erase(dev, mode="fast", on_text=None, cancel=None):
    """Vymaže přepisovatelný disk (CD-RW, DVD±RW, BD-RE). mode: fast / full."""
    if plat.IS_WIN:
        from . import winplat
        rc, out, cancelled = winplat.run_burn_script(winplat.erase_script(dev, mode == "all"), dev, on_text, cancel)
        if cancelled:
            raise Cancelled()
        if rc != 0 or "DF:DONE" not in out:
            raise BurnError(tr('Vymazání selhalo (kód {rc}). {tail}').format(rc=rc, tail=winplat.friendly(out, dev)))
        return {"mode": mode}
    if not which("xorriso"):
        raise BurnError(tr('Chybí nástroj „xorriso“ (balíček „xorriso“).'))
    unmount(dev)
    cmd = ["xorriso", "-outdev", dev, "-blank", "all" if mode == "all" else "as_needed"]
    last = []

    def on_line(line):
        last.append(line)
        del last[:-6]
        if on_text:
            on_text(line)

    rc, cancelled = stream(cmd, on_line, cancel)
    if cancelled:
        raise Cancelled()
    if rc != 0:
        raise BurnError(tr('Vymazání selhalo (kód {rc}). {tail}').format(rc=rc, tail=" ".join(last[-3:])[:300]))
    return {"mode": mode}
