"""Spouštění externích programů: jednorázově i s průběžným výstupem a zrušením."""
import os
import re
import select
import shutil
import subprocess
import time

ENV = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
_SPLIT = re.compile(rb"[\r\n]+")


def which(name):
    return shutil.which(name)


def run(cmd, timeout=30, env=None, cwd=None):
    """Vrátí (návratový kód, výstup). Chybějící program = (127, zpráva)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=env or ENV, cwd=cwd, errors="replace")
    except FileNotFoundError:
        return 127, f"{cmd[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def stream(cmd, on_text, cancel=None, tick=None, cwd=None, env=None):
    """Spustí příkaz a každý řádek (dělený \\n i \\r) předá funkci on_text.

    Vrací (návratový kód, zrušeno). tick() se volá zhruba 4× za sekundu (např. pro průběh podle velikosti souboru).
    """
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
                             env=env or ENV, cwd=cwd, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        on_text(f"{cmd[0]}: command not found")
        return 127, False
    fd = p.stdout.fileno()
    buf = b""
    cancelled = False
    while True:
        r, _, _ = select.select([fd], [], [], 0.25)
        if r:
            data = os.read(fd, 8192)
            if not data:
                break
            buf += data
            parts = _SPLIT.split(buf)
            buf = parts.pop()
            for part in parts:
                if part.strip():
                    on_text(part.decode("utf-8", "replace").strip())
        else:
            if p.poll() is not None and not r:
                # proces skončil a nic dalšího nepřijde
                try:
                    rest = os.read(fd, 8192)
                except OSError:
                    rest = b""
                if not rest:
                    break
                buf += rest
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
    return p.returncode, cancelled


def pkexec_hint():
    return "pkexec" if which("pkexec") else "sudo"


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
