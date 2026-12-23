"""Testy logiky pro Windows (bez Windows): parsování TOC, popis mechaniky, skripty IMAPI2, BIN/CUE → ISO,
ISO bez xorrisa přes pycdlib. Skutečné Windows, IMAPI2 a hardware tyto testy NEOVĚŘUJÍ."""
import os
import struct
import sys
import tempfile
import traceback

HOME = tempfile.mkdtemp(prefix="vd-win-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share",
                  XDG_CACHE_HOME=HOME + "/.cache", DISKFORGE_LANG="cs")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from diskforge_app import images, mkiso, winplat  # noqa: E402

T = tempfile.mkdtemp(prefix="vd-win-d-")
FAILS = []


def case(f):
    try:
        f()
        print("OK  ", f.__name__)
    except Exception:
        FAILS.append(f.__name__)
        print("FAIL", f.__name__)
        traceback.print_exc()
    return f


def toc_raw(tracks, lead):
    """tracks: [(číslo, control, lba)] → surová odpověď IOCTL_CDROM_READ_TOC."""
    def ent(n, c, lba):
        f = lba + 150
        return bytes([0, (1 << 4) | c, n, 0, 0, f // 4500, (f // 75) % 60, f % 75])
    body = b"".join(ent(n, c, l) for n, c, l in tracks) + ent(0xAA, 0, lead)
    return struct.pack(">H", len(body) + 2) + bytes([tracks[0][0], tracks[-1][0]]) + body


@case
def test_psq_and_letter():
    assert winplat.psq("a'b") == "'a''b'"
    assert winplat.letter_of("\\\\.\\d:") == "D:" and winplat.letter_of("E:\\") == "E:" and winplat.letter_of("") == ""


@case
def test_parse_toc_audio_and_data():
    t = winplat.parse_toc(toc_raw([(1, 0, 0), (2, 0, 15000), (3, 4, 30000)], 40000))
    assert t["leadout"] == 40000
    assert t["tracks"] == [(1, 15000, 0), (2, 15000, 15000), (3, 10000, 30000)]
    assert t["data"] == [False, False, True]
    assert winplat.parse_toc(b"") is None


@case
def test_build_drive_blank_and_audio():
    blank = winplat.build_drive("E:", True, "", "", None, {"vendor": "ASUS", "product": "BW-16D1HT", "write": True,
                                                         "blank": True, "free": 2295104, "total": 2295104})
    assert blank["can_write"] and blank["blank"] and blank["has_media"] and blank["state"] == "blank"
    assert blank["capacity"] == 2295104 * 2048
    empty = winplat.build_drive("E:", False, "", "", None, {})
    assert not empty["has_media"] and empty["text"]
    toc = winplat.parse_toc(toc_raw([(1, 0, 0), (2, 0, 15000)], 30000))
    aud = winplat.build_drive("D:", True, "", "", toc, {})
    assert aud["audio_tracks"] == 2 and aud["data_tracks"] == 0 and not aud["blank"]


@case
def test_scripts_generate_and_escape():
    s = winplat.burn_iso_script("E:", "C:\\img\\o'brien.iso", True)
    assert "o''brien.iso" in s and "IMAPI2" in s.upper() or "Imapi2" in s
    assert "E:" in s
    a = winplat.audio_burn_script("E:", ["C:\\t\\1.pcm", "C:\\t\\2.pcm"], False)
    assert "1.pcm" in a and "2.pcm" in a
    assert "Erase" in winplat.erase_script("E:", True)


def _sector(mode_data, n):
    return (b"\0" + b"\xff" * 10 + b"\0" + b"\0\0\0\1" + mode_data.ljust(2048, b"\0") + b"\0" * 288)[:2352]


@case
def test_cue_to_iso_mode1_2352():
    bin_p, cue_p, out = (os.path.join(T, x) for x in ("a.bin", "a.cue", "a.iso"))
    secs = [bytes([65 + i]) * 100 for i in range(3)]
    open(bin_p, "wb").write(b"".join(_sector(s, i) for i, s in enumerate(secs)))
    open(cue_p, "w").write('FILE "a.bin" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n')
    n = images.cue_to_iso(cue_p, out)
    data = open(out, "rb").read()
    assert n == 3 and len(data) == 3 * 2048
    assert data[:100] == b"A" * 100 and data[2048:2048 + 100] == b"B" * 100


@case
def test_pycdlib_iso_roundtrip():
    try:
        import pycdlib  # noqa: F401
    except ImportError:
        print("     (pycdlib není nainstalován – přeskočeno)")
        return
    src = os.path.join(T, "src")
    os.makedirs(os.path.join(src, "Dlouhý název složky", "prázdná"))
    open(os.path.join(src, "Dlouhý název složky", "Soubor číslo 1.txt"), "w").write("ahoj")
    open(os.path.join(src, "a.txt"), "w").write("1")
    open(os.path.join(src, "A.TXT"), "w").write("2")
    ents = []
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        if not dirs and not files:
            ents.append((None, rel))
        for f in files:
            ents.append((os.path.join(root, f), os.path.normpath(os.path.join(rel, f)).replace(os.sep, "/").lstrip("./")))
    out = os.path.join(T, "o.iso")
    mkiso.pycdlib_iso(ents, out, "TESTLABEL")
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.open(out)
    names = [c.file_identifier().decode("utf-16-be") for c in iso.list_children(joliet_path="/Dlouhý název složky")
             if c.file_identifier() not in (b".", b"..", b"\x00", b"\x01")]
    iso.close()
    assert "Soubor číslo 1.txt" in names, names


@case
def test_gpu_command_windows():
    from diskforge_app import plat, transcode
    old = plat.IS_WIN
    plat.IS_WIN = True
    try:
        st = {"codec": "h264", "container": "mp4", "crf": 22, "preset": "medium", "resolution": "", "deinterlace": False,
              "audio": "aac", "subs": False, "bitrate": 0}
        amd = " ".join(transcode.build_command(["C:\\a.vob"], "C:\\o.mp4", st, "amd"))
        assert "h264_amf" in amd and "vaapi" not in amd and "nv12" in amd, amd
        assert "h264_qsv" in " ".join(transcode.build_command(["C:\\a.vob"], "C:\\o.mp4", st, "intel"))
        assert "h264_nvenc" in " ".join(transcode.build_command(["C:\\a.vob"], "C:\\o.mp4", st, "nvidia"))
    finally:
        plat.IS_WIN = old


if FAILS:
    print("\nSELHALO:", ", ".join(FAILS))
    sys.exit(1)
print("\nVšechny testy prošly.")
