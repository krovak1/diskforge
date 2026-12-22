"""Spouštění externích programů: jednorázově i s průběžným výstupem a zrušením."""
import os
import queue
import re
import shutil
import subprocess
import threading
import time

from . import plat

if plat.IS_WIN and plat.tools_dir():       # přibalené ffmpeg, dvdauthor… mají přednost
    os.environ["PATH"] = plat.tools_dir() + os.pathsep + os.environ.get("PATH", "")

ENV = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
_SPLIT = re.compile(rb"[\r\n]+")


def which(name):
    return shutil.which(name)


def run(cmd, timeout=30, env=None, cwd=None):
    """Vrátí (návratový kód, výstup). Chybějící program = (127, zpráva)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=env or ENV, cwd=cwd, errors="replace", stdin=subprocess.DEVNULL,
                           creationflags=plat.NO_WINDOW)
    except FileNotFoundError:
        return 127, f"{cmd[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except OSError as e:
        return 126, str(e)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def stream(cmd, on_text, cancel=None, tick=None, cwd=None, env=None):
    """Spustí příkaz a každý řádek (dělený \\n i \\r) předá funkci on_text.

    Vrací (návratový kód, zrušeno). tick() se volá zhruba 4× za sekundu (např. pro průběh podle velikosti souboru).
    """
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
                             env=env or ENV, cwd=cwd, stdin=subprocess.DEVNULL, creationflags=plat.NO_WINDOW)
    except OSError as e:
        on_text(str(e))
        return (127 if isinstance(e, FileNotFoundError) else 126), False
    q = queue.Queue()

    def reader():                       # čtení v samostatném vlákně: funguje stejně na Linuxu i Windows
        try:
            while True:
                data = os.read(p.stdout.fileno(), 8192)
                if not data:
                    break
                q.put(data)
        except OSError:
            pass
        q.put(None)
    threading.Thread(target=reader, daemon=True).start()
    buf = b""
    cancelled = False
    done = False
    while not done:
        try:
            data = q.get(timeout=0.25)
        except queue.Empty:
            data = b""
        else:
            if data is None:
                done = True
                data = b""
        if data:
            buf += data
            parts = _SPLIT.split(buf)
            buf = parts.pop()
            for part in parts:
                if part.strip():
                    on_text(part.decode("utf-8", "replace").strip())
        if tick:
            tick()
        if cancel and cancel() and not cancelled:
            cancelled = True
            p.terminate()
            try:
                p.wait(timeout=4)
            except subprocess.TimeoutExpired:
                p.kill()
            break
    if buf.strip():
        on_text(buf.decode("utf-8", "replace").strip())
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    p.stdout.close()
    return p.returncode, cancelled


def pkexec_hint():
    return "pkexec" if which("pkexec") else "sudo"


def powershell(script, timeout=60, on_text=None, cancel=None):
    """Spustí skript ve Windows PowerShellu (zakódovaný, bez problémů s uvozovkami). Vrací (kód, výstup)."""
    import base64
    head = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ProgressPreference='SilentlyContinue';"
    enc = base64.b64encode((head + script).encode("utf-16-le")).decode()
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc]
    if on_text is None:
        return run(cmd, timeout=timeout)
    lines = []

    def on_line(t):
        lines.append(t)
        on_text(t)
    rc, cancelled = stream(cmd, on_line, cancel)
    return (-1 if cancelled else rc), "\n".join(lines)


def distro_family():
    ids = ""
    try:
        with open("/etc/os-release", encoding="utf-8") as f:
            for line in f:
                if line.startswith(("ID=", "ID_LIKE=")):
                    ids += " " + line.split("=", 1)[1].strip().strip('"').lower()
    except OSError:
        pass
    if any(x in ids for x in ("fedora", "rhel", "centos", "suse")):
        return "fedora"
    if any(x in ids for x in ("debian", "ubuntu", "mint", "neon")):
        return "debian"
    if any(x in ids for x in ("arch", "manjaro")):
        return "arch"
    return "other"


def human_time(sec):
    sec = int(max(0, sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class Throttle:
    """Pomůcka: vrací True nejvýše jednou za zadaný interval."""

    def __init__(self, interval=0.2):
        self.interval = interval
        self.last = 0.0

    def __call__(self, force=False):
        now = time.monotonic()
        if force or now - self.last >= self.interval:
            self.last = now
            return True
        return False
