"""Windows: mechaniky, připojení ISO, vypalování (IMAPI2), čtení audio CD – bez dalších programů.

Vše využívá jen to, co Windows obsahuje (ctypes + PowerShell + IMAPI2). Moduly jsou importovatelné i na Linuxu
(kvůli testům); volání Windows API probíhá až uvnitř funkcí."""
import json
import os
import re
import struct
import time

from .i18n import tr
from .procs import powershell

# ---------------------------------------------------------------- typy médií IMAPI2
# číslo → (název, druh, přepisovatelné, zapisovatelné)
MEDIA = {
    1: ("CD-ROM", "cd", False, False), 2: ("CD-R", "cd", False, True), 3: ("CD-RW", "cd", True, True),
    4: ("DVD-ROM", "dvd", False, False), 5: ("DVD-RAM", "dvd", True, True), 6: ("DVD+R", "dvd", False, True),
    7: ("DVD+RW", "dvd", True, True), 8: ("DVD+R DL", "dvd_dl", False, True), 9: ("DVD-R", "dvd", False, True),
    10: ("DVD-RW", "dvd", True, True), 11: ("DVD-R DL", "dvd_dl", False, True), 13: ("DVD+RW DL", "dvd_dl", True, True),
    14: ("HD DVD-ROM", "dvd", False, False), 15: ("HD DVD-R", "dvd", False, True), 16: ("HD DVD-RAM", "dvd", True, True),
    17: ("BD-ROM", "bd", False, False), 18: ("BD-R", "bd", False, True), 19: ("BD-RE", "bd", True, True),
}

IOCTL_STORAGE_CHECK_VERIFY = 0x2D4800
IOCTL_DISK_GET_LENGTH_INFO = 0x7405C
IOCTL_CDROM_READ_TOC = 0x24000
IOCTL_CDROM_RAW_READ = 0x2403E
GENERIC_READ = 0x80000000
FILE_SHARE_RW = 3
OPEN_EXISTING = 3
INVALID_HANDLE = -1


def psq(text):
    """Řetězec do jednoduchých uvozovek PowerShellu."""
    return "'" + str(text).replace("'", "''") + "'"


def letter_of(dev):
    """'D:' / 'D:\\' / '\\\\.\\D:' → 'D:'"""
    m = re.search(r"([A-Za-z]):", dev or "")
    return (m.group(1).upper() + ":") if m else ""


# ---------------------------------------------------------------- Win32 přes ctypes
def _k32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def _open_handle(letter, access=GENERIC_READ):
    k = _k32()
    h = k.CreateFileW("\\\\.\\" + letter_of(letter), access, FILE_SHARE_RW, None, OPEN_EXISTING, 0, None)
    return None if h in (None, INVALID_HANDLE, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF) else h


def _ioctl(handle, code, inbuf=None, outsize=0):
    """Vrátí bajty výstupu, nebo None při chybě."""
    import ctypes
    from ctypes import wintypes
    k = _k32()
    out = ctypes.create_string_buffer(max(outsize, 1))
    ret = wintypes.DWORD(0)
    inp = ctypes.create_string_buffer(inbuf, len(inbuf)) if inbuf else None
    ok = k.DeviceIoControl(handle, code, inp, len(inbuf) if inbuf else 0, out, outsize, ctypes.byref(ret), None)
    return out.raw[:ret.value] if ok else None


def list_letters():
    """Písmena optických mechanik (typ DRIVE_CDROM)."""
    import ctypes
    k = ctypes.WinDLL("kernel32")
    mask = k.GetLogicalDrives()
    res = []
    for i in range(26):
        if mask & (1 << i):
            root = f"{chr(65 + i)}:\\"
            if k.GetDriveTypeW(root) == 5:
                res.append(f"{chr(65 + i)}:")
    return res


def media_present(letter):
    h = _open_handle(letter, 0)
    if h is None:
        return False
    try:
        return _ioctl(h, IOCTL_STORAGE_CHECK_VERIFY) is not None
    finally:
        _k32().CloseHandle(h)


def volume_label_fs(letter):
    import ctypes
    k = ctypes.WinDLL("kernel32")
    label = ctypes.create_unicode_buffer(261)
    fs = ctypes.create_unicode_buffer(261)
    ok = k.GetVolumeInformationW(letter_of(letter) + "\\", label, 261, None, None, None, fs, 261)
    return (label.value, fs.value) if ok else ("", "")


def handle_length(fd):
    """Velikost zařízení otevřeného přes os.open (IOCTL_DISK_GET_LENGTH_INFO)."""
    import msvcrt
    out = _ioctl(msvcrt.get_osfhandle(fd), IOCTL_DISK_GET_LENGTH_INFO, None, 8)
    return struct.unpack("<q", out[:8])[0] if out and len(out) >= 8 else 0


def parse_toc(raw):
    """Výstup IOCTL_CDROM_READ_TOC → dict(tracks=[(číslo, délka, začátek, data?)], leadout), sektory od 0."""
    if len(raw) < 4:
        return None
    first, last = raw[2], raw[3]
    entries = []
    for i in range((len(raw) - 4) // 8):
        r = raw[4 + i * 8:12 + i * 8]
        if len(r) < 8:
            break
        control, number = r[1] & 0xF, r[2]
        m, s, f = r[5], r[6], r[7]
        entries.append((number, control, (m * 60 + s) * 75 + f - 150))
    lead = next((lba for n, _c, lba in entries if n == 0xAA), None)
    tr_ = [(n, c, lba) for n, c, lba in entries if first <= n <= last]
    if lead is None or not tr_:
        return None
    tracks = []
    for i, (n, c, lba) in enumerate(tr_):
        end = tr_[i + 1][2] if i + 1 < len(tr_) else lead
        tracks.append((n, end - lba, lba, bool(c & 4)))
    return {"tracks": [(n, ln, b) for n, ln, b, _d in tracks], "leadout": lead, "data": [t[3] for t in tracks]}


def read_toc(letter):
    h = _open_handle(letter)
    if h is None:
        return None
    try:
        raw = _ioctl(h, IOCTL_CDROM_READ_TOC, None, 804)
    finally:
        _k32().CloseHandle(h)
    return parse_toc(raw) if raw else None


class AudioReader:
    """Čtení audio sektorů (2352 B) přes IOCTL_CDROM_RAW_READ."""

    def __init__(self, letter):
        self.h = _open_handle(letter)
        if self.h is None:
            raise OSError(tr('Mechaniku {dev} se nepodařilo otevřít.').format(dev=letter))

    def read(self, lba, count):
        for _ in range(3):
            info = struct.pack("<qLL", lba * 2048, count, 2)       # 2 = CDDA
            out = _ioctl(self.h, IOCTL_CDROM_RAW_READ, info, count * 2352)
            if out and len(out) == count * 2352:
                return out
            time.sleep(0.2)
        raise OSError(tr('Čtení sektoru {n} se nezdařilo.').format(n=lba))

    def close(self):
        if self.h:
            _k32().CloseHandle(self.h)
            self.h = None


def mci(command):
    import ctypes
    return ctypes.WinDLL("winmm").mciSendStringW(command, None, 0, None)


def eject(letter):
    l = letter_of(letter)
    mci(f"open {l} type cdaudio alias dfcd")
    ok = mci("set dfcd door open") == 0
    mci("close dfcd")
    return ok


def close_tray(letter):
    l = letter_of(letter)
    mci(f"open {l} type cdaudio alias dfcd")
    ok = mci("set dfcd door closed") == 0
    mci("close dfcd")
    return ok


# ---------------------------------------------------------------- PowerShell + IMAPI2
PS_STREAM = r"""
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class DfStream {
  [DllImport("shlwapi.dll", CharSet=CharSet.Unicode, PreserveSig=false)]
  static extern void SHCreateStreamOnFileEx(string f, uint mode, uint attr, bool create, IStream templ, out IStream s);
  public static IStream Open(string path) { IStream s; SHCreateStreamOnFileEx(path, 0x20, 0x80, false, null, out s); return s; }
}
"@
"""

PS_REC = r"""
$ErrorActionPreference = 'Stop'
function Get-Rec($letter) {
  $m = New-Object -ComObject IMAPI2.MsftDiscMaster2
  foreach ($id in $m) {
    $r = New-Object -ComObject IMAPI2.MsftDiscRecorder2
    $r.InitializeDiscRecorder($id)
    foreach ($p in $r.VolumePathNames) { if ($p.Substring(0, 2) -ieq $letter) { return $r } }
  }
  throw 'NO_RECORDER'
}
"""

PS_INFO = PS_REC + r"""
$res = @()
$m = New-Object -ComObject IMAPI2.MsftDiscMaster2
foreach ($id in $m) {
  try {
    $r = New-Object -ComObject IMAPI2.MsftDiscRecorder2
    $r.InitializeDiscRecorder($id)
    $letter = ''
    foreach ($p in $r.VolumePathNames) { $letter = $p.Substring(0, 2); break }
    $o = @{ letter = $letter; vendor = [string]$r.VendorId; product = [string]$r.ProductId; write = $false;
            media = 0; blank = $false; free = 0; total = 0 }
    try {
      $f = New-Object -ComObject IMAPI2.MsftDiscFormat2Data
      $o.write = [bool]$f.IsRecorderSupported($r)
      $f.Recorder = $r
      $o.media = [int]$f.CurrentPhysicalMediaType
      $o.blank = [bool]$f.MediaHeuristicallyBlank
      $o.free = [long]$f.FreeSectorsOnMedia
      $o.total = [long]$f.TotalSectorsOnMedia
    } catch { }
    $res += $o
  } catch { }
}
ConvertTo-Json -InputObject @($res) -Compress
"""


def _json(out):
    m = re.search(r"(\[.*\]|\{.*\})\s*$", out.strip(), re.S)
    try:
        d = json.loads(m.group(1)) if m else []
    except ValueError:
        return []
    return d if isinstance(d, list) else [d]


_imapi_cache = {"sig": None, "data": {}}


def imapi_info(force=False, sig=None):
    """Údaje o zapisovačkách z IMAPI2 (nejde rychle – výsledek se drží, dokud se nezmění disky)."""
    if not force and sig is not None and sig == _imapi_cache["sig"]:
        return _imapi_cache["data"]
    rc, out = powershell(PS_INFO, timeout=45)
    data = {}
    if rc == 0:
        for o in _json(out):
            if o.get("letter"):
                data[o["letter"].upper()] = o
    _imapi_cache.update(sig=sig, data=data)
    return data


def build_drive(letter, present, label, fs, toc, im, size=0):
    """Z údajů Windows sestaví slovník stejného tvaru jako drives.media_from_props (testovatelné bez hardwaru)."""
    from .drives import CAPACITY, describe_media
    im = im or {}
    name = (str(im.get("vendor", "")).strip() + " " + str(im.get("product", "")).strip()).strip() or letter
    d = {"dev": letter, "name": f"{name} ({letter})", "caps": {}, "can_write": bool(im.get("write")),
         "has_media": bool(present), "media": "", "kind": "", "rewritable": False, "writable_type": False,
         "state": "", "blank": False, "complete": False, "tracks": 0, "audio_tracks": 0, "data_tracks": 0,
         "sessions": 0, "label": label or "", "fstype": fs or "", "capacity": 0, "size": 0, "mount": ""}
    if not present:
        d["text"] = describe_media(d)
        return d
    m = MEDIA.get(int(im.get("media") or 0))
    if m:
        d["media"], d["kind"], d["rewritable"], d["writable_type"] = m
    else:
        d["media"] = tr('Disk')
        d["kind"] = "dvd" if size > 900_000_000 else "cd"
    if toc:
        n_data = sum(1 for x in toc["data"] if x)
        d["tracks"], d["data_tracks"], d["audio_tracks"] = len(toc["data"]), n_data, len(toc["data"]) - n_data
    elif fs:
        d["tracks"] = d["data_tracks"] = 1
    d["blank"] = bool(im.get("blank")) and not fs
    d["complete"] = not d["blank"]
    d["state"] = "blank" if d["blank"] else "complete"
    total = int(im.get("total") or 0) * 2048
    free = int(im.get("free") or 0) * 2048
    d["capacity"] = free if d["blank"] and free else (total or CAPACITY.get({"cd": "CD", "dvd": "DVD", "dvd_dl": "DVD DL",
                                                                              "bd": "BD"}.get(d["kind"], ""), 0))
    d["size"] = size if (fs and not d["blank"]) else 0
    d["mount"] = letter + "\\" if fs else ""
    d["text"] = describe_media(d)
    return d


def drive_infos():
    letters = list_letters()
    state = []
    for l in letters:
        pres = media_present(l)
        label, fs = volume_label_fs(l) if pres else ("", "")
        state.append((l, pres, label, fs))
    im = imapi_info(sig=tuple(state)) if letters else {}
    res = []
    for l, pres, label, fs in state:
        toc = read_toc(l) if pres else None
        size = 0
        if pres and fs:
            h = _open_handle(l)
            if h is not None:
                try:
                    out = _ioctl(h, IOCTL_DISK_GET_LENGTH_INFO, None, 8)
                    size = struct.unpack("<q", out[:8])[0] if out and len(out) >= 8 else 0
                finally:
                    _k32().CloseHandle(h)
        res.append(build_drive(l, pres, label, fs, toc, im.get(l), size))
    return res


# ---------------------------------------------------------------- vypalování
ERRORS = {
    "NO_RECORDER": 'Mechanika {dev} nebyla nalezena.',
    "MEDIA_UNSUPPORTED": 'Vložený disk tato mechanika nepodporuje.',
    "MEDIA_NOT_BLANK": 'Disk není prázdný. Přepisovatelný disk nejdřív vymažte (Nástroje → Vymazat disk).',
}


def friendly(out, dev=""):
    for key, msg in ERRORS.items():
        if key in out:
            return tr(msg).format(dev=dev)
    lines = [l for l in out.splitlines() if l.strip() and "At line" not in l and "CategoryInfo" not in l
             and "FullyQualifiedErrorId" not in l and not l.strip().startswith("+")]
    return (lines[-1] if lines else out).strip()[:300]


def burn_iso_script(dev, image, eject_after=False):
    s = PS_STREAM + PS_REC + f"""
$r = Get-Rec {psq(letter_of(dev))}
$f = New-Object -ComObject IMAPI2.MsftDiscFormat2Data
$f.Recorder = $r
$f.ClientName = 'DiskForge'
if (-not $f.IsCurrentMediaSupported($r)) {{ throw 'MEDIA_UNSUPPORTED' }}
if (-not $f.MediaHeuristicallyBlank) {{ throw 'MEDIA_NOT_BLANK' }}
$f.ForceMediaToBeClosed = $true
$s = [DfStream]::Open({psq(image)})
Write-Output 'DF:WRITE'
$f.Write($s)
Write-Output 'DF:DONE'
"""
    if eject_after:
        s += "$r.EjectMedia()\n"
    return s


def audio_burn_script(dev, pcm_files, eject_after=False):
    lst = ",".join(psq(p) for p in pcm_files)
    s = PS_STREAM + PS_REC + f"""
$r = Get-Rec {psq(letter_of(dev))}
$f = New-Object -ComObject IMAPI2.MsftDiscFormat2TrackAtOnce
$f.Recorder = $r
$f.ClientName = 'DiskForge'
if (-not $f.IsCurrentMediaSupported($r)) {{ throw 'MEDIA_UNSUPPORTED' }}
$f.PrepareMedia()
$i = 0
foreach ($p in @({lst})) {{
  $i++
  Write-Output "DF:TRACK $i"
  $f.AddAudioTrack([DfStream]::Open($p))
}}
$f.ReleaseMedia()
Write-Output 'DF:DONE'
"""
    if eject_after:
        s += "$r.EjectMedia()\n"
    return s


def erase_script(dev, full=False):
    return PS_REC + f"""
$r = Get-Rec {psq(letter_of(dev))}
$e = New-Object -ComObject IMAPI2.MsftDiscFormat2Erase
$e.Recorder = $r
$e.ClientName = 'DiskForge'
$e.FullErase = {'$true' if full else '$false'}
if (-not $e.IsCurrentMediaSupported($r)) {{ throw 'MEDIA_UNSUPPORTED' }}
Write-Output 'DF:ERASE'
$e.EraseMedia()
Write-Output 'DF:DONE'
"""


def run_burn_script(script, dev, on_text=None, cancel=None, on_busy=None, tracks_total=0, on_track=None):
    """Spustí skript IMAPI2. Vrací (rc, výstup, zrušeno). Chybu převede na srozumitelný text."""
    start = time.monotonic()
    state = {"n": 0}
    lines = []

    def on_line(t):
        lines.append(t)
        m = re.match(r"DF:TRACK (\d+)", t)
        if m and on_track:
            on_track(int(m.group(1)))
        elif on_text and not t.startswith("DF:"):
            on_text(t)

    def watcher():
        return cancel() if cancel else False

    ticks = {"last": 0.0}

    def cancel_or_tick():
        now = time.monotonic()
        if on_busy and now - ticks["last"] >= 1.0:
            ticks["last"] = now
            on_busy(now - start)
        return watcher()

    rc, out = powershell(script, on_text=on_line, cancel=cancel_or_tick)
    return rc, out, rc == -1
