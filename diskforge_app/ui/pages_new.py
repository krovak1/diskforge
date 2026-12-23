"""Stránka DVD → MP4 (a zpětně kompatibilní export DataPage)."""
import os
import re
import sys

from PyQt6.QtCore import Qt, QStorageInfo
from PyQt6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLineEdit, QSlider,
                             QTableWidgetItem, QWidget)

from .. import drives as drv
from .. import dvdrip, images, tasks, transcode
from ..i18n import tr
from .common import StatusLine, btn, item, pick_folder, table
from .core import run_async
from .pages import field_card, row
from .pages2 import JobPage, PROFILE_NAMES
from .widgets import SettingRow, Toggle, label
from .datapage import DataPage  # noqa: F401  (starší main_window.py ho importuje odtud)


def _has_video_ts(path):
    try:
        return any(n.upper() == "VIDEO_TS" and os.path.isdir(os.path.join(path, n)) for n in os.listdir(path))
    except OSError:
        return False


def find_dvd_sources():
    """[(popisek, zdroj)] – připojená DVD s VIDEO_TS a mechaniky s vloženým médiem."""
    found, seen = [], set()

    def add(label_, src):
        if src and src not in seen:
            seen.add(src)
            found.append((label_, src))
    for v in QStorageInfo.mountedVolumes():
        rp = v.rootPath()
        if v.isValid() and v.isReady() and _has_video_ts(rp):
            add(f"{v.displayName() or v.name() or rp}  ({rp})", rp)
    user = os.environ.get("USER") or os.path.basename(os.path.expanduser("~"))
    for base in (f"/run/media/{user}", "/media/" + user, "/media", "/mnt"):
        try:
            for n in sorted(os.listdir(base)):
                p = os.path.join(base, n)
                if os.path.isdir(p) and _has_video_ts(p):
                    add(f"{n}  ({p})", p)
        except OSError:
            pass
    ds = []
    try:
        ds = drv.list_drives()
    except Exception:  # noqa: BLE001
        pass
    for d in ds:
        if d.get("has_media"):
            mp = d.get("mount") or ""
            if mp and mp in seen:
                continue
            add(f"{d.get('name') or d['dev']} ({d['dev']}) – {d.get('text', '')}", mp if mp and _has_video_ts(mp) else d["dev"])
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
        if self.currentText() == self.itemText(0):
            return 0
        m = re.search(r"(\d+)", self.currentText() or "")
        return int(m.group(1)) if m else 0


class DvdRipPage(JobPage):
    title = tr('DVD → MP4')
    subtitle = tr('Převede DVD, ISO nebo složku VIDEO_TS na MP4, MKV nebo AVI. Nastavte kodek, kvalitu, datový tok i rozlišení.')
    kinds = ("dvdrip",)

    def __init__(self, core, win):
        super().__init__(core, win)
        c = core.c
        self.titles = []
        src = field_card(tr('Zdroj'))
        self.source = QLineEdit()
        self.source.setPlaceholderText(tr('Disk v mechanice, soubor ISO nebo složka VIDEO_TS'))
        src.lay.addWidget(self.source)
        src.lay.addLayout(row(btn(tr('Mechanika'), "disc", None, self.pick_drive),
                              btn("ISO…", "file", None, self.pick_iso),
                              btn(tr('Složka…'), "folder", None, self.pick_dir), None))
        self.scan_btn = btn(tr('Načíst tituly'), "search", "Primary", self.scan)
        src.lay.addLayout(row(self.scan_btn, None))
        self.tbl = table([tr('Převést'), tr('Titul'), tr('Délka'), tr('Velikost')], stretch_col=1)
        self.tbl.setMinimumHeight(170)
        src.lay.addWidget(self.tbl)
        self.warn = StatusLine()
        self.warn.setVisible(False)
        src.lay.addWidget(self.warn)
        self.lay.addWidget(src)

        self.profile = QComboBox()
        for k, t in PROFILE_NAMES.items():
            self.profile.addItem(t, k)
        self.profile.setCurrentIndex(max(0, self.profile.findData(c.get("conv_profile"))))
        self.profile.currentIndexChanged.connect(self.apply_profile)

        self.codec = QComboBox()
        self.codec.addItem(tr('H.264 – nejlepší kompatibilita'), "h264")
        self.codec.addItem("Xvid (MPEG-4 ASP, CPU)", "xvid")
        self.cont = QComboBox()
        self.cont.addItem("MP4", "mp4")
        self.cont.addItem("MKV", "mkv")
        self.cont.addItem("AVI", "avi")
        self.gpu = QComboBox()
        self.gpu.addItem(tr('Automaticky (GPU po ověření, jinak procesor)'), "auto")
        for g in transcode.detect_gpus(probe=False):
            self.gpu.addItem(transcode.gpu_label(g), g)
        self.gpu_note = label(tr('GPU se použije jen po úspěšném zkušebním kódování, jinak se převádí na procesoru. Při chybě se převod dokončí na procesoru.'), "Muted", wrap=True)
        self.crf = QSlider(Qt.Orientation.Horizontal)
        self.crf.setRange(14, 38)
        self.crf_lbl = label("", "Muted")
        self.crf.valueChanged.connect(lambda v: self.crf_lbl.setText(f"{v}  " + (tr('(vyšší kvalita)') if v <= 20 else tr('(menší soubor)') if v >= 28 else "")))
        self.preset = QComboBox()
        for p_ in ("veryfast", "faster", "fast", "medium", "slow", "slower"):
            self.preset.addItem(p_, p_)
        self.res = QComboBox()
        self.res.setEditable(True)
        for k, t in (("original", tr('Původní rozlišení')), ("1080p", "1080p"), ("720p", "720p"),
                     ("576p", "576p"), ("480p", "480p"), ("360p", "360p")):
            self.res.addItem(t, k)
        self.bitrate = BitrateBox()
        self.deint = QComboBox()
        for k, t in (("auto", tr('Automaticky (jen prokládané snímky)')), ("all", tr('Vždy')), ("off", tr('Vypnuto'))):
            self.deint.addItem(t, k)
        self.audio_m = QComboBox()
        self.audio_m.addItem(tr('AAC stereo 192 kb/s'), "aac")
        self.audio_m.addItem(tr('Beze změny (jen MKV)'), "copy")
        self.audio_m.addItem(tr('Bez zvuku'), "none")
        self.t_all_audio = Toggle(False)
        self.t_subs = Toggle(False)
        for lab_, w in ((tr('Profil'), self.profile), (tr('Kodek'), self.codec), (tr('Kontejner'), self.cont), (tr('Kodér'), self.gpu)):
            self.field(lab_, w)
        self.side_lay.addWidget(self.gpu_note)
        crf_row = QWidget()
        crl = QHBoxLayout(crf_row)
        crl.setContentsMargins(0, 0, 0, 0)
        crl.addWidget(self.crf, 1)
        crl.addWidget(self.crf_lbl)
        self.field(tr('Kvalita (CRF)'), crf_row)
        self.field(tr('Datový tok videa'), self.bitrate)
        for lab_, w in ((tr('Rychlost kódování'), self.preset), (tr('Rozlišení'), self.res), (tr('Odstranění prokládání'), self.deint),
                        (tr('Zvuk'), self.audio_m)):
            self.field(lab_, w)
        self.side_lay.addWidget(SettingRow(tr('Všechny zvukové stopy'), tr('Jinak se převede jen první (obvykle původní jazyk nebo dabing).'), self.t_all_audio))
        self.side_lay.addWidget(SettingRow(tr('Titulky'), tr('Jen u MKV a jen textové; obrázkové titulky z DVD se do MP4 přenést nedají.'), self.t_subs))
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr('Název souboru (nechte prázdné pro název disku)'))
        self.outdir = QLineEdit(c.get("conv_out_dir") or os.path.join(os.path.expanduser("~"), "Videos" if sys.platform == "win32" else "Videa"))
        self.field(tr('Název'), self.name)
        out_row = QWidget()
        orl = QHBoxLayout(out_row)
        orl.setContentsMargins(0, 0, 0, 0)
        orl.addWidget(self.outdir, 1)
        orl.addWidget(btn("", "folder", None, self.browse))
        self.field(tr('Složka'), out_row)
        self.go = btn(tr('Převést na video'), "film", "Primary", self.start)
        self.make_job_bar(self.go)
        self._applying = False
        self.apply_profile()
        for w in (self.codec, self.cont, self.preset, self.res):
            w.currentIndexChanged.connect(self._to_custom)
        self.crf.valueChanged.connect(self._to_custom)
        self.res.editTextChanged.connect(self._to_custom)

    def _to_custom(self, *_):
        """Ruční změna parametrů přepne profil na „Vlastní nastavení“."""
        if self._applying or self.profile.currentData() == "custom":
            return
        i = self.profile.findData("custom")
        if i >= 0:
            self.profile.blockSignals(True)
            self.profile.setCurrentIndex(i)
            self.profile.blockSignals(False)

    def pick_drive(self):
        self.warn.setVisible(True)
        self.warn.set("info", tr('Hledám DVD…'))
        run_async(find_dvd_sources, on_done=self._drive_found,
                  on_error=lambda m: self.warn.set("error", tr('Mechaniku se nepodařilo načíst: {m}').format(m=m)))

    def _drive_found(self, res):
        found, ds = res
        if not found:
            self.warn.set("warn", tr('Automaticky se DVD nenašlo. Vyberte složku disku (obsahuje VIDEO_TS), např. /run/media/…'))
            user = os.environ.get("USER") or ""
            start = f"/run/media/{user}" if os.path.isdir(f"/run/media/{user}") else os.path.expanduser("~")
            p = pick_folder(self, start)
            if p:
                self.source.setText(p)
                self.scan()
            return
        if len(found) == 1:
            choice = found[0][1]
        else:
            labels = [x[0] for x in found]
            lab, ok = QInputDialog.getItem(self, tr('Vybrat DVD'), tr('Zdroj:'), labels, 0, False)
            if not ok:
                self.warn.setVisible(False)
                return
            choice = found[labels.index(lab)][1]
        self.warn.setVisible(False)
        self.source.setText(choice)
        self.scan()

    def pick_iso(self):
        f, _ = QFileDialog.getOpenFileName(self, tr('Vyberte ISO'), self.core.c.get("image_dir"), "ISO (*.iso);;" + tr('Všechny soubory') + " (*)")
        if f:
            self.source.setText(f)

    def pick_dir(self):
        p = pick_folder(self)
        if p:
            self.source.setText(p)

    def browse(self):
        p = pick_folder(self, self.outdir.text())
        if p:
            self.outdir.setText(p)

    def apply_profile(self, *_):
        p = self.profile.currentData()
        d = transcode.PROFILES.get(p)
        if not d:
            return
        self._applying = True
        self.codec.setCurrentIndex(max(0, self.codec.findData(d["codec"])))
        self.cont.setCurrentIndex(max(0, self.cont.findData(d["container"])))
        self.crf.setValue(d["crf"])
        self.preset.setCurrentIndex(max(0, self.preset.findData(d["preset"])))
        self.res.setCurrentIndex(max(0, self.res.findData(d["resolution"])))
        self._applying = False

    def scan(self):
        src = self.source.text().strip()
        if not src:
            self.toast(tr('Zadejte DVD, ISO nebo složku VIDEO_TS.'), "warn")
            return
        self.scan_btn.setEnabled(False)
        self.warn.setVisible(False)

        def done(ts):
            self.scan_btn.setEnabled(True)
            self.titles = ts
            self._scanned = src
            self.tbl.setRowCount(len(ts))
            for r, t in enumerate(ts):
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(Qt.CheckState.Checked)
                self.tbl.setItem(r, 0, chk)
                name = tr('Titul VTS {n}').format(n=t["vts"])
                if r == 0 and len(ts) > 1:          # tituly jsou seřazené od nejdelšího
                    name += "  ·  " + tr('hlavní film')
                self.tbl.setItem(r, 1, item(name))
                self.tbl.setItem(r, 2, item(dvdrip.fmt_duration(t["duration"])))
                self.tbl.setItem(r, 3, item(images.human_size(t["bytes"])))
                self.tbl.setRowHeight(r, 38)
            enc = [t for t in ts if t.get("encrypted")]
            if enc:
                self.warn.setVisible(True)
                self.warn.set("error", tr('Obsah disku nelze spolehlivě přečíst (pravděpodobně ochrana proti kopírování CSS nebo chyba čtení). DiskForge ochranu neobchází; převod by vytvořil poškozené video.'))
            elif not ts:
                self.toast(tr('Na disku nebyly nalezeny tituly.'), "warn")

        def fail(msg):
            self.scan_btn.setEnabled(True)
            self.warn.setVisible(True)
            self.warn.set("error", msg)
        run_async(dvdrip.scan, src, on_done=done, on_error=fail)

    def _selected(self):
        out = []
        for r in range(self.tbl.rowCount()):
            it = self.tbl.item(r, 0)
            if it and it.checkState() == Qt.CheckState.Checked:
                out.append(self.titles[r]["vts"])
        return out

    def _resolution(self):
        """Vybraná položka, nebo ručně napsaná výška (editovatelné pole nechává starou položku jako aktuální)."""
        t = self.res.currentText().strip()
        if self.res.currentIndex() >= 0 and t == self.res.itemText(self.res.currentIndex()):
            return self.res.currentData()
        return t or "original"

    def _settings(self):
        return {"codec": self.codec.currentData(), "container": self.cont.currentData(), "crf": self.crf.value(),
                "preset": self.preset.currentData(), "resolution": self._resolution(),
                "bitrate": self.bitrate.value(), "deinterlace": self.deint.currentData(),
                "audio": self.audio_m.currentData(), "audio_all": self.t_all_audio.isChecked(),
                "subs": self.t_subs.isChecked(), "audio_br": "192k"}

    def start(self):
        src = self.source.text().strip()
        vts = self._selected()
        outdir = self.outdir.text().strip()
        if not src or not vts or getattr(self, "_scanned", None) != src:
            self.toast(tr('Načtěte tituly a vyberte aspoň jeden k převodu.'), "warn")
            return
        if not outdir:
            self.toast(tr('Vyberte složku, kam se video uloží.'), "warn")
            return
        bad = [t for t in self.titles if t["vts"] in vts and t.get("encrypted")]
        if bad:
            self.warn.setVisible(True)
            self.warn.set("error", tr('Vybraný titul nelze spolehlivě přečíst (chráněný disk nebo chyba čtení). Převod by vytvořil poškozené video.'))
            return
        os.makedirs(outdir, exist_ok=True)
        self.core.c.set("conv_profile", self.profile.currentData())
        self.core.c.set("conv_out_dir", outdir)
        self.core.start_job("dvdrip", tr('DVD → video'), tasks.task_dvd_to_video, src, outdir, vts,
                            self._settings(), self.gpu.currentData(), self.name.text().strip(), view=self.jv)

    def on_busy(self, busy):
        super().on_busy(busy)
        self.scan_btn.setEnabled(not busy)
        if not busy:
            self.open_btn.setVisible(bool(self._folder))
