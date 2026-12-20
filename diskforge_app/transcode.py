"""Převod videa (DVD → H.265/H.264 v MP4/MKV) s podporou GPU: AMD/Intel VAAPI, NVIDIA NVENC, jinak CPU.
Nastavení a postupy vycházejí z aplikace MediaForge."""
import glob
import os
import re

from . import plat
from .audio import AudioError, ffmpeg_run
from .i18n import tr
from .images import Cancelled
from .procs import run, which

# profil: (popis, kodek, kontejner, crf, rozlišení, předvolba)
PROFILES = {
    "balanced": {"codec": "h265", "container": "mp4", "crf": 24, "preset": "medium", "resolution": "original"},
    "small": {"codec": "h265", "container": "mkv", "crf": 28, "preset": "medium", "resolution": "original"},
    "archive": {"codec": "h265", "container": "mkv", "crf": 20, "preset": "slow", "resolution": "original"},
    "compat": {"codec": "h264", "container": "mp4", "crf": 21, "preset": "medium", "resolution": "original"},
    "fast": {"codec": "h264", "container": "mp4", "crf": 26, "preset": "veryfast", "resolution": "original"},
}
RESOLUTIONS = {"original": 0, "720p": 720, "576p": 576, "480p": 480}

_gpu_cache = {}


def vaapi_device():
    for i in range(128, 140):
        d = f"/dev/dri/renderD{i}"
        if os.path.exists(d):
            return d
    return "/dev/dri/renderD128"


def gpu_vendor():
    """'amd' / 'intel' / '' podle /sys (VAAPI zařízení)."""
    for f in sorted(glob.glob("/sys/class/drm/renderD*/device/vendor")):
        try:
            v = open(f).read().strip()
        except OSError:
            continue
        if v == "0x1002":
            return "amd"
        if v == "0x8086":
            return "intel"
    return ""


def encoder_name(codec, gpu):
    base = "hevc" if codec == "h265" else "h264"
    if gpu == "nvidia":
        return f"{base}_nvenc"
    if gpu in ("amd", "intel"):
        if plat.IS_WIN:                  # Windows: AMD → AMF, Intel → Quick Sync
            return f"{base}_amf" if gpu == "amd" else f"{base}_qsv"
        return f"{base}_vaapi"
    return "libx265" if codec == "h265" else "libx264"


def _list_encoders():
    ff = which("ffmpeg")
    if not ff:
        return ""
    rc, out = run([ff, "-hide_banner", "-encoders"], timeout=15)
    return out


def _probe_encoder(gpu, codec="h265"):
    """Skutečně zkusí zakódovat 1 sekundu – existence kodéru v ffmpeg ještě neznamená, že GPU funguje."""
    enc = encoder_name(codec, gpu)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if gpu in ("amd", "intel") and plat.IS_WIN:
        cmd += ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=1", "-pix_fmt", "nv12", "-c:v", enc]
    elif gpu in ("amd", "intel"):
        dev = vaapi_device()
        cmd += ["-init_hw_device", f"vaapi=va:{dev}", "-filter_hw_device", "va", "-f", "lavfi", "-i",
                "testsrc2=size=640x360:rate=25:duration=1", "-vf", "format=nv12,hwupload", "-c:v", enc]
    else:
        cmd += ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=1", "-c:v", enc]
    rc, _out = run(cmd + ["-f", "null", "-"], timeout=40)
    return rc == 0


def detect_gpus(probe=True, force=False):
    """Seřazený seznam použitelných kodérů: 'nvidia', 'amd', 'intel' (jen ty, co opravdu fungují) + vždy 'cpu'."""
    if _gpu_cache.get("v") is not None and not force:
        return list(_gpu_cache["v"])
    found = []
    if which("ffmpeg") and plat.IS_WIN:
        enc = _list_encoders()
        for name, g in (("hevc_nvenc", "nvidia"), ("hevc_amf", "amd"), ("hevc_qsv", "intel")):
            if name in enc and _probe_encoder(g):          # na Windows vždy skutečná zkouška
                found.append(g)
    elif which("ffmpeg"):
        enc = _list_encoders()
        if "hevc_nvenc" in enc and (os.path.exists("/dev/nvidiactl") or which("nvidia-smi")):
            if not probe or _probe_encoder("nvidia"):
                found.append("nvidia")
        if "hevc_vaapi" in enc and os.path.exists(vaapi_device()):
            vendor = gpu_vendor() or "amd"
            if not probe or _probe_encoder(vendor):
                found.append(vendor)
    found.append("cpu")
    _gpu_cache["v"] = found
    return list(found)


def gpu_label(g):
    if plat.IS_WIN:
        return {"nvidia": "NVIDIA (NVENC)", "amd": "AMD (AMF)", "intel": "Intel (Quick Sync)",
                "cpu": tr('Procesor (CPU)')}.get(g, g)
    return {"nvidia": "NVIDIA (NVENC)", "amd": "AMD (VAAPI)", "intel": "Intel (VAAPI)",
            "cpu": tr('Procesor (CPU)')}.get(g, g)


def _video_filters(s, hw_upload):
    vf = []
    if s.get("deinterlace", "auto") != "off":
        vf.append("yadif=mode=0:deint=" + ("interlaced" if s.get("deinterlace", "auto") == "auto" else "all"))
    # DVD má nečtvercové pixely (anamorfní obraz) → přepočet na čtvercové, aby poměr stran seděl
    vf.append("scale='trunc(iw*sar/2)*2':ih,setsar=1")
    if s.get("crop"):
        vf.append("crop=" + s["crop"])
    h = RESOLUTIONS.get(s.get("resolution", "original"), 0)
    if h:
        vf.append(f"scale=-2:{h}:flags=lanczos")
    if hw_upload:
        vf += ["format=nv12", "hwupload"]
    return ",".join(vf)


def build_command(inputs, dst, s, gpu, title_index=0):
    """Sestaví příkaz ffmpeg. inputs: seznam VOB souborů (spojí se přes concat:) nebo jeden soubor.
    s: nastavení (codec, container, crf, preset, resolution, deinterlace, audio, subs, bitrate, vaapi_dev)."""
    codec = s.get("codec", "h265")
    enc = encoder_name(codec, gpu)
    src = "concat:" + "|".join(inputs) if len(inputs) > 1 else inputs[0]
    cmd = ["ffmpeg", "-y", "-analyzeduration", "200M", "-probesize", "200M"]
    vaapi = gpu in ("amd", "intel") and not plat.IS_WIN
    if vaapi:
        cmd += ["-init_hw_device", f"vaapi=va:{s.get('vaapi_dev') or vaapi_device()}", "-filter_hw_device", "va"]
    elif gpu == "nvidia":
        cmd += ["-hwaccel", "auto"]
    cmd += ["-i", src, "-map", "0:v:0", "-vf", _video_filters(s, vaapi), "-c:v", enc]
    crf = int(s.get("crf", 24))
    br = int(s.get("bitrate", 0) or 0)
    if vaapi:
        # VAAPI nezná CRF: global_quality (QP), nikdy ne společně s -b:v
        cmd += ["-b:v", f"{br}k"] if br else ["-global_quality", str(crf)]
    elif gpu == "amd":                                   # Windows: AMF
        cmd += (["-rc", "vbr_peak", "-b:v", f"{br}k"] if br else
                ["-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf), "-qp_b", str(crf)]) + ["-quality", "balanced"]
    elif gpu == "intel":                                 # Windows: Quick Sync
        cmd += ["-b:v", f"{br}k"] if br else ["-global_quality", str(crf)]
        cmd += ["-preset", s.get("preset", "medium")]
    elif gpu == "nvidia":
        cmd += ["-b:v", f"{br}k"] if br else ["-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
        cmd += ["-preset", "p5"]
    else:
        cmd += ["-b:v", f"{br}k"] if br else ["-crf", str(crf)]
        cmd += ["-preset", s.get("preset", "medium")]
    if codec == "h265" and s.get("container", "mp4") in ("mp4", "mov"):
        cmd += ["-tag:v", "hvc1"]                       # přehrávače Apple/TV chtějí hvc1
    cmd += ["-pix_fmt", "nv12" if gpu in ("amd", "intel") and plat.IS_WIN else "yuv420p"] if not vaapi else []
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
    elif s.get("subs") and s.get("container") == "mp4":
        pass                                            # bitmapové titulky DVD nelze do MP4
    if s.get("container") == "mp4":
        cmd += ["-movflags", "+faststart"]
    for k, v in (s.get("metadata") or {}).items():
        if v:
            cmd += ["-metadata", f"{k}={v}"]
    return cmd + [dst]


def convert(inputs, dst, s, duration, gpu="auto", on_progress=None, on_text=None, cancel=None):
    """Kóduje s vybraným GPU; při chybě GPU automaticky zkusí CPU. Vrací použité 'gpu'."""
    avail = detect_gpus(probe=plat.IS_WIN)
    if gpu == "auto":
        gpu = avail[0]
    tried = [gpu] + (["cpu"] if gpu != "cpu" else [])
    last_err = None
    for g in tried:
        cmd = build_command(inputs, dst, s, g)
        if on_text:
            on_text((tr('Kóduji pomocí {g}') + ": {c}").format(g=gpu_label(g), c=encoder_name(s.get("codec", "h265"), g)))
        try:
            ffmpeg_run(cmd, duration, on_progress, on_text, cancel)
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
                on_text(tr('Kódování na GPU selhalo, zkouším procesor (CPU)…'))
    raise last_err
