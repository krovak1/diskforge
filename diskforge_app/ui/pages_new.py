"""Nové stránky: datový disk ve stylu K3b a DVD → MP4 s podrobným nastavením komprese."""
import os
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFileSystemModel, QHBoxLayout,
                             QHeaderView, QLineEdit, QSlider, QSpinBox, QTableWidgetItem, QTreeView,
                             QTreeWidget, QTreeWidgetItem, QWidget)

from .. import burner, dvdrip, images, mkiso, tasks, transcode
from ..i18n import tr
from .common import DriveCombo, StatusLine, btn, item, pick_folder, table
from .core import run_async
from .dialogs import confirm
from .pages import field_card, row
from .pages2 import JobPage, PROFILE_NAMES, speed_combo
from .widgets import SettingRow, Toggle, label


def _size_text(n):
    return images.human_size(n)


class DataPage(JobPage):
    """Datový disk: nahoře strom obsahu disku, dole správce souborů z počítače (styl K3b)."""
    title = tr('Datový disk')
    subtitle = tr('Sestavte obsah disku jako v K3b: nahoře vidíte strukturu disku, dole vybíráte soubory z počítače.')
    kinds = ("data",)

    def __init__(self, core, win):
        super().__init__(core, win)
        self.roots = []
        self._nodes = 0
        top = field_card(tr('Struktura disku'))
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.summary = label(tr('Disk je zatím prázdný.'), "Muted")
        bar.addWidget(self.summary, 1)
        bar.addWidget(btn(tr('Odebrat vybrané'), "trash", None, self.remove_selected))
        bar.addWidget(btn(tr('Vyčistit'), "x", None, self.clear))
        top.lay.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr('Název'), tr('Velikost'), tr('Typ')])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setMinimumHeight(235)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        top.lay.addWidget(self.tree)
        self.lay.addWidget(top)

        bottom = field_card(tr('Souborový systém počítače'))
        nav = QHBoxLayout()
        nav.setSpacing(8)
        self.path = QLineEdit(os.path.expanduser("~"))
        self.path.returnPressed.connect(self._go_path)
        nav.addWidget(self.path, 1)
        nav.addWidget(btn(tr('Domů'), "home", None, self._go_home))
        bottom.lay.addLayout(nav)
        self.model = QFileSystemModel(self)
        self.model.setRootPath(os.path.expanduser("~"))
        self.fs = QTreeView()
        self.fs.setModel(self.model)
        self.fs.setRootIndex(self.model.index(os.path.expanduser("~")))
        self.fs.setAlternatingRowColors(True)
        self.fs.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.fs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fs.setMinimumHeight(210)
        self.fs.doubleClicked.connect(self._double_click)
        bottom.lay.addWidget(self.fs)
        add = QHBoxLayout()
        add.setSpacing(8)
        add.addWidget(btn(tr('Přidat vybrané na disk'), "plus", "Primary", self.add_selected))
        add.addWidget(btn(tr('Přidat složku…'), "folder", None, self.add_folder))
        add.addStretch()
        bottom.lay.addLayout(add)
        self.lay.addWidget(bottom)

        self.status = StatusLine()
        self.lay.addWidget(self.status)
        self.label = QLineEdit("DATA")
        self.label.setPlaceholderText(tr('Popisek disku'))
        self.field(tr('Popisek'), self.label)
        self.drive = DriveCombo(writers_only=True)
        self.drive.currentIndexChanged.connect(self.recalc)
        self.field(tr('Vypalovačka'), self.drive)
        self.speed = speed_combo(core)
        self.field(tr('Rychlost'), self.speed)
        self.t_verify = Toggle(core.c.get("burn_verify"))
        self.t_eject = Toggle(core.c.get("burn_eject"))
        self.side_lay.addWidget(SettingRow(tr('Ověřit po vypálení'), tr('Porovná disk s obrazem bajt po bajtu.'), self.t_verify))
        self.side_lay.addWidget(SettingRow(tr('Vysunout po dokončení'), "", self.t_eject))
        self.go = btn(tr('Vypálit disk'), "burn", "Primary", self.start)
        self.save = btn(tr('Uložit jako ISO…'), "disc", None, self.save_iso)
        self.make_job_bar(self.go, self.save)
        self.size = 0
        core.drives_changed.connect(self.drive.set_drives)
        self.drive.set_drives(core.drives)
        self.recalc()

    def _go_home(self):
        self.path.setText(os.path.expanduser("~"))
        self._go_path()

    def _go_path(self):
        p = self.path.text().strip()
        if os.path.isdir(p):
            self.fs.setRootIndex(self.model.index(p))

    def _double_click(self, idx):
        p = self.model.filePath(idx)
        if os.path.isfile(p):
            self.add_paths([p])
        elif os.path.isdir(p):
            self.path.setText(p)
            self.fs.setRootIndex(idx)

    def _selected_fs(self):
        sm = self.fs.selectionModel()
        return [self.model.filePath(i) for i in sm.selectedRows(0)] if sm else []

    def add_selected(self):
        self.add_paths(self._selected_fs())

    def add_folder(self):
        p = pick_folder(self, self.path.text())
        if p:
            self.add_paths([p])

    def add_paths(self, paths):
        have = set(self.roots)
        for p in paths:
            p = os.path.abspath(p)
            if p not in have and os.path.exists(p):
                self.roots.append(p)
                have.add(p)
        self.refresh_tree()
        self.recalc()

    def remove_selected(self):
        gone = set()
        for it in self.tree.selectedItems():
            p = it.data(0, Qt.ItemDataRole.UserRole)
            if p in self.roots:
                gone.add(p)
        if gone:
            self.roots = [p for p in self.roots if p not in gone]
            self.refresh_tree()
            self.recalc()

    def clear(self):
        self.roots = []
        self.refresh_tree()
        self.recalc()

    def refresh_tree(self):
        self.tree.clear()
        self._nodes = 0
        for p in self.roots:
            it = QTreeWidgetItem([os.path.basename(p.rstrip(os.sep)) or p, "", tr('Složka') if os.path.isdir(p) else tr('Soubor')])
            it.setData(0, Qt.ItemDataRole.UserRole, p)
            it.setToolTip(0, p)
            self.tree.addTopLevelItem(it)
            if os.path.isdir(p):
                self._fill(it, p, 0)
            else:
                try:
                    it.setText(1, _size_text(os.path.getsize(p)))
                except OSError:
                    pass
        self.tree.expandToDepth(1)

    def _fill(self, parent, path, depth):
        if depth > 6 or self._nodes > 900:
            return
        try:
            entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            return
        for e in entries:
            if e.name.startswith('.'):
                continue
            self._nodes += 1
            child = QTreeWidgetItem([e.name, "", tr('Složka') if e.is_dir() else tr('Soubor')])
            child.setToolTip(0, e.path)
            parent.addChild(child)
            if e.is_dir():
                self._fill(child, e.path, depth + 1)
            else:
                try:
                    child.setText(1, _size_text(e.stat().st_size))
                except OSError:
                    pass
            if self._nodes > 900:
                parent.addChild(QTreeWidgetItem(["…", "", tr('Další položky skryty')]))
                return

    def recalc(self, *_):
        items = list(self.roots)
        gen = self._gen = getattr(self, "_gen", 0) + 1

        def done(n):
            if gen != self._gen:
                return
            self.size = n
            self.summary.setText(tr('Celkem {size} · {n} položek').format(size=_size_text(n), n=len(items)) if items
                                 else tr('Disk je zatím prázdný. Přidejte soubory ze spodního panelu.'))
            lvl, text = burner.check_media(self.drive.current_drive(), int(n * 1.03) + 1048576) if items else ("info", tr('Přidejte soubory nebo složky.'))
            self.status.set(lvl if lvl != "info" else "info", text)
            self.go.setEnabled(bool(items) and lvl == "ok" and not self.core.busy())
            self.save.setEnabled(bool(items) and not self.core.busy())
        if items:
            run_async(mkiso.items_size, items, on_done=done)
        else:
            done(0)

    def on_busy(self, busy):
        super().on_busy(busy)
        if not busy:
            self.recalc()

    def start(self):
        d = self.drive.current_drive()
        items = list(self.roots)
        if not d or not items:
            return
        if not confirm(self, tr('Vypálit disk?'), tr('Vybrané soubory se zapíšou na disk v mechanice {dev}. Zápis nelze vrátit zpět.').format(dev=d["dev"]), tr('Vypálit')):
            return
        self.core.c.set("burn_verify", self.t_verify.isChecked())
        self.core.c.set("burn_eject", self.t_eject.isChecked())
        self.core.start_job("data", tr('Datový disk'), tasks.task_data, items, self.label.text() or "DATA", d["dev"],
                            self.speed.currentData(), "sao", self.t_verify.isChecked(), self.t_eject.isChecked(), False, "",
                            view=self.jv)

    def save_iso(self):
        items = list(self.roots)
        if not items:
            return
        f, _ = QFileDialog.getSaveFileName(self, tr('Uložit jako ISO'), os.path.join(self.core.c.get("image_dir"), (self.label.text() or "data") + ".iso"), "ISO (*.iso)")
        if f:
            self.core.start_job("iso", tr('Datový disk → ISO'), tasks.task_data, items, self.label.text() or "DATA", "", "auto", "sao",
                                False, False, False, f, view=self.jv)


class DvdRipPage(JobPage):
    title = tr('DVD → MP4')
    subtitle = tr('Převede DVD, ISO nebo složku VIDEO_TS na MP4/MKV. Nastavte kodek, kvalitu, datový tok i rozlišení.')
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
        self.codec.addItem("H.265 / HEVC – menší soubory", "h265")
        self.codec.addItem(tr('H.264 – nejlepší kompatibilita'), "h264")
        self.cont = QComboBox()
        self.cont.addItem("MP4", "mp4")
        self.cont.addItem("MKV", "mkv")
        self.gpu = QComboBox()
        self.gpu.addItem(tr('Automaticky (nejrychlejší dostupný)'), "auto")
        for g in transcode.detect_gpus(probe=False):
            self.gpu.addItem(transcode.gpu_label(g), g)
        self.gpu_note = label(tr('Kodér lze změnit; při chybě GPU se převod automaticky dokončí na CPU.'), "Muted", wrap=True)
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
        self.bitrate = QSpinBox()
        self.bitrate.setRange(0, 50000)
        self.bitrate.setSingleStep(250)
        self.bitrate.setSuffix(" kb/s")
        self.bitrate.setSpecialValueText(tr('Podle kvality (CRF)'))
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
        self.apply_profile()

    def pick_drive(self):
        self.source.setText("")
        self.toast(tr('Vyberte mechaniku s vloženým DVD v seznamu zařízení.'), "info")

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
        self.codec.setCurrentIndex(max(0, self.codec.findData(d["codec"])))
        self.cont.setCurrentIndex(max(0, self.cont.findData(d["container"])))
        self.crf.setValue(d["crf"])
        self.preset.setCurrentIndex(max(0, self.preset.findData(d["preset"])))
        self.res.setCurrentIndex(max(0, self.res.findData(d["resolution"])))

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
            self.tbl.setRowCount(len(ts))
            for r, t in enumerate(ts):
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(Qt.CheckState.Checked)
                self.tbl.setItem(r, 0, chk)
                self.tbl.setItem(r, 1, item(tr('Titul VTS {n}').format(n=t["vts"])))
                self.tbl.setItem(r, 2, item(f"{int(t['duration'] // 60)} min"))
                self.tbl.setItem(r, 3, item(_size_text(t["bytes"])))
                self.tbl.setRowHeight(r, 38)
            enc = [t for t in ts if t.get("encrypted")]
            if enc:
                self.warn.setVisible(True)
                self.warn.set("error", tr('Disk je chráněný CSS. DiskForge ochranu neobchází, převod nebude fungovat.'))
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

    def _settings(self):
        return {"codec": self.codec.currentData(), "container": self.cont.currentData(), "crf": self.crf.value(),
                "preset": self.preset.currentData(), "resolution": self.res.currentData() or self.res.currentText().strip(),
                "bitrate": self.bitrate.value(), "deinterlace": self.deint.currentData(),
                "audio": self.audio_m.currentData(), "audio_all": self.t_all_audio.isChecked(),
                "subs": self.t_subs.isChecked(), "audio_br": "192k"}

    def start(self):
        src = self.source.text().strip()
        vts = self._selected()
        outdir = self.outdir.text().strip()
        if not src or not vts:
            self.toast(tr('Načtěte tituly a vyberte aspoň jeden k převodu.'), "warn")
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
