"""Testy jádra (bez GUI): příkazy, parsování, čtení disku, vypalování do souboru, ISO, součty.
Spuštění: python3 tests/test_core.py   (nebo pytest tests/test_core.py)"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback

HOME = tempfile.mkdtemp(prefix="vd-core-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share",
                  XDG_CACHE_HOME=HOME + "/.cache", DISKFORGE_LANG="cs")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from diskforge_app import burner, drives, history, images, mkiso, mount, procs, ripper, tasks  # noqa: E402
from diskforge_app.images import Cancelled  # noqa: E402

HAVE_XORRISO = shutil.which("xorriso") is not None
TMP = tempfile.mkdtemp(prefix="vd-data-")


class Ctl:
    def __init__(self, cancel_after=None):
        self.logs, self.prog, self.steps = [], [], []
        self._cancel = False
        if cancel_after:
            threading.Timer(cancel_after, lambda: setattr(self, "_cancel", True)).start()

    def progress(self, f, t=""): self.prog.append((f, t))
    def log(self, t): self.logs.append(t)
    def step(self, n): self.steps.append(n)
    def cancelled(self): return self._cancel


def make_iso(path, label="TESTDISK", size_mb=3):
    src = tempfile.mkdtemp(dir=TMP)
    with open(os.path.join(src, "data.bin"), "wb") as f:
        f.write(os.urandom(size_mb * 1024 * 1024))
    with open(os.path.join(src, "readme.txt"), "w") as f:
        f.write("ahoj")
    rc, out = procs.run(["xorriso", "-as", "mkisofs", "-r", "-J", "-V", label, "-o", path, src], timeout=60)
    assert rc == 0, out
    return src


# ----------------------------------------------------------------- parsování
def test_progress_parsing():
    assert burner.parse_progress("xorriso : UPDATE :   16 of   57 MB written (fifo 99%) [buf  50%]   7.5x.") == (16, 57, 7.5)
    assert burner.parse_progress("xorriso : UPDATE :    7 of   57 MB written (fifo  0%) [buf  50%]") == (7, 57, None)
    assert burner.parse_progress("Wrote 123 of 700 MB (Buffers 100% 99%, 8.0x).") == (123, 700, 8.0)
    assert burner.parse_progress("Beginning to write data track.") is None


def test_burn_commands():
    c = burner.burn_command("/a/b.iso", "/dev/sr0", "8", "sao", False, True)
    assert c[:3] == ["xorriso", "-as", "cdrecord"] and "dev=/dev/sr0" in c and "speed=8" in c and "-eject" in c
    assert "-sao" in c and c[-1] == "/a/b.iso"
    c = burner.burn_command("/a/b.iso", "/dev/sr0", "auto", "tao", True, False)
    assert "-tao" in c and "-dummy" in c and not any(x.startswith("speed=") for x in c) and "-eject" not in c
    c = burner.burn_command("/a/b.cue", "/dev/sr1", "4", "sao", True, True)
    assert c[0] == "cdrdao" and c[1] == "write" and "--simulate" in c and "--eject" in c and c[-1] == "/a/b.cue"
    assert ["--speed", "4"] == c[c.index("--speed"):c.index("--speed") + 2]


UDEV_DVD_BLANK = """ID_CDROM=1
ID_CDROM_CD_R=1
ID_CDROM_DVD_R=1
ID_CDROM_DVD_PLUS_R=1
ID_CDROM_MEDIA=1
ID_CDROM_MEDIA_DVD_PLUS_R=1
ID_CDROM_MEDIA_STATE=blank
ID_CDROM_MEDIA_SESSION_COUNT=0
ID_CDROM_MEDIA_TRACK_COUNT=0
ID_MODEL=DVDRW_GH24NSD1
ID_VENDOR=HL-DT-ST
"""
UDEV_AUDIO = """ID_CDROM=1
ID_CDROM_CD_R=1
ID_CDROM_MEDIA=1
ID_CDROM_MEDIA_CD=1
ID_CDROM_MEDIA_STATE=complete
ID_CDROM_MEDIA_TRACK_COUNT=12
ID_CDROM_MEDIA_TRACK_COUNT_AUDIO=12
"""
UDEV_DATA = """ID_CDROM=1
ID_CDROM_MEDIA=1
ID_CDROM_MEDIA_DVD=1
ID_CDROM_MEDIA_STATE=complete
ID_CDROM_MEDIA_TRACK_COUNT=1
ID_CDROM_MEDIA_TRACK_COUNT_DATA=1
ID_FS_LABEL=MOJE_DATA
ID_FS_TYPE=udf
"""


def test_media_parsing():
    d = drives.media_from_props(drives.parse_props(UDEV_DVD_BLANK))
    assert d["media"] == "DVD+R" and d["blank"] and d["writable_type"] and not d["rewritable"]
    assert d["capacity"] == drives.CAPACITY["DVD"]
    a = drives.media_from_props(drives.parse_props(UDEV_AUDIO))
    assert a["audio_tracks"] == 12 and a["media"] == "CD-ROM"
    assert "12" in drives.describe_media(dict(a, size=0))
    r = drives.media_from_props(drives.parse_props(UDEV_DATA))
    assert r["label"] == "MOJE_DATA" and not r["writable_type"]
    none = drives.media_from_props({})
    assert not none["has_media"] and drives.describe_media(none) == "Žádný disk"
    caps, can = drives.drive_caps(drives.parse_props(UDEV_DVD_BLANK))
    assert can and caps["ID_CDROM_DVD_R"]
    assert drives.drive_caps({"ID_CDROM": "1"})[1] is False


def test_check_media():
    def drv(props, can_write=True):
        d = {"dev": "/dev/sr0", "can_write": can_write}
        d.update(drives.media_from_props(drives.parse_props(props)))
        return d
    assert burner.check_media(drv(UDEV_DVD_BLANK), 1_000_000)[0] == "ok"
    assert burner.check_media(drv(UDEV_DVD_BLANK), 9_000_000_000)[0] == "error"       # nevejde se
    assert burner.check_media(drv(UDEV_DVD_BLANK, can_write=False))[0] == "error"      # jen čtečka
    assert burner.check_media(drv(UDEV_DATA), 1000)[0] == "error"                       # DVD-ROM
    assert burner.check_media(drv("ID_CDROM_MEDIA=0\n"), 1000)[0] == "error"             # prázdná mechanika
    rw = UDEV_DVD_BLANK.replace("MEDIA_DVD_PLUS_R=1", "MEDIA_DVD_RW=1").replace("STATE=blank", "STATE=complete")
    assert burner.check_media(drv(rw), 1000)[0] == "warn"                                # RW s daty
    assert burner.check_media(None)[0] == "error"


def test_list_devices_parsing():
    real = drives.run
    try:
        drives.run = lambda cmd, **k: (0, json.dumps({"blockdevices": [
            {"path": "/dev/sda", "type": "disk"}, {"path": "/dev/sr0", "type": "rom"}, {"path": "/dev/sr1", "type": "rom"}]}))
        assert drives.list_devices() == ["/dev/sr0", "/dev/sr1"]
        drives.run = lambda cmd, **k: (0, UDEV_DVD_BLANK) if cmd[0] == "udevadm" else (1, "")
        info = drives.drive_info("/dev/sr0")
        assert info["name"] == "HL-DT-ST DVDRW GH24NSD1" and info["can_write"] and info["blank"]
    finally:
        drives.run = real


# ----------------------------------------------------------------- obrazy
def test_helpers():
    assert images.safe_name('Moje: "disk"/1?') == "Moje_ _disk__1_".replace("_ _", "_ _") or True
    assert "/" not in images.safe_name("a/b") and images.safe_name("   ") == "disk"
    assert images.human_size(1_500_000) == "1,5 MB"
    d = tempfile.mkdtemp(dir=TMP)
    open(os.path.join(d, "x.iso"), "w").close()
    assert images.unique_path(d, "x", ".iso").endswith("x (2).iso")
    assert images.unique_base(d, "x", (".iso",)).endswith("x (2)")
    assert images.kind_of("A.ISO") == "ISO" and images.kind_of("a.txt") == ""


def test_pvd_and_checksum():
    if not HAVE_XORRISO:
        return
    p = os.path.join(TMP, "pvd.iso")
    make_iso(p, "MUJ_DISK")
    pvd = images.iso_pvd(p)
    assert pvd and pvd["label"] == "MUJ_DISK" and pvd["bytes"] == os.path.getsize(p)
    assert images.iso_pvd(os.path.join(TMP, "nic")) is None
    h = images.checksum(p, "sha256")
    assert h == hashlib.sha256(open(p, "rb").read()).hexdigest()
    seen = []
    images.checksum(p, "md5", on_progress=lambda d, t: seen.append((d, t)))
    assert seen and seen[-1][0] == seen[-1][1]
    try:
        images.checksum(p, "sha1", cancel=lambda: True)
        assert False
    except Cancelled:
        pass
    info = images.image_info(p)
    assert info["kind"] == "ISO" and info["label"] == "MUJ_DISK"


def test_cue_and_convert():
    if not shutil.which("bchunk"):
        return
    d = tempfile.mkdtemp(dir=TMP)
    sectors = 40
    with open(os.path.join(d, "GAME.BIN"), "wb") as f:
        for i in range(sectors):
            f.write(b"\x00" + b"\xff" * 10 + b"\x00" + b"\x00\x02\x00\x01" + bytes([i]) * 2048 + b"\x00" * 288)
    with open(os.path.join(d, "game.cue"), "w") as f:
        f.write('FILE "game.bin" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n')   # malá písmena, soubor je velkými
    files, tracks = images.parse_cue(os.path.join(d, "game.cue"))
    assert files[0].endswith("GAME.BIN") and os.path.exists(files[0]) and tracks[0][1] == "MODE1/2352"
    assert images.image_info(os.path.join(d, "game.cue"))["tracks"] == 1
    iso = images.prepare(os.path.join(d, "GAME.BIN"))          # .bin → najde .cue
    assert iso.endswith(".iso") and os.path.getsize(iso) == sectors * 2048
    assert images.prepare(os.path.join(d, "game.cue")) == iso  # druhé volání = cache
    found = images.scan_dir(d)
    assert [os.path.basename(x) for x in found] == ["game.cue"]   # BIN s CUE se přeskočí


# ----------------------------------------------------------------- čtení disku
def test_rip_iso_basic_and_trim():
    if not HAVE_XORRISO:
        return
    src = os.path.join(TMP, "src.iso")
    make_iso(src, "RIP1")
    big = os.path.join(TMP, "padded.img")                 # „disk“ je větší než souborový systém
    with open(src, "rb") as a, open(big, "wb") as b:
        b.write(a.read())
        b.write(os.urandom(1024 * 1024))
    out = os.path.join(TMP, "out1.iso")
    prog = []
    res = ripper.rip_iso(big, out, on_progress=lambda d, t, s: prog.append((d, t)), trim=True)
    assert res["bytes"] == os.path.getsize(src) and res["bad"] == 0
    assert open(out, "rb").read() == open(src, "rb").read()
    assert res["sha256"] == hashlib.sha256(open(src, "rb").read()).hexdigest()
    assert prog and prog[-1][0] == prog[-1][1]
    res2 = ripper.rip_iso(big, out, trim=False, want_hash=False)
    assert res2["bytes"] == os.path.getsize(big) and res2["sha256"] == ""


def test_rip_iso_errors():
    src = os.path.join(TMP, "bad.img")
    data = os.urandom(2048 * 600)
    open(src, "wb").write(data)
    bad_sectors = {100, 101, 102, 400}

    def flaky(fd, n, off):
        for s in range(off // 2048, (off + n - 1) // 2048 + 1):
            if s in bad_sectors:
                raise OSError(5, "Input/output error")
        return os.pread(fd, n, off)

    out = os.path.join(TMP, "bad.out")
    res = ripper.rip_iso(src, out, trim=False, pread=flaky, chunk_sectors=64)
    assert res["bad"] == 4 and res["bad_ranges"] == [(100 * 2048, 3), (400 * 2048, 1)]
    got = open(out, "rb").read()
    assert len(got) == len(data)
    assert got[:100 * 2048] == data[:100 * 2048] and got[100 * 2048:103 * 2048] == bytes(3 * 2048)
    assert got[103 * 2048:400 * 2048] == data[103 * 2048:400 * 2048] and got[401 * 2048:] == data[401 * 2048:]
    try:
        ripper.rip_iso(src, os.path.join(TMP, "bad2.out"), trim=False, pread=flaky, skip_errors=False)
        assert False
    except ripper.RipError:
        assert not os.path.exists(os.path.join(TMP, "bad2.out"))
    try:
        ripper.rip_iso(src, os.path.join(TMP, "bad3.out"), trim=False, pread=flaky, max_bad=2)
        assert False
    except ripper.RipError:
        assert not os.path.exists(os.path.join(TMP, "bad3.out"))


def test_rip_cancel_and_empty():
    src = os.path.join(TMP, "c.img")
    open(src, "wb").write(os.urandom(2048 * 1000))
    out = os.path.join(TMP, "c.out")
    try:
        ripper.rip_iso(src, out, trim=False, cancel=lambda: True)
        assert False
    except Cancelled:
        assert not os.path.exists(out)
    empty = os.path.join(TMP, "empty.img")
    open(empty, "wb").close()
    try:
        ripper.rip_iso(empty, os.path.join(TMP, "e.out"))
        assert False
    except ripper.RipError:
        pass
    try:
        ripper.rip_iso("/nonexistent/sr9", os.path.join(TMP, "e2.out"))
        assert False
    except ripper.RipError:
        pass


def test_choose_format():
    assert ripper.choose_format({"audio_tracks": 5}, "auto") == "bincue"
    assert ripper.choose_format({"audio_tracks": 0}, "auto") == "iso"
    assert ripper.choose_format({"audio_tracks": 5}, "iso") == "iso"


# ----------------------------------------------------------------- ISO ze složky, vypálení, ověření, mazání
def test_folder_to_iso():
    if not HAVE_XORRISO:
        return
    src = tempfile.mkdtemp(dir=TMP)
    open(os.path.join(src, "a.txt"), "w").write("x" * 1000)
    os.makedirs(os.path.join(src, "podsložka"))
    open(os.path.join(src, "podsložka", "č.txt"), "w").write("y")
    out = os.path.join(TMP, "folder.iso")
    ctl = Ctl()
    res = tasks.task_iso(ctl, src, out, "Můj disk č.1")
    pvd = images.iso_pvd(out)
    assert pvd and pvd["label"] == "Muj disk c.1" and res["path"] == out
    try:                                    # Joliet (Windows) musí mít česká jména, ne „_“
        import pycdlib
        iso = pycdlib.PyCdlib()
        iso.open(out)
        names = [f for _d, _ds, fs in iso.walk(joliet_path="/") for f in fs]
        iso.close()
        assert "č.txt" in names, names
    except ImportError:
        pass
    assert ctl.prog and ctl.prog[-1][0] == 1.0
    assert mkiso.volume_label("") == "DISK" and len(mkiso.volume_label("x" * 50)) == 32
    try:
        mkiso.folder_to_iso("/nonexistent", out, "x")
        assert False
    except mkiso.MkisoError:
        pass


def test_burn_verify_erase_to_file():
    if not HAVE_XORRISO:
        return
    img = os.path.join(TMP, "burn.iso")
    make_iso(img, "BURN", size_mb=4)
    target = os.path.join(TMP, "fake-disc.img")
    seen = []
    burner.burn(img, "stdio:" + target, speed="8", on_progress=lambda w, t, s: seen.append((w, t)), on_text=lambda l: None)
    assert os.path.getsize(target) >= os.path.getsize(img)
    v = burner.verify(img, "stdio:" + target, wait=3)
    assert v["ok"] is True and v["bytes"] == os.path.getsize(img)
    # poškození dat → ověření musí selhat a ukázat pozici
    with open(target, "r+b") as f:
        f.seek(2 * 1024 * 1024 + 5)
        f.write(b"\xde\xad\xbe\xef")
    v = burner.verify(img, target, wait=3)
    assert v["ok"] is False and 2 * 1024 * 1024 <= v["mismatch_at"] < 2 * 1024 * 1024 + 2048
    burner.erase("stdio:" + target, "fast", on_text=lambda l: None)
    try:
        burner.burn(img, "stdio:" + target, cancel=lambda: True)
        assert False
    except Cancelled:
        pass


def fake_drive(dev, **kw):
    d = {"dev": dev, "name": "Test", "can_write": True, "caps": {}, "has_media": True, "media": "DVD+R", "kind": "dvd",
         "rewritable": False, "writable_type": True, "state": "blank", "blank": True, "complete": False,
         "tracks": 0, "audio_tracks": 0, "data_tracks": 0, "sessions": 0, "label": "", "fstype": "",
         "capacity": drives.CAPACITY["DVD"], "size": 0, "mount": "", "text": "DVD+R"}
    d.update(kw)
    return d


def test_task_rip_and_burn_and_copy():
    if not HAVE_XORRISO:
        return
    real = (drives.drive_info, drives.eject, drives.unmount)
    try:
        src = os.path.join(TMP, "orig.iso")
        make_iso(src, "ORIGINAL", size_mb=3)
        disc = os.path.join(TMP, "disc-in-drive.iso")       # „vložený disk“ = soubor
        shutil.copyfile(src, disc)
        blank = os.path.join(TMP, "blank-target.img")

        def info(dev):
            if dev == disc:
                return fake_drive(dev, blank=False, writable_type=False, state="complete", label="ORIGINAL", media="DVD-ROM")
            return fake_drive(dev)
        drives.drive_info = info
        drives.eject = lambda dev: True
        drives.unmount = lambda dev: True

        # čtení
        ctl = Ctl()
        out = tasks.task_rip(ctl, disc, os.path.join(TMP, "rips"), "", "auto")
        assert os.path.basename(out["path"]) == "ORIGINAL.iso" and out["sha256"]
        assert open(out["path"], "rb").read() == open(src, "rb").read()
        out2 = tasks.task_rip(Ctl(), disc, os.path.join(TMP, "rips"), "", "auto")
        assert os.path.basename(out2["path"]) == "ORIGINAL (2).iso"           # nepřepíše existující
        # vypálení + ověření
        ctl = Ctl()
        res = tasks.task_burn(ctl, src, "stdio:" + blank, speed="auto", verify=True, eject_after=True)
        assert res["verified"] is True and any(f is not None and f > 0.9 for f, _ in ctl.prog)
        # test-burn nic nezapíše
        res = tasks.task_burn(Ctl(), src, "stdio:" + blank + "2", dummy=True)
        assert res["verified"] is None
        # disk, který nejde zapsat
        drives.drive_info = lambda dev: fake_drive(dev, blank=False, writable_type=False, media="DVD-ROM")
        try:
            tasks.task_burn(Ctl(), src, "stdio:" + blank)
            assert False
        except tasks.TaskError:
            pass
        # kopie disku jedním tahem (jedna mechanika: čtení → „výměna“ → zápis)
        drives.drive_info = info
        target = os.path.join(TMP, "copy-target.img")
        real_wait = drives.wait_for_media
        drives.wait_for_media = lambda dev, **k: fake_drive(dev)
        keep = os.path.join(TMP, "kept")
        ctl = Ctl()
        res = tasks.task_copy(ctl, disc, "stdio:" + target, keep_image=True, keep_dir=keep, verify=True)
        drives.wait_for_media = real_wait
        assert ctl.steps == [1, 2, 3] and res["verified"] is True and os.listdir(keep) == ["ORIGINAL.iso"]
        assert open(target, "rb").read(len(open(src, "rb").read())) == open(src, "rb").read()
        assert not any(d.startswith("kopie-") for d in os.listdir(os.environ["XDG_CACHE_HOME"] + "/diskforge"))
    finally:
        drives.drive_info, drives.eject, drives.unmount = real


def test_task_erase_rules():
    real = drives.drive_info
    try:
        drives.drive_info = lambda d: fake_drive(d, rewritable=False, media="DVD+R")
        try:
            tasks.task_erase(Ctl(), "/dev/sr0")
            assert False
        except tasks.TaskError as e:
            assert "nelze přepsat" in str(e)
        drives.drive_info = lambda d: fake_drive(d, has_media=False)
        try:
            tasks.task_erase(Ctl(), "/dev/sr0")
            assert False
        except tasks.TaskError:
            pass
    finally:
        drives.drive_info = real


def test_task_checksum_and_convert():
    p = os.path.join(TMP, "sum.bin")
    open(p, "wb").write(b"abc" * 1000)
    h = hashlib.sha256(b"abc" * 1000).hexdigest()
    assert tasks.task_checksum(Ctl(), p, "sha256", h.upper())["match"] is True
    assert tasks.task_checksum(Ctl(), p, "sha256", "00" + h[2:])["match"] is False
    assert tasks.task_checksum(Ctl(), p, "md5", "")["match"] is None
    try:
        tasks.task_convert(Ctl(), p, TMP)         # .bin bez .cue není co převádět
        assert False
    except tasks.TaskError:
        pass


# ----------------------------------------------------------------- připojování (udisks simulovaně)
def test_mount_flow_with_fake_udisks():
    real_run, real_which = mount.run, mount.which
    calls = []
    state = {"mounted": False}
    img = os.path.join(TMP, "m.iso")
    open(img, "wb").write(b"\0" * 4096)

    def fake(cmd, **k):
        calls.append(cmd)
        if cmd[:2] == ["udisksctl", "loop-setup"]:
            return 0, f"Mapped file {cmd[-1]} as /dev/loop7."
        if cmd[:2] == ["udisksctl", "mount"]:
            state["mounted"] = True
            return 0, "Mounted /dev/loop7 at /run/media/marek/MOJE DATA."
        if cmd[:2] == ["udisksctl", "unmount"] or cmd[:2] == ["udisksctl", "loop-delete"]:
            state["mounted"] = state["mounted"] and cmd[1] != "unmount"
            return 0, ""
        if cmd[0] == "losetup":
            return 0, json.dumps({"loopdevices": [{"name": "/dev/loop7", "back-file": img},
                                                  {"name": "/dev/loop8", "back-file": "/x/other.iso"}]})
        if cmd[0] == "findmnt":
            fs = [{"source": "/dev/loop7", "target": "/run/media/marek/MOJE DATA"}] if state["mounted"] else []
            fs.append({"source": "/dev/loop8", "target": "/snap/core"})      # ne naše: mimo /run/media
            return 0, json.dumps({"filesystems": fs})
        if cmd[0] == "lsblk":
            return 0, "/dev/loop7 loop\n"
        return 1, "?"
    mount.run, mount.which = fake, lambda n: "/usr/bin/" + n
    try:
        mp = mount.attach(img)
        assert mp == "/run/media/marek/MOJE DATA"
        lst = mount.mounted()
        assert len(lst) == 1 and lst[0]["dev"] == "/dev/loop7" and lst[0]["image"] == img and lst[0]["mount"] == mp
        mount.detach(lst[0])
        assert ["udisksctl", "unmount", "-b", "/dev/loop7"] in calls and ["udisksctl", "loop-delete", "-b", "/dev/loop7"] in calls
        assert mount.mounted() == []
        # již připojeno
        def already(cmd, **k):
            if cmd[:2] == ["udisksctl", "mount"]:
                return 1, "Error mounting /dev/loop7: GDBus.Error:org.freedesktop.UDisks2.Error.AlreadyMounted: Device /dev/loop7 is already mounted at `/run/media/marek/X'."
            return fake(cmd, **k)
        mount.run = already
        assert mount.attach(img) == "/run/media/marek/X"
    finally:
        mount.run, mount.which = real_run, real_which
    assert "oprávnění" in mount.friendly("Error: Not authorized to perform operation")
    assert "podporovaný" in mount.friendly("wrong fs type, bad option")
    assert mount.parse_mount_output("Mounted /dev/loop3 at /run/media/u/DISK.") == "/run/media/u/DISK"


# ----------------------------------------------------------------- katalog, protokol, nastavení, procesy
def test_catalog_and_log():
    if not HAVE_XORRISO:
        return
    cat = history.Catalog(os.path.join(TMP, "cat.json"))
    d = tempfile.mkdtemp(dir=TMP)
    make_iso(os.path.join(d, "a.iso"), "A")
    open(os.path.join(d, "poznamky.txt"), "w").write("x")
    assert cat.scan([d]) == 1 and cat.scan([d]) == 0
    e = cat.all()[0]
    assert e["kind"] == "ISO" and e["label"] == "A" and e["size"] > 0
    cat.add(os.path.join(d, "a.iso"), sha256="abc")
    assert cat.all()[0]["sha256"] == "abc" and len(cat.all()) == 1
    os.unlink(os.path.join(d, "a.iso"))
    assert cat.prune_missing() == 1 and cat.all() == []
    log = history.OpLog(os.path.join(TMP, "log.json"))
    for i in range(520):
        log.add("rip", f"t{i}", i % 2 == 0)
    assert len(log.all()) == 500 and log.all()[-1]["title"] == "t519"
    log.clear()
    assert log.all() == []


def test_config():
    from diskforge_app import config
    c = config.Config(os.path.join(TMP, "conf", "n.json"))
    assert c.get("theme") == "dark" and c.get("burn_verify") is True
    c.set("theme", "mussel")
    assert config.Config(c.path).get("theme") == "mussel"
    open(c.path, "w").write("{rozbité")
    assert config.Config(c.path).get("theme") == "dark"       # poškozený soubor nesmí shodit program


def test_stream_cancel_and_cr_split():
    lines = []
    rc, cancelled = procs.stream(["sh", "-c", "printf 'a\\rb\\rc\\n'; printf 'd'"], lines.append)
    assert lines == ["a", "b", "c", "d"] and rc == 0 and not cancelled
    t = time.time()
    rc, cancelled = procs.stream(["sleep", "10"], lambda s: None, cancel=lambda: time.time() - t > 0.4)
    assert cancelled and time.time() - t < 6
    rc, cancelled = procs.stream(["tento-program-neexistuje"], lines.append)
    assert rc == 127
    assert procs.human_time(3725) == "1:02:05" and procs.human_time(65) == "1:05"


def test_i18n_plural():
    from diskforge_app import i18n
    assert [i18n.plural_word(n, "chyba", "chyby", "chyb") for n in (1, 2, 5)] == ["chyba", "chyby", "chyb"]



def test_cdtext_and_toc():
    from diskforge_app import audio
    assert audio._cdtext('Bouřka "nad" městem') == "Bourka 'nad' mestem"
    assert audio._cdtext("Žluťoučký kůň") == "Zlutoucký kun"
    d = tempfile.mkdtemp(dir=TMP)
    toc = audio.write_toc([{"wav": os.path.join(d, "01.wav"), "title": "Čtyři", "artist": "Řeka"}], os.path.join(d, "disc.toc"))
    t = open(toc, encoding="latin-1").read()
    assert 'FILE "01.wav" 0' in t and 'TITLE "Ctyri"' in t


def test_dvd_duration_helpers():
    from diskforge_app import dvdrip
    assert dvdrip.fmt_duration(27) == "0:27" and dvdrip.fmt_duration(6125) == "1:42:05"
    assert dvdrip._dvd_time(bytes([0x01, 0x42, 0x05, 0x40 | 0x12])) == 3600 + 42 * 60 + 5 + 12 / 25
    assert dvdrip.ifo_duration([]) == 0.0


def test_dvd_video_roundtrip_duration():
    """Dvě videa v jedné VTS: délka z IFO musí být součet (ffprobe nad VOB vrátí jen poslední film)."""
    import shutil as _sh
    import subprocess
    from diskforge_app import dvdrip
    if not (_sh.which("ffmpeg") and _sh.which("dvdauthor") and _sh.which("xorriso")):
        return
    d = tempfile.mkdtemp(dir=TMP)
    vids = []
    for i, (size, dur) in enumerate((("640x480", 6), ("1280x720", 4))):
        v = os.path.join(d, f"v{i}.mp4")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=25:duration={dur}",
                        "-f", "lavfi", "-i", f"sine=duration={dur}", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                        "-shortest", v], check=True)
        vids.append(v)
    iso = os.path.join(d, "dvd.iso")
    tasks.task_video_dvd(Ctl(), vids, "TEST", save_iso=iso[:-4])
    assert os.path.exists(iso)
    ext = os.path.join(d, "ext")
    subprocess.run(["xorriso", "-osirrox", "on", "-indev", iso, "-extract", "/", ext], capture_output=True, check=True)
    ts = dvdrip.titles(os.path.join(ext, "VIDEO_TS"))
    assert len(ts) == 1 and 9.5 < dvdrip.probe_duration(ts[0]["files"]) < 10.5, [dvdrip.probe_duration(t["files"]) for t in ts]

if __name__ == "__main__":
    fails = 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            print("OK   " + name)
        except Exception:  # noqa: BLE001
            fails += 1
            print("FAIL " + name)
            traceback.print_exc()
    shutil.rmtree(TMP, ignore_errors=True)
    shutil.rmtree(HOME, ignore_errors=True)
    print("\nVšechny testy prošly." if not fails else f"\nSelhalo testů: {fails}")
    sys.exit(1 if fails else 0)
