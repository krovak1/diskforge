"""Převod videa (DVD → H.264/Xvid v MP4/MKV) s podporou GPU: AMD/Intel VAAPI, NVIDIA NVENC, jinak CPU.
Nastavení a postupy vycházejí z aplikace MediaForge.

GPU se používá jen tehdy, když projde zkušebním kódováním (a výsledek jde čistě dekódovat); jinak se převádí na procesoru.
"""
import glob
import os
import re
import shutil
import tempfile

from . import plat
from .audio import AudioError, ffmpeg_run
from .i18n import tr
from .images import Cancelled
from .procs import run, which

PROFILES = {
    "balanced": {"codec": "h264", "container": "mp4", "crf": 24, "preset": "medium", "resolution": "original"},
    "small": {"codec": "h264", "container": "mkv", "crf": 28, "preset": "medium", "resolution": "original"},
    "archive": {"codec": "h264", "container": "mkv", "crf": 20, "preset": "slow", "resolution": "original"},
    "compat": {"codec": "h264", "container": "mp4", "crf": 21, "preset": "medium", "resolution": "original"},
    "fast": {"codec": "h264", "container": "mp4", "crf": 26, "preset": "veryfast", "resolution": "original"},
}
RESOLUTIONS = {"original": 0, "1080p": 1080, "720p": 720, "576p": 576, "480p": 480, "360p": 360}

_gpu_cache = {}


def vaapi_device(vendor=None):
    devices = sorted(glob.glob("/dev/dri/renderD*"))
    if vendor in ("amd", "intel"):
        wanted = {"amd": "0x1002", "intel": "0x8086"}[vendor]
        for dev in devices:
            try:
                with open("/sys/class/drm/" + os.path.basename(dev) + "/device/vendor") as f:
                    if f.read().strip() == wanted:
                        return dev
            except OSError:
                continue
    return devices[0] if devices else "/dev/dri/renderD128"


def gpu_vendor():
    for f in sorted(glob.glob("/sys/class/drm/renderD*/device/vendor")):
        try:
            with open(f) as vendor_file:
                v = vendor_file.read().strip()
        except OSError:
            continue
        if v == "0x1002":
            return "amd"
        if v == "0x8086":
            return "intel"
    return ""


def encoder_name(codec, gpu):
    if codec == "xvid":
        return "libxvid"
    base = "h264"
    if gpu == "nvidia":
        return f"{base}_nvenc"
    if gpu in ("amd", "intel"):
        if plat.IS_WIN:
            return f"{base}_amf" if gpu == "amd" else f"{base}_qsv"
        return f"{base}_vaapi"
    return "libx264"


def _list_encoders():
    ff = which("ffmpeg")
    if not ff:
        return ""
    rc, out = run([ff, "-hide_banner", "-encoders"], timeout=15)
    return out


def _probe_encoder(gpu, codec="h264"):
    enc = encoder_name(codec, gpu)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if gpu in ("amd", "intel") and plat.IS_WIN:
        cmd += ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=1", "-pix_fmt", "nv12", "-c:v", enc]
    elif gpu in ("amd", "intel"):
        dev = vaapi_device(gpu)
        cmd += ["-init_hw_device", f"vaapi=va:{dev}", "-filter_hw_device", "va", "-f", "lavfi", "-i",
                "testsrc2=size=640x360:rate=25:duration=1", "-vf", "format=nv12,hwupload", "-c:v", enc]
    else:
        cmd += ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=1", "-c:v", enc]
    rc, _out = run(cmd + ["-f", "null", "-"], timeout=40)
    return rc == 0


def detect_gpus(probe=True, force=False):
    if force:
        _gpu_cache.clear()
    cache_key = ("v", probe)
    if _gpu_cache.get(cache_key) is not None and not force:
        return list(_gpu_cache[cache_key])
    found = []
    if which("ffmpeg") and plat.IS_WIN:
        enc = _list_encoders()
        for name, g in (("h264_nvenc", "nvidia"), ("h264_amf", "amd"), ("h264_qsv", "intel")):
            if any(encoder_name(c, g) in enc and (not probe or _probe_encoder(g, c))
                   for c in ("h264",)):
                found.append(g)
    elif which("ffmpeg"):
        enc = _list_encoders()
        if ("h264_nvenc" in enc) and (os.path.exists("/dev/nvidiactl") or which("nvidia-smi")):
            if not probe or any(_probe_encoder("nvidia", c) for c in ("h264",)):
                found.append("nvidia")
        if "h264_vaapi" in enc:
            vendor = gpu_vendor() or "amd"
            if os.path.exists(vaapi_device(vendor)) and (not probe or any(
                    encoder_name(c, vendor) in enc and _probe_encoder(vendor, c)
                    for c in ("h264",))):
                found.append(vendor)
    found.append("cpu")
    _gpu_cache[cache_key] = found
    return list(found)


def gpu_label(g):
    if plat.IS_WIN:
        return {"nvidia": "NVIDIA (NVENC)", "amd": "AMD (AMF)", "intel": "Intel (Quick Sync)",
                "cpu": tr('Procesor (CPU)')}.get(g, g)
    return {"nvidia": "NVIDIA (NVENC)", "amd": "AMD (VAAPI)", "intel": "Intel (VAAPI)",
            "cpu": tr('Procesor (CPU)')}.get(g, g)


def resolution_height(value):
    if value in (None, "", "original", 0):
        return 0
    if isinstance(value, int):
        return value
    m = re.search(r"(\d+)", str(value))
    return int(m.group(1)) if m else 0


def _video_filters(s, hw_upload):
    vf = []
    if s.get("deinterlace", "auto") != "off":
        vf.append("yadif=mode=0:deint=" + ("interlaced" if s.get("deinterlace", "auto") == "auto" else "all"))
    vf.append("scale='trunc(iw*sar/2)*2':ih,setsar=1")
    if s.get("crop"):
        vf.append("crop=" + s["crop"])
    h = resolution_height(s.get("resolution", "original"))
    if h:
        vf.append(f"scale=-2:{h}:flags=lanczos")
    if hw_upload:
        vf += ["scale=trunc(iw/2)*2:trunc(ih/2)*2", "format=nv12", "hwupload"]
    return ",".join(vf)


def build_command(inputs, dst, s, gpu, title_index=0, src_args=()):
    codec = "xvid" if s.get("codec") == "xvid" else "h264"
    if codec == "xvid":
        gpu = "cpu"
    enc = encoder_name(codec, gpu)
    src = "concat:" + "|".join(inputs) if len(inputs) > 1 else inputs[0]
    cmd = ["ffmpeg", "-y", "-analyzeduration", "200M", "-probesize", "200M"]
    if len(inputs) > 1:
        cmd += ["-fflags", "+genpts+discardcorrupt", "-err_detect", "ignore_err"]
    vaapi = gpu in ("amd", "intel") and not plat.IS_WIN
    if vaapi:
        cmd += ["-init_hw_device", f"vaapi=va:{s.get('vaapi_dev') or vaapi_device(gpu)}", "-filter_hw_device", "va"]
    cmd += list(src_args) + ["-i", src, "-map", "0:v:0", "-vf", _video_filters(s, vaapi), "-c:v", enc]
    crf = int(s.get("crf", 24))
    br = int(s.get("bitrate", 0) or 0)
    if codec == "xvid":
        cmd += ["-b:v", f"{br}k"] if br else ["-q:v", str(max(2, min(31, round(crf / 5))))]
        if s.get("container") == "avi":
            cmd += ["-tag:v", "XVID"]
    elif vaapi:
        if br:
            cmd += ["-b:v", f"{br}k"]
        else:
            cmd += ["-rc_mode", "CQP"]
            cmd += ["-global_quality", str(crf)]
    elif gpu == "amd":
        if br:
            cmd += ["-rc", "vbr_peak", "-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k"]
        else:
            cmd += ["-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf), "-qp_b", str(crf)]
        cmd += ["-quality", "balanced"]
    elif gpu == "intel":
        if br:
            cmd += ["-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k"]
        else:
            cmd += ["-global_quality", str(crf)]
        cmd += ["-preset", s.get("preset", "medium")]
    elif gpu == "nvidia":
        if br:
            cmd += ["-rc", "vbr", "-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k"]
        else:
            cmd += ["-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
        cmd += ["-preset", "p5"]
    else:
        if br:
            cmd += ["-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k"]
        else:
            cmd += ["-crf", str(crf)]
        cmd += ["-preset", s.get("preset", "medium")]
    if not vaapi:
        cmd += ["-pix_fmt", "nv12" if gpu in ("amd", "intel") and plat.IS_WIN else "yuv420p"]
    audio = s.get("audio", "aac")
    if audio == "none":
        cmd += ["-an"]
    else:
        langs = s.get("audio_streams") or ["0:a?"]
        for a in langs:
            cmd += ["-map", a]
        if audio == "copy" and s.get("container") == "mkv":
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "aac", "-b:a", s.get("audio_br", "192k"), "-ac", "2"]
    if s.get("subs") and s.get("container") == "mkv":
        cmd += ["-map", "0:s?", "-c:s", "copy"]
    if s.get("container") == "mp4":
        cmd += ["-movflags", "+faststart"]
    cmd += ["-max_muxing_queue_size", "4096"]
    for k, v in (s.get("metadata") or {}).items():
        if v:
            cmd += ["-metadata", f"{k}={v}"]
    return cmd + [dst]


def _decodes_clean(path, start=0, seconds=20, on_text=None):
    """Dekóduje úsek souboru; poškozený proud vyvolá řadu chyb dekodéru. Časový limit = nevíme (bereme jako v pořádku)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-hwaccel", "none"]
    if start:
        cmd += ["-ss", str(int(start))]
    cmd += ["-i", path, "-map", "0:v:0", "-an", "-sn", "-t", str(seconds), "-f", "null", "-"]
    rc, out = run(cmd, timeout=120)
    # Reject decoder errors even if FFmpeg exits successfully.
    ok = rc == 0 and not out.strip()
    if not ok and on_text:
        on_text(f"GPU validation decode (exit {rc}): {out[:600]}")
    return ok


def has_frame(path):
    rc, log = run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-map", "0:v:0",
                   "-frames:v", "1", "-f", "framecrc", "-"], timeout=30)
    return rc == 0 and bool(re.search(r"^0,", log, re.M))


def _output_ok(dst, duration, on_text=None):
    """Rychlá kontrola výstupu z GPU: začátek a střed souboru se musí dekódovat bez chyb."""
    if not os.path.isfile(dst) or os.path.getsize(dst) == 0:
        return False
    if not _decodes_clean(dst, 0, on_text=on_text):
        return False
    return duration < 120 or _decodes_clean(dst, duration / 2, on_text=on_text)


def gpu_works(gpu, codec="h264", on_text=None, settings=None):
    if gpu == "cpu":
        return True
    if codec == "xvid":
        return False
    settings = settings if settings is not None else {}
    cache = settings.setdefault("_probe_results", {})
    key = (gpu, codec, settings.get("vaapi_dev"), settings.get("bitrate"), settings.get("crf"), settings.get("resolution"))
    if key not in cache:
        cache[key] = _trial(gpu, codec, on_text, settings, "default")
    return cache[key]


def _trial(gpu, codec, on_text, settings, mode):
    ok = False
    tmp = tempfile.mkdtemp(prefix="df-gpu-")
    try:
        out = os.path.join(tmp, "test.mp4")
        s = {"codec": codec, "container": "mp4", "crf": 24, "preset": "medium", "deinterlace": "off",
             "resolution": "original", "audio": "none"}
        s.update({k: settings[k] for k in ("vaapi_dev", "bitrate", "crf", "resolution") if k in settings})
        if on_text:
            on_text(f"GPU test: {mode}")
        cmd = build_command(["testsrc2=size=720x576:rate=25:duration=2,setsar=64/45"], out, s, gpu, src_args=["-f", "lavfi"])
        rc, probe_log = run(cmd[:1] + ["-hide_banner", "-loglevel", "error"] + cmd[1:], timeout=90)
        size = os.path.getsize(out) if os.path.isfile(out) else 0
        if on_text:
            on_text(f"GPU probe ({encoder_name(codec, gpu)}): exit {rc}, {size} bytes")
        ok = rc == 0 and size > 0 and _decodes_clean(out, 0, 5, on_text)
        if not ok and on_text:
            on_text(f"GPU probe ({encoder_name(codec, gpu)}, exit {rc}): {probe_log or 'output validation failed'}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ok


def convert(inputs, dst, s, duration, gpu="auto", on_progress=None, on_text=None, cancel=None):
    avail = detect_gpus(probe=plat.IS_WIN)
    codec = s.get("codec", "h264")
    if codec == "xvid":
        gpu = "cpu"
    if gpu == "auto":
        gpu = next((g for g in avail if g != "cpu" and gpu_works(g, codec, on_text, s)), "cpu")
    elif gpu != "cpu" and not gpu_works(gpu, codec, on_text, s):
        if on_text:
            on_text(tr('Kodér {g} nepřešel zkušebním testem, používám procesor (CPU).').format(g=gpu_label(gpu)))
        gpu = "cpu"
    tried = [gpu] + (["cpu"] if gpu != "cpu" else [])
    last_err = None
    for g in tried:
        cmd = build_command(inputs, dst, s, g)
        if on_text:
            on_text("FFmpeg: " + repr(cmd))
            on_text((tr('Kóduji pomocí {g}') + ": {c}").format(g=gpu_label(g), c=encoder_name(codec, g)))
        try:
            ffmpeg_run(cmd, duration, on_progress, on_text, cancel)
            if g != "cpu" and not _output_ok(dst, duration, on_text):
                raise AudioError(tr('Výstup z GPU je poškozený.'))
            return g
        except Cancelled:
            try:
                os.unlink(dst)
            except OSError:
                pass
            raise
        except AudioError as e:
            last_err = e
            try:
                os.unlink(dst)
            except OSError:
                pass
            if g != "cpu" and on_text:
                on_text(str(e))
                on_text(tr('Kódování na GPU selhalo, zkouším procesor (CPU)…'))
    raise last_err
