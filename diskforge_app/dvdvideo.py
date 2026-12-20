"""DVD-Video z MP4/AVI/MKV…: ffmpeg → MPEG-2 (VOB), dvdauthor → VIDEO_TS, ISO a vypálení."""
import json
import os
import shutil
from xml.sax.saxutils import quoteattr

from .audio import AudioError, ffmpeg_run
from .i18n import tr
from .images import Cancelled
from .procs import ENV, run, stream, which

VIDEO_EXT = (".mp4", ".m4v", ".avi", ".mkv", ".mov", ".wmv", ".mpg", ".mpeg", ".flv", ".webm", ".ts", ".m2ts", ".vob", ".3gp")
DVD_BUDGET = 4_300_000_000        # bajtů pro video (jednovrstvé DVD 4,7 GB s rezervou na ISO/UDF)
AUDIO_KBPS = 192
MIN_KBPS = 1000
MAX_KBPS = 8000
STANDARDS = {"pal": {"target": "pal-dvd", "w": 720, "h": 576, "dar_w": 1024, "sar": "64/45"},
             "ntsc": {"target": "ntsc-dvd", "w": 720, "h": 480, "dar_w": 854, "sar": "32/27"}}


def is_video(path):
    return os.path.splitext(path)[1].lower() in VIDEO_EXT


def probe(path):
    info = {"duration": 0.0, "width": 0, "height": 0, "title": os.path.splitext(os.path.basename(path))[0]}
    if not which("ffprobe"):
        return info
    rc, out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                   "stream=width,height:format=duration", "-of", "json", path], timeout=40)
    if rc != 0:
        return info
    try:
        d = json.loads(out)
        info["duration"] = float((d.get("format") or {}).get("duration") or 0)
        s = (d.get("streams") or [{}])[0]
        info["width"], info["height"] = int(s.get("width") or 0), int(s.get("height") or 0)
    except (ValueError, TypeError):
        pass
    return info


def video_kbps(total_seconds):
    """Datový tok videa tak, aby se vše vešlo na DVD. Vrací kbps nebo 0, když se to nevejde."""
    if total_seconds <= 0:
        return MAX_KBPS
    kbps = int((DVD_BUDGET * 8 / 1000) / total_seconds * 0.97) - AUDIO_KBPS
    if kbps < MIN_KBPS:
        return 0
    return min(kbps, MAX_KBPS)


def max_minutes():
    return int(DVD_BUDGET * 8 / 1000 / (MIN_KBPS + AUDIO_KBPS) / 60)


def ffmpeg_command(src, dst, standard, kbps):
    s = STANDARDS[standard]
    vf = (f"scale='trunc(iw*sar/2)*2':ih,setsar=1,"
          f"scale={s['dar_w']}:{s['h']}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
          f"pad={s['dar_w']}:{s['h']}:(ow-iw)/2:(oh-ih)/2:black,scale={s['w']}:{s['h']},setsar={s['sar']}")
    return ["ffmpeg", "-y", "-i", src, "-target", s["target"], "-aspect", "16:9", "-vf", vf,
            "-b:v", f"{kbps}k", "-maxrate", f"{min(kbps + 500, 9000)}k", "-bufsize", "1835k",
            "-c:a", "ac3", "-b:a", f"{AUDIO_KBPS}k", "-ac", "2", "-ar", "48000", dst]


def chapters(duration, step=300):
    pts = ["0"]
    t = step
    while t < duration - 60:
        pts.append(f"{t // 60}:{t % 60:02d}")
        t += step
    return ",".join(pts)


def dvdauthor_xml(movies, dest, standard):
    """movies: [(mpg, duration)]. Každý film je samostatný titul, po skončení naváže další."""
    s = STANDARDS[standard]
    rows = ['<dvdauthor dest=%s>' % quoteattr(dest), "  <vmgm />", "  <titleset>", "    <titles>",
            f'      <video format="{standard}" aspect="16:9" />']
    for i, (mpg, dur) in enumerate(movies):
        rows.append("      <pgc>")
        rows.append(f"        <vob file={quoteattr(mpg)} chapters={quoteattr(chapters(dur))} />")
        if i + 1 < len(movies):
            rows.append(f"        <post>jump title {i + 2};</post>")
        rows.append("      </pgc>")
    rows += ["    </titles>", "  </titleset>", "</dvdauthor>", ""]
    return "\n".join(rows)


def author(movies, dest, standard, workdir, on_text=None, cancel=None):
    if not which("dvdauthor"):
        raise AudioError(tr('Chybí nástroj „dvdauthor“ (balíček „dvdauthor“).'))
    xml = os.path.join(workdir, "dvd.xml")
    with open(xml, "w", encoding="utf-8") as f:
        f.write(dvdauthor_xml(movies, dest, standard))
    env = dict(ENV, VIDEO_FORMAT=standard.upper())
    last = []

    def on_line(l):
        last.append(l)
        del last[:-6]
        if on_text:
            on_text(l)
    rc, cancelled = stream(["dvdauthor", "-x", xml], on_line, cancel, env=env)
    if cancelled:
        raise Cancelled()
    if rc != 0 or not os.path.exists(os.path.join(dest, "VIDEO_TS", "VIDEO_TS.IFO")):
        raise AudioError(tr('dvdauthor selhal (kód {rc}). {tail}').format(rc=rc, tail=" ".join(last[-3:])[:300]))
    os.makedirs(os.path.join(dest, "AUDIO_TS"), exist_ok=True)
    return dest


def free_space(path):
    return shutil.disk_usage(path).free
