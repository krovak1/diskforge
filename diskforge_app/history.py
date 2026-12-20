"""Katalog obrazů a protokol operací (JSON v ~/.local/share/diskforge)."""
import json
import os
import threading
import time

from .config import CATALOG_FILE, DATA_DIR, LOG_FILE
from .images import image_info, is_image, scan_dir

_lock = threading.RLock()


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _save(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


class Catalog:
    def __init__(self, path=None):
        self.path = path or CATALOG_FILE

    def all(self):
        with _lock:
            return _load(self.path, [])

    def paths(self):
        return {e["path"] for e in self.all()}

    def add(self, path, sha256=""):
        path = os.path.abspath(path)
        if not is_image(path) or not os.path.exists(path):
            return None
        with _lock:
            items = _load(self.path, [])
            info = image_info(path)
            entry = next((e for e in items if e["path"] == path), None)
            if entry is None:
                entry = {"path": path, "added": int(time.time())}
                items.append(entry)
            entry.update(kind=info["kind"], size=info["size"], label=info["label"])
            if sha256:
                entry["sha256"] = sha256
            _save(self.path, items)
            return entry

    def remove(self, path):
        with _lock:
            items = [e for e in _load(self.path, []) if e["path"] != path]
            _save(self.path, items)

    def scan(self, folders, on_text=None):
        """Přidá obrazy nalezené ve složkách. Vrací počet nových."""
        before = self.paths()
        n = 0
        for folder in folders:
            for p in scan_dir(folder):
                if p not in before:
                    if self.add(p):
                        n += 1
                        before.add(p)
        return n

    def prune_missing(self):
        with _lock:
            items = _load(self.path, [])
            keep = [e for e in items if os.path.exists(e["path"])]
            if len(keep) != len(items):
                _save(self.path, keep)
            return len(items) - len(keep)


class OpLog:
    LIMIT = 500

    def __init__(self, path=None):
        self.path = path or LOG_FILE

    def all(self):
        with _lock:
            return _load(self.path, [])

    def add(self, kind, title, ok=True, detail=""):
        with _lock:
            items = _load(self.path, [])
            items.append({"ts": int(time.time()), "kind": kind, "title": title, "ok": bool(ok), "detail": detail})
            _save(self.path, items[-self.LIMIT:])

    def clear(self):
        with _lock:
            _save(self.path, [])
