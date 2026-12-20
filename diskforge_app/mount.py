"""Virtuální mechanika: připojení obrazů přes udisks2 (loop zařízení, bez práv správce)."""
import json
import os
import re

from . import plat
from .config import DATA_DIR, MOUNTS_FILE
from .i18n import tr
from .images import prepare
from .procs import powershell, run, which

MOUNT_ROOTS = ("/run/media/", "/media/", "/mnt/")


def friendly(err):
    msg = str(err)
    low = msg.lower()
    if "not authorized" in low or "authentication" in low:
        return tr('Chybí oprávnění k připojení disku (polkit).')
    if "unknown filesystem" in low or "not a mountable" in low or "wrong fs type" in low:
        return tr('Obraz neobsahuje podporovaný souborový systém nebo je poškozený.')
    if "busy" in low:
        return tr('Disk je právě používán. Zavřete okna a aplikace, které s ním pracují.')
    if plat.IS_WIN and ("access" in low and "denied" in low):
        return tr('Windows odmítl připojení obrazu. Obraz nesmí být na síťovém disku ani ve složce bez oprávnění.')
    if "command not found" in low:
        return tr('Chybí systémový nástroj udisks2 (balíček „udisks2“).')
    return msg.strip()


def _udisks(*args):
    rc, out = run(["udisksctl", *args], timeout=60)
    if rc != 0:
        raise RuntimeError(friendly(out))
    return out.strip()


def _load_map():
    try:
        with open(MOUNTS_FILE, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_map(m):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(MOUNTS_FILE, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False)
    except OSError:
        pass


def partitions(dev):
    rc, out = run(["lsblk", "-ln", "-o", "PATH,TYPE", dev], timeout=10)
    if rc != 0:
        return []
    return [l.split()[0] for l in out.splitlines() if l.split()[-1:] == ["part"]]


def parse_mount_output(out):
    """'Mounted /dev/loop3 at /run/media/u/X' → '/run/media/u/X'"""
    m = re.search(r" at (.+?)\.?$", out.strip())
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------- Windows: Mount-DiskImage
def _win_attach(image, on_text=None):
    from .winplat import _json, psq
    original = os.path.abspath(image)
    iso = prepare(original, on_text)
    script = f"""$ErrorActionPreference='Stop'
$p = {psq(iso)}
$img = Mount-DiskImage -ImagePath $p -StorageType ISO -PassThru
$l = $null
for ($i = 0; $i -lt 20 -and -not $l; $i++) {{ $l = ($img | Get-Volume).DriveLetter; if (-not $l) {{ Start-Sleep -Milliseconds 300 }} }}
Write-Output ('DFLETTER=' + $l)
"""
    rc, out = powershell(script, timeout=90)
    m = re.search(r"DFLETTER=([A-Za-z])", out)
    if rc != 0 or not m:
        raise RuntimeError(friendly(out) if rc != 0 else tr('Obraz se připojil, ale Windows mu nepřidělil písmeno jednotky.'))
    mp_map = _load_map()
    mp_map[iso] = original
    _save_map(mp_map)
    return m.group(1).upper() + ":\\"


def _win_mounted():
    from .winplat import _json, psq
    mp_map = _load_map()
    if not mp_map:
        return []
    paths = ",".join(psq(p) for p in mp_map)
    script = f"""$out = @()
foreach ($p in @({paths})) {{
  try {{ $d = Get-DiskImage -ImagePath $p
    if ($d.Attached) {{ $v = $d | Get-Volume; $out += @{{ iso = $p; letter = [string]$v.DriveLetter }} }} }} catch {{ }}
}}
ConvertTo-Json -InputObject @($out) -Compress
"""
    rc, out = powershell(script, timeout=60)
    if rc != 0:
        return []
    res, alive = [], set()
    for o in _json(out):
        iso = o.get("iso")
        if not iso or not o.get("letter"):
            continue
        alive.add(iso)
        res.append({"dev": o["letter"] + ":", "image": mp_map.get(iso, iso), "backing": iso,
                    "mount": o["letter"] + ":\\", "sources": []})
    if any(k not in alive for k in mp_map):
        _save_map({k: v for k, v in mp_map.items() if k in alive})
    return res


def _win_detach(info):
    from .winplat import psq
    rc, out = powershell(f"$ErrorActionPreference='Stop'; Dismount-DiskImage -ImagePath {psq(info['backing'])} | Out-Null", timeout=60)
    if rc != 0:
        raise RuntimeError(friendly(out))


def attach(image, on_text=None):
    """Připojí obraz a vrátí cestu ke složce disku."""
    if plat.IS_WIN:
        return _win_attach(image, on_text)
    if not which("udisksctl"):
        raise RuntimeError(friendly("udisksctl: command not found"))
    original = os.path.abspath(image)
    iso = prepare(original, on_text)
    out = _udisks("loop-setup", "-r", "-f", iso)
    m = re.search(r"(/dev/loop\d+)", out)
    if not m:
        raise RuntimeError(tr('Nepodařilo se vytvořit virtuální zařízení.'))
    dev = m.group(1)
    last = None
    for cand in [dev] + partitions(dev):
        try:
            mp = parse_mount_output(_udisks("mount", "-b", cand))
            mp = mp or _mountpoint_of(cand)
            mp_map = _load_map()
            mp_map[dev] = original
            _save_map(mp_map)
            return mp
        except RuntimeError as e:
            am = re.search(r"already mounted at [`'\"]([^`'\"]+)['`\"]", str(e))
            if am:
                return am.group(1)
            last = e
    try:
        _udisks("loop-delete", "-b", dev)
    except RuntimeError:
        pass
    raise last or RuntimeError(tr('Připojení selhalo.'))


def _mountpoint_of(dev):
    rc, out = run(["findmnt", "-n", "-o", "TARGET", "-S", dev], timeout=5)
    return out.strip().splitlines()[0] if rc == 0 and out.strip() else ""


def mounted():
    """Seznam připojených obrazů: dicts(dev, image, backing, mount, sources)."""
    if plat.IS_WIN:
        return _win_mounted()
    rc, out = run(["losetup", "-l", "-J", "-O", "NAME,BACK-FILE"], timeout=10)
    if rc != 0:
        return []
    try:
        loops = json.loads(out).get("loopdevices", [])
    except ValueError:
        return []
    rc, out = run(["findmnt", "-J", "-l", "-o", "SOURCE,TARGET"], timeout=10)
    try:
        fs = json.loads(out).get("filesystems", []) if rc == 0 else []
    except ValueError:
        fs = []
    mp_map = _load_map()
    res = []
    alive = set()
    for d in loops:
        name = d.get("name", "")
        pat = re.compile(re.escape(name) + r"(p\d+)?$")
        hits = [(f["source"], f["target"]) for f in fs
                if pat.match(f.get("source") or "") and (f.get("target") or "").startswith(MOUNT_ROOTS)]
        if not hits:
            continue
        alive.add(name)
        back = (d.get("back-file") or "").replace(" (deleted)", "")
        res.append({"dev": name, "image": mp_map.get(name, back), "backing": back,
                    "mount": hits[0][1], "sources": [h[0] for h in hits]})
    if any(k not in alive for k in mp_map):
        _save_map({k: v for k, v in mp_map.items() if k in alive})
    return res


def detach(info):
    if plat.IS_WIN:
        return _win_detach(info)
    errors = []
    for src in info["sources"]:
        try:
            _udisks("unmount", "-b", src)
        except RuntimeError as e:
            errors.append(str(e))
    if errors and not any(("not mounted" in e.lower()) for e in errors):
        raise RuntimeError(errors[0])
    _udisks("loop-delete", "-b", info["dev"])


def detach_all():
    n = 0
    for info in mounted():
        detach(info)
        n += 1
    return n
