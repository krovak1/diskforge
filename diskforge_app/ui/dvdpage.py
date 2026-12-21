"""DVD → MP4: spolehlivé nalezení vloženého DVD (mechanika i automaticky připojený disk)."""
import os
import re

from PyQt6.QtCore import QStorageInfo
from PyQt6.QtWidgets import QComboBox, QInputDialog

from .. import drives as drv
from ..i18n import tr
from .core import run_async
from .pages_new import DvdRipPage as _DvdRipPage


def _has_video_ts(path):
    try:
        return any(os.path.isdir(os.path.join(path, n)) and n.upper() == "VIDEO_TS" for n in os.listdir(path))
    except OSError:
        return False


def find_dvd_sources():
    """[(popisek, zdroj)] – připojené disky s VIDEO_TS a mechaniky s vloženým médiem."""
    found, seen = [], set()
    for v in QStorageInfo.mountedVolumes():
        rp = v.rootPath()
        if v.isValid() and v.isReady() and rp not in seen and _has_video_ts(rp):
            seen.add(rp)
            found.append((f"{v.displayName() or v.name() or rp}  ({rp})", rp))
    try:
        ds = drv.list_drives()
    except Exception:  # noqa: BLE001
        ds = []
    for d in ds:
        if not d.get("has_media"):
            continue
        mp = d.get("mount") or ""
        if mp and mp in seen:
            continue
        src = mp if mp and _has_video_ts(mp) else d["dev"]
        if src in seen:
            continue
        seen.add(src)
        found.append((f"{d.get('name') or d['dev']} ({d['dev']}) – {d.get('text', '')}", src))
    return found, ds


class BitrateBox(QComboBox):
    """Rozbalovací menu s předvolbami datového toku; lze zadat i vlastní hodnotu v kb/s."""
    PRESETS = (500, 800, 1000, 1500, 2000, 2500, 3000, 4000, 5000, 6000, 8000, 10000)

    def __init__(self):
        super().__init__()
        self.setEditable(True)
        self.addItem(tr('Podle kvality (CRF)'), 0)
        for k in self.PRESETS:
            self.addItem(f"{k} kb/s", k)

    def value(self):
        m = re.search(r"(\d+)", self.currentText() or "")
        if self.currentIndex() == 0 and self.currentText() == self.itemText(0):
            return 0
        return int(m.group(1)) if m else 0


class DvdRipPage(_DvdRipPage):
    def __init__(self, core, win):
        super().__init__(core, win)
        old = self.bitrate
        box = old.parentWidget()
        if box is not None and box.layout() is not None:
            new = BitrateBox()
            box.layout().replaceWidget(old, new)
            old.deleteLater()
            self.bitrate = new

    def pick_drive(self):
        self.toast(tr('Hledám DVD…'), "info")
        run_async(find_dvd_sources, on_done=self._drive_found,
                  on_error=lambda m: self.toast(tr('Mechaniku se nepodařilo načíst: {m}').format(m=m), "danger"))

    def _drive_found(self, res):
        found, ds = res
        if not found:
            if ds:
                self.toast(tr('Mechanika je nalezena, ale není v ní čitelné DVD. Vložte disk a zkuste to znovu.'), "warn")
            else:
                self.toast(tr('Nebyla nalezena žádná optická mechanika ani připojené DVD.'), "warn")
            return
        if len(found) == 1:
            choice = found[0][1]
        else:
            labels = [x[0] for x in found]
            lab, ok = QInputDialog.getItem(self, tr('Vybrat DVD'), tr('Zdroj:'), labels, 0, False)
            if not ok:
                return
            choice = found[labels.index(lab)][1]
        self.source.setText(choice)
        self.scan()
