#!/usr/bin/env python3
"""Smoke test GUI v offscreen režimu: všechny stránky ve všech motivech + snímky obrazovky."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp(prefix="vd-gui-")
os.environ["HOME"] = tmp
os.environ["XDG_CONFIG_HOME"] = tmp + "/cfg"
os.environ["XDG_DATA_HOME"] = tmp + "/data"
os.environ["XDG_CACHE_HOME"] = tmp + "/cache"
os.environ["DISKFORGE_LANG"] = os.environ.get("DISKFORGE_LANG", "cs")
SHOTS = os.environ.get("VD_SHOTS", "")

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

app = QApplication([])
from diskforge_app.ui import theme
from diskforge_app.ui.core import Core
from diskforge_app.ui.main_window import PAGES, MainWindow

ok = True


def check(cond, msg):
    global ok
    print(("OK   " if cond else "FAIL ") + msg)
    ok = ok and bool(cond)


def pump(ms=150):
    from PyQt6.QtCore import QEventLoop
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


# fiktivní ISO do katalogu
iso = os.path.join(tmp, "test.iso")
with open(iso, "wb") as f:
    f.write(b"\0" * 32768 + b"\x01CD001\x01" + b"\0" * 33 + b"TESTDISK".ljust(32) + b"\0" * 100000)

for name in ("dark", "light", "mussel"):
    theme.set_theme(name)
    app.setStyleSheet(theme.stylesheet())
    core = Core()
    core.catalog.add(iso)
    win = MainWindow(core)
    win.resize(1180, 840)
    pump(300)
    for key, title, cls in PAGES:
        win.go(key)
        pump(120)
        check(win.stack.currentWidget() is win.pages[key], f"{name}: stránka {key}")
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            win.grab().save(os.path.join(SHOTS, f"{name}-{key}.png"))
    # přepnutí motivu za běhu
    win.change_theme("dark" if name != "dark" else "light")
    pump(200)
    check(win.stack.count() == len(PAGES), f"{name}: změna motivu přestavěla okno")
    theme.set_theme(name)
    # navigační ikony mají barvu každé položky
    cols = {theme.nav_color(k) for k, _t, _c in PAGES}
    check(len(cols) == len(PAGES), f"{name}: každá položka menu má jinou barvu ikony")
    win.quitting = True
    win.close()
    core.mount_timer.stop()
    core.drive_timer.stop()
    pump(50)

# args z příkazové řádky
theme.set_theme("dark")
core = Core()
win = MainWindow(core, start_hidden=True)
win.handle_args({"burn": iso, "tray_only": True})
check(win.current == "burn" and win.pages["burn"].path.text() == iso, "handle_args --burn")
win.handle_args({"checksum": iso, "tray_only": True})
check(win.current == "tools" and win.pages["tools"].s_file.text() == iso, "handle_args --checksum")
win.handle_args({"iso_folder": tmp, "tray_only": True})
check(win.pages["tools"].f_dir.text() == tmp, "handle_args --iso-from-folder")
win.handle_args({"rip": True, "tray_only": True})
check(win.current == "download", "handle_args --rip")

# úloha: kontrolní součet přes GUI
t = win.pages["tools"]
t.s_file.setText(iso)
t.checksum()
for _ in range(40):
    pump(100)
    if not core.busy():
        break
import hashlib
check(t.s_result.text() == hashlib.sha256(open(iso, "rb").read()).hexdigest(), "kontrolní součet přes GUI")
check(any(e["kind"] == "checksum" for e in core.oplog.all()), "úloha zapsána do protokolu")

# ISO ze složky přes GUI (vyžaduje xorriso)
import shutil
if shutil.which("xorriso"):
    src = os.path.join(tmp, "obsah")
    os.makedirs(src)
    open(os.path.join(src, "a.txt"), "w").write("ahoj")
    t.f_dir.setText(src)
    t.f_label.setText("OBSAH")
    t.make_iso()
    for _ in range(80):
        pump(100)
        if not core.busy():
            break
    made = [e for e in core.catalog.all() if "obsah" in e["path"]]
    check(bool(made) and os.path.getsize(made[0]["path"]) > 0, "ISO ze složky přes GUI + zápis do katalogu")
    check(core.catalog.all()[0] is not None, "katalog obsahuje obrazy")

win.quitting = True
core.mount_timer.stop()
core.drive_timer.stop()
print("\nVŠE V POŘÁDKU" if ok else "\nCHYBY!")
sys.exit(0 if ok else 1)
