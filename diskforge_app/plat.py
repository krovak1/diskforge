"""Rozdíly mezi systémy: Linux a Windows (cesty, čtení zařízení, spouštění programů)."""
import os
import sys

IS_WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WIN else 0     # CREATE_NO_WINDOW – bez blikajících konzolí


def app_dir():
    """Složka programu (u instalace z PyInstalleru složka s .exe)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tools_dir():
    """Přibalené programy (ffmpeg, dvdauthor…) – jen na Windows."""
    for base in (app_dir(), getattr(sys, "_MEIPASS", "")):
        d = os.path.join(base, "tools") if base else ""
        if d and os.path.isdir(d):
            return d
    return ""


def pread(fd, n, pos):
    """os.pread, který funguje i na Windows (tam ho Python nemá)."""
    if hasattr(os, "pread"):
        return os.pread(fd, n, pos)
    os.lseek(fd, pos, os.SEEK_SET)
    return os.read(fd, n)


def open_device(path):
    """Otevře zařízení / soubor pro čtení po sektorech (na Windows i '\\\\.\\D:')."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    return os.open(path, flags)


def raw_path(dev):
    """'D:' → '\\\\.\\D:' na Windows; na Linuxu beze změny."""
    if IS_WIN and len(dev) >= 2 and dev[1] == ":" and not dev.startswith("\\\\"):
        return "\\\\.\\" + dev[:2]
    return dev


def fd_size(fd):
    """Velikost souboru nebo zařízení v bajtech (0 = nelze zjistit)."""
    try:
        size = os.lseek(fd, 0, os.SEEK_END)
        os.lseek(fd, 0, os.SEEK_SET)
        if size > 0 or not IS_WIN:
            return size
    except OSError:
        if not IS_WIN:
            return 0
    from . import winplat
    return winplat.handle_length(fd)
