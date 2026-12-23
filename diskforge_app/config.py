"""Nastavení a cesty aplikace DiskForge."""
import copy
import json
import os
import sys
import threading

APP_NAME = "DiskForge"
APP_ID = "diskforge"
VERSION = "2.3.5"
GITHUB_REPO = "krovak1/diskforge"

HOME = os.path.expanduser("~")
IS_WIN = sys.platform == "win32"
if IS_WIN:
    CONFIG_DIR = os.path.join(os.environ.get("APPDATA", os.path.join(HOME, "AppData", "Roaming")), APP_NAME)
    DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local")), APP_NAME)
    CACHE_DIR = os.path.join(DATA_DIR, "Cache")
else:
    CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config")), APP_ID)
    DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.join(HOME, ".local", "share")), APP_ID)
    CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache")), APP_ID)


def _migrate_legacy():
    """Program se dříve jmenoval VirtualDrive: převezme jeho nastavení, katalog i protokol."""
    import shutil
    if IS_WIN:
        return
    for new in (CONFIG_DIR, DATA_DIR):
        old = os.path.join(os.path.dirname(new), "virtualdrive")
        if os.path.isdir(old) and not os.path.exists(new):
            try:
                shutil.copytree(old, new)
            except OSError:
                pass


_migrate_legacy()
CONFIG_FILE = os.path.join(CONFIG_DIR, "nastaveni.json")
CATALOG_FILE = os.path.join(DATA_DIR, "katalog.json")
LOG_FILE = os.path.join(DATA_DIR, "protokol.json")
MOUNTS_FILE = os.path.join(DATA_DIR, "pripojeno.json")


def _win_folder(csidl, fallback):
    """Windows: skutečná složka Dokumenty / Stažené (i když je přesměrovaná např. do OneDrive)."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
            return buf.value
    except (AttributeError, OSError):
        pass
    return os.path.join(HOME, fallback)


def _xdg_dir(name, fallback):
    """Vrátí XDG uživatelskou složku (Stažené, Dokumenty…) i v české lokalizaci."""
    if IS_WIN:
        return _win_folder(5 if name == "DOCUMENTS" else 0x28, "Documents" if name == "DOCUMENTS" else "Downloads") \
            if name == "DOCUMENTS" else os.path.join(HOME, "Downloads")
    try:
        with open(os.path.join(HOME, ".config", "user-dirs.dirs"), encoding="utf-8") as f:
            for line in f:
                if line.startswith(f"XDG_{name}_DIR="):
                    return line.split("=", 1)[1].strip().strip('"').replace("$HOME", HOME)
    except OSError:
        pass
    for cand in fallback:
        p = os.path.join(HOME, cand)
        if os.path.isdir(p):
            return p
    return os.path.join(HOME, fallback[0])


DOWNLOADS = _xdg_dir("DOWNLOAD", ["Stažené", "Downloads"])
DOCUMENTS = _xdg_dir("DOCUMENTS", ["Dokumenty", "Documents"])
DEFAULT_IMAGE_DIR = os.path.join(DOCUMENTS, "Obrazy disků")

DEFAULTS = {
    "theme": "dark",              # dark / light / mussel
    "language": "auto",           # auto / cs / en
    "open_after_mount": True,     # po připojení otevřít složku disku
    "tray_on_close": True,        # zavření okna = schovat do lišty
    "notify": True,
    "image_dir": DEFAULT_IMAGE_DIR,
    "watch_dirs": [DEFAULT_IMAGE_DIR, DOWNLOADS],
    "rip_format": "auto",         # auto / iso / bincue
    "rip_skip_errors": True,
    "rip_trim": True,
    "rip_checksum": True,
    "burn_verify": True,
    "burn_eject": True,
    "burn_speed": "auto",         # auto nebo číslo (násobek)
    "burn_mode": "sao",           # sao / tao
    "copy_keep_image": False,
    "audio_gap": True,            # 2 s pauza mezi skladbami audio CD
    "audio_fmt": "mp3:V0",        # výstup při čtení audio CD
    "conv_profile": "balanced",   # převod DVD → video (podle MediaForge)
    "conv_codec": "h264",
    "conv_container": "mp4",
    "conv_crf": 24,
    "conv_preset": "medium",
    "conv_resolution": "original",
    "conv_deinterlace": "auto",
    "conv_audio": "aac",
    "conv_gpu": "auto",
    "conv_out_dir": "",
    "dvd_standard": "pal",
}


class Config:
    def __init__(self, path=None):
        self.path = path or CONFIG_FILE
        self._lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                self.data.update(saved)
        except (OSError, ValueError):
            pass

    def get(self, key, default=None):
        with self._lock:
            return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key, value):
        with self._lock:
            self.data[key] = value
            self.save()

    def save(self):
        with self._lock:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self.path)
            except OSError:
                pass


_cfg = None


def cfg():
    global _cfg
    if _cfg is None:
        _cfg = Config()
    return _cfg
