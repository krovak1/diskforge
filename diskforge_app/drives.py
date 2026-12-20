"""Optické mechaniky: detekce, stav vloženého disku, vysunutí."""
import glob
import json
import os
import time

from . import plat
from .i18n import tr
from .procs import run, which

if not plat.IS_WIN:
    import fcntl

CDROMEJECT = 0x5309
CDROMCLOSETRAY = 0x5319

# kapacity médií (bajty) – odhad podle typu
CAPACITY = {"CD": 737_280_000, "DVD": 4_700_372_992, "DVD DL": 8_547_991_552,
            "BD": 25_025_314_816, "BD DL": 50_050_629_632}

# pořadí je důležité: nejspecifičtější typy první
_MEDIA_PROPS = [
    ("ID_CDROM_MEDIA_BD_RE", "BD-RE", "bd", True, True),
    ("ID_CDROM_MEDIA_BD_R", "BD-R", "bd", False, True),
    ("ID_CDROM_MEDIA_BD", "BD-ROM", "bd", False, False),
    ("ID_CDROM_MEDIA_DVD_PLUS_RW_DL", "DVD+RW DL", "dvd_dl", True, True),
    ("ID_CDROM_MEDIA_DVD_PLUS_R_DL", "DVD+R DL", "dvd_dl", False, True),
    ("ID_CDROM_MEDIA_DVD_PLUS_RW", "DVD+RW", "dvd", True, True),
    ("ID_CDROM_MEDIA_DVD_PLUS_R", "DVD+R", "dvd", False, True),
    ("ID_CDROM_MEDIA_DVD_RAM", "DVD-RAM", "dvd", True, True),
    ("ID_CDROM_MEDIA_DVD_RW", "DVD-RW", "dvd", True, True),
    ("ID_CDROM_MEDIA_DVD_R", "DVD-R", "dvd", False, True),
    ("ID_CDROM_MEDIA_DVD", "DVD-ROM", "dvd", False, False),
    ("ID_CDROM_MEDIA_CD_RW", "CD-RW", "cd", True, True),
    ("ID_CDROM_MEDIA_CD_R", "CD-R", "cd", False, True),
    ("ID_CDROM_MEDIA_CD", "CD-ROM", "cd", False, False),
]
_WRITER_PROPS = ("ID_CDROM_CD_R", "ID_CDROM_CD_RW", "ID_CDROM_DVD_R", "ID_CDROM_DVD_RW", "ID_CDROM_DVD_RAM",
                 "ID_CDROM_DVD_PLUS_R", "ID_CDROM_DVD_PLUS_RW", "ID_CDROM_BD_R", "ID_CDROM_BD_RE")


def human_size(n):
    n = float(n or 0)
    for u in ("B", "kB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}".replace(".", ",")
        n /= 1000


def parse_props(text):
    props = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            props[k.strip()] = v.strip()
    return props


def udev_props(dev):
    rc, out = run(["udevadm", "info", "-q", "property", "-n", dev], timeout=10)
    return parse_props(out) if rc == 0 else {}


def device_size(dev):
    """Velikost média v bajtech (0 = žádný disk / audio CD)."""
    if plat.IS_WIN:
        try:
            fd = plat.open_device(plat.raw_path(dev))
        except OSError:
            return 0
        try:
            return plat.fd_size(fd)
        finally:
            os.close(fd)
    try:
        fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return 0
    try:
        return os.lseek(fd, 0, os.SEEK_END)
    except OSError:
        return 0
    finally:
        os.close(fd)


def mountpoint(dev):
    if plat.IS_WIN:
        from . import winplat
        l = winplat.letter_of(dev)
        return (l + "\\") if l and winplat.volume_label_fs(l)[1] else ""
    rc, out = run(["findmnt", "-n", "-o", "TARGET", "-S", dev], timeout=5)
    return out.strip().splitlines()[0] if rc == 0 and out.strip() else ""


def media_from_props(p):
    """Z vlastností udev sestaví popis disku (bez přístupu k hardwaru – testovatelné)."""
    d = {"has_media": p.get("ID_CDROM_MEDIA") == "1", "media": "", "kind": "", "rewritable": False,
         "writable_type": False, "state": "", "blank": False, "complete": False, "tracks": 0,
         "audio_tracks": 0, "data_tracks": 0, "sessions": 0, "label": "", "fstype": "", "capacity": 0}
    if not d["has_media"]:
        return d
    for key, name, kind, rw, wr in _MEDIA_PROPS:
        if p.get(key) == "1":
            d.update(media=name, kind=kind, rewritable=rw, writable_type=wr)
            break
    if not d["media"]:
        d["media"] = tr('Disk')
    d["state"] = p.get("ID_CDROM_MEDIA_STATE", "")
    d["blank"] = d["state"] == "blank"
    d["complete"] = d["state"] == "complete"

    def num(k):
        try:
            return int(p.get(k, "0"))
        except ValueError:
            return 0
    d["tracks"] = num("ID_CDROM_MEDIA_TRACK_COUNT")
    d["audio_tracks"] = num("ID_CDROM_MEDIA_TRACK_COUNT_AUDIO")
    d["data_tracks"] = num("ID_CDROM_MEDIA_TRACK_COUNT_DATA")
    d["sessions"] = num("ID_CDROM_MEDIA_SESSION_COUNT")
    d["label"] = p.get("ID_FS_LABEL", "")
    d["fstype"] = p.get("ID_FS_TYPE", "")
    d["capacity"] = CAPACITY.get({"cd": "CD", "dvd": "DVD", "dvd_dl": "DVD DL", "bd": "BD"}.get(d["kind"], ""), 0)
    if d["kind"] == "bd" and "DL" in p.get("ID_CDROM_MEDIA_BD_DL", ""):
        d["capacity"] = CAPACITY["BD DL"]
    return d


def describe_media(d):
    """Krátký lidský popis disku, např. 'Audio CD · 12 stop' nebo 'DVD+R · prázdný · 4,7 GB'."""
    if not d["has_media"]:
        return tr('Žádný disk')
    parts = []
    if d["audio_tracks"] and not d["data_tracks"]:
        parts.append(tr('Audio CD'))
        parts.append(tr('{n} stop').format(n=d["audio_tracks"]))
    else:
        parts.append(d["media"])
        if d["blank"]:
            parts.append(tr('prázdný'))
        elif d["audio_tracks"] and d["data_tracks"]:
            parts.append(tr('smíšený (audio + data)'))
        if d["label"]:
            parts.append(d["label"])
    if d["blank"] and d["capacity"]:
        parts.append(human_size(d["capacity"]))
    elif d.get("size"):
        parts.append(human_size(d["size"]))
    return " · ".join(parts)


def drive_caps(p):
    caps = {k: p.get(k) == "1" for k in _WRITER_PROPS}
    return caps, any(caps.values())


def drive_info(dev, props=None):
    if plat.IS_WIN:
        from . import winplat
        l = winplat.letter_of(dev)
        return next((d for d in winplat.drive_infos() if d["dev"] == l), None) or winplat.build_drive(l, False, "", "", None, None)
    p = props if props is not None else udev_props(dev)
    caps, can_write = drive_caps(p)
    vendor = p.get("ID_VENDOR", "").replace("_", " ").strip()
    model = p.get("ID_MODEL", "").replace("_", " ").strip()
    info = {"dev": dev, "name": (vendor + " " + model).strip() or dev, "caps": caps, "can_write": can_write}
    info.update(media_from_props(p))
    info["size"] = device_size(dev) if info["has_media"] else 0
    info["mount"] = mountpoint(dev) if info["has_media"] else ""
    info["text"] = describe_media(info)
    return info


def list_devices():
    if plat.IS_WIN:
        from . import winplat
        return winplat.list_letters()
    rc, out = run(["lsblk", "-J", "-d", "-o", "PATH,TYPE"], timeout=10)
    devs = []
    if rc == 0:
        try:
            for d in json.loads(out).get("blockdevices", []):
                if d.get("type") == "rom":
                    devs.append(d["path"])
        except (ValueError, KeyError):
            pass
    if not devs:
        devs = sorted(glob.glob("/dev/sr[0-9]*"))
    return devs


def list_drives():
    if plat.IS_WIN:
        from . import winplat
        return winplat.drive_infos()
    return [drive_info(d) for d in list_devices()]


def _ioctl(dev, req):
    try:
        fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        fcntl.ioctl(fd, req)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def eject(dev):
    if plat.IS_WIN:
        from . import winplat
        return winplat.eject(dev)
    unmount(dev)
    if which("eject"):
        rc, _ = run(["eject", dev], timeout=20)
        if rc == 0:
            return True
    return _ioctl(dev, CDROMEJECT)


def close_tray(dev):
    if plat.IS_WIN:
        from . import winplat
        return winplat.close_tray(dev)
    if which("eject"):
        rc, _ = run(["eject", "-t", dev], timeout=20)
        if rc == 0:
            return True
    return _ioctl(dev, CDROMCLOSETRAY)


def unmount(dev):
    if plat.IS_WIN:
        return True
    if mountpoint(dev):
        run(["udisksctl", "unmount", "-b", dev], timeout=30)
        return not mountpoint(dev)
    return True


def wait_for_media(dev, want_blank=False, timeout=1800, cancel=None, on_wait=None):
    """Čeká na vložení disku (volitelně prázdného zapisovatelného). Vrací drive_info, nebo None při zrušení/čase."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cancel and cancel():
            return None
        info = drive_info(dev)
        if info["has_media"] and (not want_blank or (info["blank"] and info["writable_type"])):
            return info
        if on_wait:
            on_wait(info)
        time.sleep(1.5)
    return None
