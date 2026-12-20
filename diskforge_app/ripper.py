"""Vytvoření obrazu z fyzického disku: ISO (datové disky) nebo BIN/CUE (audio, smíšené, vše po sektorech)."""
import hashlib
import os
import re
import time

from . import plat
from .i18n import tr
from .images import Cancelled, iso_pvd
from .procs import Throttle, run, stream, which

SECTOR = 2048


class RipError(Exception):
    pass


def choose_format(drive, wanted="auto"):
    """'iso' nebo 'bincue' podle disku a volby uživatele."""
    if wanted in ("iso", "bincue"):
        return wanted
    if drive.get("audio_tracks"):
        return "bincue"
    return "iso"


def rip_iso(src, out, on_progress=None, cancel=None, skip_errors=True, trim=True, want_hash=True,
            chunk_sectors=128, max_bad=5000, retries=2, pread=plat.pread):
    """Přečte disk (nebo soubor) do ISO. Nečitelné sektory nahradí nulami (pokud skip_errors).

    on_progress(done, total, speed_bytes_per_s). Vrací dict: bytes, bad, bad_ranges, sha256.
    """
    try:
        fd = plat.open_device(plat.raw_path(src))
    except OSError as e:
        raise RipError(tr('Nelze otevřít {dev}: {err}').format(dev=src, err=e.strerror or e))
    try:
        total = plat.fd_size(fd)
        if total <= 0:
            raise RipError(tr('V mechanice není datový disk (nebo má nulovou velikost). U audio CD zvolte BIN/CUE.'))
        if trim:
            pvd = iso_pvd(fd)
            if pvd and 0 < pvd["bytes"] < total:
                total = pvd["bytes"]
        total -= total % SECTOR
        h = hashlib.sha256() if want_hash else None
        bad = 0
        bad_ranges = []
        pos = 0
        started = time.monotonic()
        th = Throttle(0.25)
        with open(out, "wb") as f:
            try:
                while pos < total:
                    if cancel and cancel():
                        raise Cancelled()
                    n = min(chunk_sectors * SECTOR, total - pos)
                    try:
                        data = pread(fd, n, pos)
                        if len(data) < n:
                            if not data:
                                raise OSError(5, "EOF")
                            data += _read_sectors(fd, pos + len(data), n - len(data), pread, retries,
                                                  skip_errors, bad_ranges)
                    except OSError:
                        if not skip_errors:
                            raise RipError(tr('Chyba čtení na pozici {pos} MB. Zapněte přeskakování chyb, nebo disk očistěte.').format(pos=pos // 1048576))
                        data = _read_sectors(fd, pos, n, pread, retries, skip_errors, bad_ranges)
                    bad = sum(r[1] for r in bad_ranges)
                    if bad > max_bad:
                        raise RipError(tr('Příliš mnoho nečitelných sektorů ({n}) – disk je poškozený nebo špinavý.').format(n=bad))
                    f.write(data)
                    if h:
                        h.update(data)
                    pos += n
                    if on_progress and th():
                        el = max(time.monotonic() - started, 0.001)
                        on_progress(pos, total, pos / el)
            except Cancelled:
                f.close()
                _rm(out)
                raise
            except RipError:
                f.close()
                _rm(out)
                raise
        if on_progress:
            on_progress(total, total, total / max(time.monotonic() - started, 0.001))
        return {"bytes": total, "bad": bad, "bad_ranges": bad_ranges[:50],
                "sha256": h.hexdigest() if h else ""}
    finally:
        os.close(fd)


def _read_sectors(fd, pos, n, pread, retries, skip_errors, bad_ranges):
    """Čte po sektorech; nečitelné nahradí nulami a zapíše do bad_ranges jako (offset, počet sektorů)."""
    out = bytearray()
    off = pos
    end = pos + n
    while off < end:
        got = None
        for _ in range(retries + 1):
            try:
                got = pread(fd, SECTOR, off)
                if len(got) == SECTOR:
                    break
                got = None
            except OSError:
                got = None
        if got is None:
            if bad_ranges and bad_ranges[-1][0] + bad_ranges[-1][1] * SECTOR == off:
                bad_ranges[-1] = (bad_ranges[-1][0], bad_ranges[-1][1] + 1)
            else:
                bad_ranges.append((off, 1))
            got = bytes(SECTOR)
        out += got
        off += SECTOR
    return bytes(out)


def _rm(path):
    try:
        os.unlink(path)
    except OSError:
        pass


def rip_bincue(dev, base, on_text=None, cancel=None, tick=None):
    """Přečte celý disk po sektorech do BIN/CUE přes cdrdao (+ toc2cue). base = cesta bez přípony."""
    if plat.IS_WIN:
        raise RipError(tr('Vytvoření BIN/CUE není ve Windows k dispozici. Datové disky ukládejte jako ISO, audio CD převeďte na soubory.'))
    if not which("cdrdao"):
        raise RipError(tr('Pro BIN/CUE chybí nástroj „cdrdao“. Nainstalujte balíček „cdrdao“.'))
    folder, name = os.path.split(base)
    folder = folder or "."
    toc, binf, cue = name + ".toc", name + ".bin", name + ".cue"
    for f in (toc, binf, cue):
        _rm(os.path.join(folder, f))
    cmd = ["cdrdao", "read-cd", "--read-raw", "--device", dev, "--driver", "generic-mmc-raw",
           "--datafile", binf, toc]
    rc, cancelled = stream(cmd, on_text or (lambda s: None), cancel, tick, cwd=folder)
    if cancelled:
        for f in (toc, binf, cue):
            _rm(os.path.join(folder, f))
        raise Cancelled()
    if rc != 0 or not os.path.exists(os.path.join(folder, binf)):
        for f in (toc, binf):
            _rm(os.path.join(folder, f))
        raise RipError(tr('Čtení disku se nezdařilo (cdrdao skončil s chybou {rc}).').format(rc=rc))
    if which("toc2cue"):
        rc, outp = run(["toc2cue", toc, cue], timeout=60, cwd=folder)
    else:
        rc, outp = 1, ""
    if rc != 0 or not os.path.exists(os.path.join(folder, cue)):
        _write_simple_cue(os.path.join(folder, cue), binf)
    _rm(os.path.join(folder, toc))
    return {"bin": os.path.join(folder, binf), "cue": os.path.join(folder, cue),
            "bytes": os.path.getsize(os.path.join(folder, binf))}


def _write_simple_cue(path, binname):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f'FILE "{binname}" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n')


# Průběh cdrdao: "Wrote 123 of 700 MB (Buffers 100% 99%, 8.0x)." (zápis) – u čtení jen text bez procent
CDRDAO_WRITE = re.compile(r"Wrote\s+(\d+)\s+of\s+(\d+)\s+MB")
