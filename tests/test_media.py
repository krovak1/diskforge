#!/usr/bin/env python3
"""Testy audio CD, datových disků, DVD-Video a převodu DVD → H.265 (s opravdovým ffmpeg/dvdauthor/xorriso,
cdrdao a cdparanoia jsou nahrazeny atrapami, protože v testu není optická mechanika)."""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import traceback

HOME = tempfile.mkdtemp(prefix="vd-media-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share",
                  XDG_CACHE_HOME=HOME + "/.cache", DISKFORGE_LANG="cs")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from diskforge_app import audio, cddb, dvdrip, dvdvideo, drives, mkiso, procs, tasks, transcode  # noqa: E402
from diskforge_app.images import Cancelled  # noqa: E402

TMP = tempfile.mkdtemp(prefix="vd-mdata-")
FF = shutil.which("ffmpeg")
BIN = os.path.join(TMP, "bin")
os.makedirs(BIN)


class Ctl:
    def __init__(self, cancel_after=None):
        self.logs, self.prog = [], []
        self._cancel = False

    def progress(self, f, t=""): self.prog.append((f, t))
    def log(self, t): self.logs.append(t)
    def step(self, n): pass
    def cancelled(self): return self._cancel


def sh(name, body):
    p = os.path.join(BIN, name)
    open(p, "w").write("#!/bin/bash\n" + body)
    os.chmod(p, 0o755)


def tone(path, secs=3, freq=440):
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={secs}",
                    "-metadata", f"title=Pisnicka {freq}", "-metadata", "artist=Tester", path], check=True)


def video(path, secs=4):
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=25:duration={secs}",
                    "-f", "lavfi", "-i", f"sine=frequency=330:duration={secs}", "-c:v", "libx264", "-c:a", "aac", "-shortest", path],
                   check=True)


def test_cddb_ids_and_parsing():
    toc = {"tracks": [(1, 7500, 0), (2, 7500, 7500)], "leadout": 15000}
    assert cddb.cddb_id(toc) == "0500c802"
    assert len(cddb.musicbrainz_id(toc)) == 28
    text = ("Track  length             begin          copy pre ch\n"
            "  1.     7500 [01:40.00]        0 [00:00.00]    no   no  2\n"
            "  2.     7500 [01:40.00]     7500 [01:40.00]    no   no  2\n"
            "TOTAL    15000 [03:20.00]    (audio only)\n")
    assert cddb.parse_toc(text) == toc

    def get(url):
        if "musicbrainz" in url:
            import urllib.error
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        if "cddb+query" in url or "cddb%20query" in url or "cddb+query" in url.replace("%20", "+"):
            return "200 rock 0500c802 Skupina / Album\r\n"
        return ("210 OK\r\nDTITLE=Skupina / Album\r\nDYEAR=1999\r\nDGENRE=Rock\r\nTTITLE0=Prvni\r\nTTITLE1=Druha\r\n.\r\n")
    r = cddb.lookup(toc, get)
    assert r and r[0]["artist"] == "Skupina" and r[0]["titles"] == ["Prvni", "Druha"] and r[0]["year"] == "1999", r
    mb = {"releases": [{"title": "Album MB", "date": "2001-05-01", "artist-credit": [{"name": "Kapela", "joinphrase": ""}],
                        "media": [{"discs": [{"id": cddb.musicbrainz_id(toc)}],
                                   "tracks": [{"title": "A", "artist-credit": [{"name": "Kapela"}]},
                                              {"title": "B", "artist-credit": [{"name": "Host"}]}]}]}]}
    import json
    r = cddb.lookup_musicbrainz(toc, lambda u: json.dumps(mb))
    assert r[0]["titles"] == ["A", "B"] and r[0]["artists"] == ["Kapela", "Host"] and r[0]["year"] == "2001"


def test_audio_toc_and_burn_with_fake_cdrdao():
    files = []
    for i, f in enumerate((440, 550, 660)):
        p = os.path.join(TMP, f"s{i}.mp3")
        tone(p, 3, f)
        files.append(p)
    info = audio.probe(files[0])
    assert 2.5 < info["duration"] < 3.6 and info["title"] == "Pisnicka 440" and info["artist"] == "Tester", info
    wav = os.path.join(TMP, "a.wav")
    audio.to_wav(files[0], wav, info["duration"])
    assert os.path.getsize(wav) > 400000                       # ~3 s PCM 44,1 kHz stereo
    toc = audio.write_toc([{"wav": wav, "title": "Čau \"x\"", "artist": "A"}, {"wav": wav, "title": "Dva", "artist": ""}],
                          os.path.join(TMP, "x.toc"), "Album", "Interpret", 2)
    txt = open(toc, encoding="latin-1").read()
    assert txt.startswith("CD_DA") and txt.count("TRACK AUDIO") == 2 and "PREGAP 0:02:00" in txt and 'TITLE "Dva"' in txt
    assert '"x"' not in txt                                    # uvozovky v názvu nesmí rozbít TOC
    # atrapa mechaniky a cdrdao
    sh("cdrdao", f'echo "$@" > {TMP}/cdrdao.args\ncp "${{@: -1}}" {TMP}/cdrdao.toc\n'
                 'for i in 10 20 30; do echo "Wrote $i of 30 MB (Buffers 100% 99%, 8.0x)."; done\nexit 0\n')
    real_info = drives.drive_info
    drives.drive_info = lambda dev, props=None: {"dev": dev, "name": "Fake", "can_write": True, "has_media": True,
                                                  "writable_type": True, "blank": True, "rewritable": False, "kind": "cd",
                                                  "capacity": 700_000_000, "media": "CD-R", "text": "CD-R", "caps": {}}
    old = os.environ["PATH"]
    os.environ["PATH"] = BIN + ":" + old
    procs.ENV["PATH"] = os.environ["PATH"]
    try:
        c = Ctl()
        res = tasks.task_audio_burn(c, files, "/dev/sr9", "8", 2.0, "Můj disk", "Já", False, False)
        args = open(f"{TMP}/cdrdao.args").read()
        assert "write" in args and "--device /dev/sr9" in args and "--speed 8" in args, args
        toc_txt = open(f"{TMP}/cdrdao.toc", encoding="latin-1").read()
        assert toc_txt.count("TRACK AUDIO") == 3 and 'TITLE "Pisnicka 550"' in toc_txt
        assert any(p[0] and p[0] > 0.9 for p in c.prog) and "3 skladeb" in res["message"]
        # příliš dlouhé → odmítnout (simulace: 100 minut)
        long_wav = [os.path.join(TMP, "l.mp3")]
        subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", "6000",
                        "-c:a", "libmp3lame", "-b:a", "8k", long_wav[0]], check=True)
        try:
            tasks.task_audio_burn(Ctl(), long_wav, "/dev/sr9")
            raise AssertionError("mělo selhat")
        except tasks.TaskError as e:
            assert "80" in str(e) or "vejde" in str(e), e
    finally:
        os.environ["PATH"] = old
        procs.ENV["PATH"] = old
        drives.drive_info = real_info


def test_audio_rip_with_fake_cdparanoia():
    sh("cdparanoia", '''
if [ "$3" = "-Q" ] || [ "$*" = "-d /dev/sr9 -Q" ]; then
cat <<EOT
cdparanoia III release 10.2 (September 11, 2008)
Table of contents (audio tracks only):
track        length               begin        copy pre ch
===========================================================
  1.     3000 [00:40.00]        0 [00:00.00]    no   no  2
  2.     3000 [00:40.00]     3000 [00:40.00]    no   no  2
TOTAL     6000 [01:20.00]    (audio only)
EOT
exit 0; fi
out="${@: -1}"
ffmpeg -loglevel error -y -f lavfi -i "sine=frequency=500:duration=2" -ar 44100 -ac 2 "$out"
''')
    old = os.environ["PATH"]
    os.environ["PATH"] = BIN + ":" + old
    procs.ENV["PATH"] = os.environ["PATH"]
    real_info = drives.drive_info
    drives.drive_info = lambda dev, props=None: {"has_media": True, "audio_tracks": 2}
    try:
        out = os.path.join(TMP, "rip")
        res = tasks.task_audio_rip(Ctl(), "/dev/sr9", out, "mp3", "V0", "Album", "Kapela",
                                   ["Prvni", "Druha / zvlastni"], ["Kapela", "Host"], "2001", "Rock")
        assert len(res["files"]) == 2, res
        names = sorted(os.path.basename(f) for f in res["files"])
        assert names[0].startswith("01 - Prvni") and names[1].startswith("02 - Druha"), names
        info = audio.probe(res["files"][1])
        assert info["title"] == "Druha / zvlastni" and info["artist"] == "Host", info
        for fmt in ("flac", "ogg", "wav"):
            r = tasks.task_audio_rip(Ctl(), "/dev/sr9", out, fmt, "", "A2")
            assert all(os.path.exists(f) and os.path.getsize(f) > 1000 for f in r["files"]), fmt
    finally:
        os.environ["PATH"] = old
        procs.ENV["PATH"] = old
        drives.drive_info = real_info


def test_data_disc_to_iso():
    a = os.path.join(TMP, "dir1")
    os.makedirs(a)
    open(os.path.join(a, "x.txt"), "w").write("x")
    open(os.path.join(TMP, "f1.txt"), "w").write("f1")
    d2 = os.path.join(TMP, "other", "dir1")
    os.makedirs(d2)
    open(os.path.join(d2, "y.txt"), "w").write("y")
    save = os.path.join(TMP, "data.iso")
    res = tasks.task_data(Ctl(), [a, os.path.join(TMP, "f1.txt"), d2], "MOJE DATA", save_iso=save)
    assert os.path.getsize(save) > 20000
    rc, out = procs.run(["xorriso", "-indev", save, "-find", "/", "-type", "f"], timeout=30)
    assert "/dir1/x.txt" in out and "/f1.txt" in out and "/dir1 (2)/y.txt" in out, out   # shodné názvy přečíslovány


def test_dvd_video_author_and_iso():
    v1, v2 = os.path.join(TMP, "v1.mp4"), os.path.join(TMP, "v2.avi")
    video(v1, 4)
    video(v2, 3)
    assert dvdvideo.video_kbps(2 * 3600) < dvdvideo.video_kbps(3600) <= dvdvideo.MAX_KBPS
    assert dvdvideo.video_kbps(30 * 3600) == 0
    xml = dvdvideo.dvdauthor_xml([("/a.mpg", 700), ("/b.mpg", 30)], "/d", "pal")
    assert "jump title 2" in xml and 'chapters="0,5:00,10:00"' in xml
    save = os.path.join(TMP, "dvd.iso")
    res = tasks.task_video_dvd(Ctl(), [v1, v2], "TESTDVD", save_iso=save, standard="pal")
    assert os.path.getsize(save) > 100000
    rc, out = procs.run(["xorriso", "-indev", save, "-find", "/", "-type", "f"], timeout=30)
    assert "/VIDEO_TS/VIDEO_TS.IFO" in out and "VTS_01_1.VOB" in out and "VTS_02" not in out, out
    # NTSC varianta
    save2 = os.path.join(TMP, "dvd2.iso")
    tasks.task_video_dvd(Ctl(), [v1], "NTSC", save_iso=save2, standard="ntsc")
    assert os.path.getsize(save2) > 100000
    return save


def test_dvd_to_h265(dvd_iso):
    """Skutečný ISO z předchozího testu → připojení nejde (bez udisks), proto čteme z rozbalené složky."""
    work = os.path.join(TMP, "dvdsrc")
    os.makedirs(work, exist_ok=True)
    rc, out = procs.run(["xorriso", "-osirrox", "on", "-indev", dvd_iso, "-extract", "/VIDEO_TS", work + "/VIDEO_TS"], timeout=60)
    assert rc == 0, out
    ts = dvdrip.scan(work)
    assert ts and ts[0]["duration"] > 3, ts
    assert not ts[0]["encrypted"]
    assert dvdrip.find_video_ts(work).endswith("VIDEO_TS")
    s = dict(transcode.PROFILES["balanced"], container="mp4", crf=28, audio="aac", deinterlace="auto", resolution="480p")
    cmd = transcode.build_command(["/a.vob"], "/o.mp4", s, "amd")
    j = " ".join(cmd)
    assert "hevc_vaapi" in j and "-rc_mode CQP" in j and "-qp 28" in j and "bwdif=" in j and "-hwaccel none" in j and "format=nv12,hwupload" in j and "-crf" not in j and "hvc1" in j, j
    cmd = " ".join(transcode.build_command(["/a.vob"], "/o.mkv", dict(s, container="mkv", codec="h264"), "nvidia"))
    assert "h264_nvenc" in cmd and "-cq 28" in cmd and "hvc1" not in cmd, cmd
    cmd = " ".join(transcode.build_command(["/a.vob", "/b.vob"], "/o.mp4", s, "cpu"))
    assert "concat:/a.vob|/b.vob" in cmd and "libx265" in cmd and "-crf 28" in cmd, cmd
    out_dir = os.path.join(TMP, "out")
    c = Ctl()
    res = tasks.task_dvd_to_video(c, work, out_dir, [ts[0]["vts"]], s, "cpu", "Film")
    f = res["files"][0]
    assert f.endswith("Film.mp4") and os.path.getsize(f) > 5000, res
    rc, o = procs.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", f], timeout=30)
    assert "hevc" in o and "aac" in o, o
    # nefunkční GPU → automatický návrat na CPU
    c2 = Ctl()
    # GPU selhání se simuluje (na stroji s fungujícím GPU by se jinak záloha na CPU nespustila)
    _orig_run = transcode.ffmpeg_run

    def _gpu_fails(cmd, *a, **k):
        if any(x in " ".join(cmd) for x in ("vaapi", "nvenc", "_amf", "_qsv")):
            raise transcode.AudioError("simulované selhání GPU")
        return _orig_run(cmd, *a, **k)
    transcode.ffmpeg_run = _gpu_fails
    try:
        res2 = tasks.task_dvd_to_video(c2, work, out_dir, [ts[0]["vts"]], dict(s, container="mkv"), "amd", "Film2")
    finally:
        transcode.ffmpeg_run = _orig_run
    assert os.path.getsize(res2["files"][0]) > 5000
    assert any("CPU" in l or "procesor" in l for l in c2.logs), c2.logs
    # zrušení smaže rozpracovaný soubor
    c3 = Ctl()
    c3._cancel = True
    try:
        tasks.task_dvd_to_video(c3, work, out_dir, [ts[0]["vts"]], s, "cpu", "Zruseno")
        raise AssertionError("mělo skončit zrušením")
    except Cancelled:
        pass
    assert not os.path.exists(os.path.join(out_dir, "Zruseno.mp4"))


def test_encrypted_detection():
    p = os.path.join(TMP, "enc.vob")
    sector = bytearray(2048)
    sector[0:4] = b"\x00\x00\x01\xba"
    sector[100:104] = b"\x00\x00\x01\xe0"
    sector[104:106] = b"\x07\xf0"
    sector[106] = 0x80 | 0x10            # scrambling = 01
    open(p, "wb").write(bytes(sector) * 4)
    assert dvdrip.looks_encrypted([p])
    sector[106] = 0x80
    open(p, "wb").write(bytes(sector) * 4)
    assert not dvdrip.looks_encrypted([p])
    try:
        tasks.task_dvd_to_video(Ctl(), TMP, TMP + "/o2", ["01"], {"container": "mp4"})
    except Exception as e:  # složka bez VIDEO_TS
        assert "VIDEO_TS" in str(e), e


def test_gpu_detection_is_safe():
    g = transcode.detect_gpus(probe=True, force=True)
    assert g[-1] == "cpu" and set(g) <= {"nvidia", "amd", "intel", "cpu"}
    print("   detekováno:", g)


def test_amd_hevc_failed_probe_still_tries_dvd():
    from unittest.mock import patch
    with patch.object(transcode.plat, "IS_WIN", False), patch.object(transcode, "gpu_works", return_value=False):
        assert transcode._amd_hevc_candidate("amd", "h265", None, {})
        assert not transcode._amd_hevc_candidate("amd", "h264", None, {})
        assert not transcode._amd_hevc_candidate("intel", "h265", None, {})
    modes = []
    def fail(cmd, **kwargs):
        modes.append("direct")
        return 1, "simulated"
    def nv12(*args, **kwargs):
        modes.append("nv12")
        raise transcode.AudioError("simulated")
    with patch.object(transcode, "run", side_effect=fail), patch.object(transcode, "_encode_nv12", side_effect=nv12):
        assert not transcode._dvd_hevc_trial(["/a.vob"], {"codec": "h265"})
    assert modes == ["direct", "direct", "direct", "direct", "nv12"], modes


if __name__ == "__main__":
    if not FF:
        print("ffmpeg chybí – test nelze spustit")
        sys.exit(2)
    failed = 0
    iso = None
    for name, fn in list(globals().items()):
        if not name.startswith("test_"):
            continue
        try:
            if name == "test_dvd_to_h265":
                fn(iso)
            else:
                r = fn()
                if name == "test_dvd_video_author_and_iso":
                    iso = os.path.join(TMP, "dvd.iso")
            print("OK  ", name)
        except Exception:
            failed += 1
            print("FAIL", name)
            traceback.print_exc()
    shutil.rmtree(TMP, ignore_errors=True)
    print("\nVšechny testy prošly." if not failed else f"\nSELHALO: {failed}")
    sys.exit(1 if failed else 0)
