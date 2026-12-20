"""Stránky aplikace."""
import os
import shutil
import sys
import time

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import burner, drives as drv, images, mkiso, tasks
from ..config import APP_NAME, DEFAULT_IMAGE_DIR, VERSION, cfg
from ..i18n import tr
from .common import DriveCombo, JobView, Page, StatusLine, btn, item, pick_folder, table
from .core import run_async
from .dialogs import confirm, info
from .theme import THEME_NAMES, T, icon, pixmap, qc
from .widgets import Card, DiscWidget, DropZone, SettingRow, StatCard, Tile, Toggle, label

IMG_FILTER = None


def img_filter():
    return tr('Obrazy disků') + " (*.iso *.img *.bin *.cue *.mdf *.nrg *.toast *.dmg);;" + tr('Všechny soubory') + " (*)"


def open_path(p):
    if p and os.path.exists(p):
        QDesktopServices.openUrl(QUrl.fromLocalFile(p))


def row(*widgets, stretch=None):
    h = QHBoxLayout()
    h.setSpacing(10)
    for i, w in enumerate(widgets):
        if w is None:
            h.addStretch()
        else:
            h.addWidget(w, 1 if stretch == i else 0)
    return h


def field_card(title):
    c = Card()
    c.lay.addWidget(label(title, "H2"))
    return c


# =============================================================== Přehled
class OverviewPage(Page):
    def __init__(self, core, win):
        super().__init__(core, win)
        hero = QFrame()
        hero.setObjectName("Hero")
        hero.setStyleSheet(f"#Hero{{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {T['surface']},stop:1 {T['surface2']});}}")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(30, 26, 30, 26)
        hl.setSpacing(28)
        self.disc = DiscWidget(150)
        hl.addWidget(self.disc)
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addStretch()
        self.h_title = label(tr('Vše je připraveno'), "H1")
        self.h_sub = label("", "Muted", wrap=True)
        col.addWidget(self.h_title)
        col.addWidget(self.h_sub)
        col.addSpacing(8)
        bl = QHBoxLayout()
        bl.setSpacing(10)
        bl.addWidget(btn(tr('Připojit obraz'), "disc", "Primary", self.pick_mount))
        bl.addWidget(btn(tr('Vypálit obraz'), "burn", None, lambda: core.navigate.emit("burn")))
        bl.addStretch()
        col.addLayout(bl)
        col.addStretch()
        hl.addLayout(col, 1)
        self.lay.addWidget(hero)

        self.s_mount = StatCard("disc", tr('Virtuální disky'))
        self.s_drive = StatCard("burn", tr('Optická mechanika'))
        self.s_lib = StatCard("library", tr('Katalog obrazů'))
        self.s_mount.clicked.connect(lambda: core.navigate.emit("disc"))
        self.s_drive.clicked.connect(lambda: core.navigate.emit("download"))
        self.s_lib.clicked.connect(lambda: core.navigate.emit("library"))
        g = QHBoxLayout()
        g.setSpacing(14)
        for s in (self.s_mount, self.s_drive, self.s_lib):
            g.addWidget(s)
        self.lay.addLayout(g)

        self.lay.addWidget(label(tr('Co chcete udělat?'), "H2"))
        grid = QGridLayout()
        grid.setSpacing(14)
        tiles = [
            ("disc", tr('Připojit obraz'), tr('ISO, IMG, BIN/CUE, MDF, NRG se zobrazí jako disk v mechanice.'), "info", "disc"),
            ("download", tr('Vytvořit obraz z disku'), tr('Přečte CD/DVD/BD do ISO nebo BIN/CUE.'), "ok", "download"),
            ("burn", tr('Vypálit obraz'), tr('Zapíše ISO nebo BIN/CUE na prázdný disk.'), "warn", "burn"),
            ("copy", tr('Kopírovat disk'), tr('Zkopíruje disk na jiný – s ověřením.'), "accent", "copy"),
        ]
        for i, (ic, t, d, ck, tgt) in enumerate(tiles):
            tile = Tile(ic, t, d, ck)
            tile.clicked.connect(lambda tgt=tgt: core.navigate.emit(tgt))
            grid.addWidget(tile, 0, i)
        self.lay.addLayout(grid)
        self.lay.addStretch()
        for sig in (core.mounts_changed, core.drives_changed, core.catalog_changed, core.busy_changed):
            sig.connect(self.refresh)
        self.refresh()

    def pick_mount(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr('Vyberte obraz disku'), self.core.c.get("image_dir"), img_filter())
        self.core.mount_images(files)

    def on_show(self):
        self.refresh()

    def refresh(self, *_):
        c = self.core
        n = len(c.mounts)
        self.s_mount.set(str(n), tr('Připojeno k otevření v souborech.') if n else tr('Žádný obraz není připojen.'), "ok" if n else "off")
        if not c.drives:
            self.s_drive.set(tr('Žádná'), tr('Mechanika nebyla nalezena (virtuální disky fungují i tak).'), "off")
        else:
            d = c.drives[0]
            self.s_drive.set(d["name"], d["text"], "ok" if d["has_media"] else "info")
        self.s_lib.set(str(len(c.catalog.all())), tr('Uložených obrazů.'), "info")
        if c.busy():
            self.disc.set_state("busy", True)
            self.h_title.setText(tr('Probíhá úloha'))
            self.h_sub.setText(c.job.title)
        else:
            self.disc.set_state("ok" if not n else "done", False)
            self.h_title.setText(tr('Vše je připraveno'))
            self.h_sub.setText(tr('Připojených obrazů: {n}.').format(n=n) + " " +
                               (tr('Mechanik: {m}.').format(m=len(c.drives))))


# =============================================================== Virtuální disky
class MountsPage(Page):
    title = tr('Virtuální disky')
    subtitle = tr('Připojte obraz disku jako by byl vložen v mechanice – bez práv správce.')

    def __init__(self, core, win):
        super().__init__(core, win)
        self.drop = DropZone(tr('Přetáhněte sem obraz disku'), tr('ISO · IMG · BIN/CUE · MDF · NRG'), "disc")
        self.drop.dropped.connect(core.mount_images)
        self.lay.addWidget(self.drop)
        self.lay.addLayout(row(btn(tr('Vybrat obraz…'), "folder", "Primary", self.pick), None,
                               btn(tr('Odpojit vše'), "eject", None, self.unmount_all)))
        self.lay.addWidget(label(tr('Připojené obrazy'), "H2"))
        self.tbl = table([tr('Obraz'), tr('Složka disku'), "", ""])
        self.tbl.setMinimumHeight(220)
        self.lay.addWidget(self.tbl)
        self.empty = label(tr('Zatím není připojen žádný obraz.'), "Muted")
        self.lay.addWidget(self.empty)
        self.lay.addStretch()
        core.mounts_changed.connect(self.fill)
        self.fill(core.mounts)

    def pick(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr('Vyberte obraz disku'), self.core.c.get("image_dir"), img_filter())
        self.core.mount_images(files)

    def unmount_all(self):
        if self.core.mounts:
            self.core.unmount_all()

    def fill(self, lst):
        self.tbl.setRowCount(len(lst))
        self.empty.setVisible(not lst)
        self.tbl.setVisible(bool(lst))
        for r, m in enumerate(lst):
            self.tbl.setItem(r, 0, item(os.path.basename(m["image"]) or m["dev"], tip=m["image"]))
            self.tbl.setItem(r, 1, item(m["mount"]))
            b1 = btn(tr('Otevřít'), "folder", None, lambda _=False, p=m["mount"]: open_path(p))
            b2 = btn(tr('Odpojit'), "eject", None, lambda _=False, mm=m: self.core.unmount(mm))
            self.tbl.setCellWidget(r, 2, b1)
            self.tbl.setCellWidget(r, 3, b2)
            self.tbl.setRowHeight(r, 46)


# =============================================================== Vytvořit obraz
class RipPage(Page):
    title = tr('Vytvořit obraz z disku')
    subtitle = tr('Přečte CD, DVD nebo Blu-ray do souboru ISO (data) nebo BIN/CUE (audio a smíšené disky).')
    side = True

    def __init__(self, core, win):
        super().__init__(core, win)
        self.status = StatusLine()
        self.lay.addWidget(self.status)
        self.drive = DriveCombo()
        self.drive.currentIndexChanged.connect(self.update_status)
        self.field(tr('Zdroj'), self.drive)
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr('Název souboru (nechte prázdné pro název disku)'))
        self.outdir = QLineEdit(core.c.get("image_dir"))
        self.field(tr('Název'), self.name)
        out_row = QWidget()
        orl = QHBoxLayout(out_row)
        orl.setContentsMargins(0, 0, 0, 0)
        orl.addWidget(self.outdir, 1)
        orl.addWidget(btn("", "folder", None, self.browse))
        self.field(tr('Složka'), out_row)
        self.fmt = QComboBox()
        for k, t in (("auto", tr('Automaticky')), ("iso", "ISO"), ("bincue", "BIN/CUE")):
            self.fmt.addItem(t, k)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(core.c.get("rip_format"))))
        self.field(tr('Formát'), self.fmt)
        self.t_skip = Toggle(core.c.get("rip_skip_errors"))
        self.t_trim = Toggle(core.c.get("rip_trim"))
        self.t_hash = Toggle(core.c.get("rip_checksum"))
        self.side_lay.addWidget(SettingRow(tr('Přeskočit nečitelné sektory'), tr('Poškozené místo se doplní nulami a čtení pokračuje.'), self.t_skip))
        self.side_lay.addWidget(SettingRow(tr('Oříznout na velikost disku'), tr('Odstraní přebytečné nuly na konci obrazu.'), self.t_trim))
        self.side_lay.addWidget(SettingRow(tr('Spočítat kontrolní součet'), tr('SHA-256 se uloží do katalogu.'), self.t_hash))

        self.go = btn(tr('Vytvořit obraz'), "download", "Primary", self.start)
        self.stop = btn(tr('Zrušit'), "x", "Danger", core.cancel_job)
        self.stop.setVisible(False)
        self.side_lay.addStretch()
        self.side_lay.addWidget(self.go)
        self.side_lay.addWidget(self.stop)
        self.jv = JobView()
        self.lay.addWidget(self.jv)
        self.lay.addStretch()
        core.drives_changed.connect(self.drive.set_drives)
        self.drive.set_drives(core.drives)

    def browse(self):
        p = pick_folder(self, self.outdir.text())
        if p:
            self.outdir.setText(p)

    def update_status(self, *_):
        d = self.drive.current_drive()
        if not d:
            self.status.set("error", tr('Nenalezena žádná optická mechanika.'))
        elif not d["has_media"]:
            self.status.set("warn", tr('V mechanice není disk. Vložte disk, který chcete přečíst.'))
        else:
            self.status.set("ok", d["text"])
        self.go.setEnabled(bool(d and d["has_media"]) and not self.core.busy())

    def on_busy(self, busy):
        self.stop.setVisible(busy and self.core.job is not None and self.core.job.kind == "rip")
        self.update_status()

    def start(self):
        d = self.drive.current_drive()
        if not d or not d["has_media"]:
            self.toast(tr('Vložte disk do mechaniky.'), "warn")
            return
        for k, w in (("rip_skip_errors", self.t_skip), ("rip_trim", self.t_trim), ("rip_checksum", self.t_hash)):
            self.core.c.set(k, w.isChecked())
        self.core.c.set("rip_format", self.fmt.currentData())
        outdir = self.outdir.text().strip() or DEFAULT_IMAGE_DIR
        self.core.start_job("rip", tr('Čtení disku {dev}').format(dev=d["dev"]), tasks.task_rip, d["dev"], outdir,
                            self.name.text().strip(), self.fmt.currentData(), self.t_skip.isChecked(),
                            self.t_trim.isChecked(), self.t_hash.isChecked(), view=self.jv)


# =============================================================== Vypálit
class BurnPage(Page):
    title = tr('Vypálit obraz')
    subtitle = tr('Zapíše ISO nebo BIN/CUE na prázdný disk a ověří výsledek.')
    side = True

    def __init__(self, core, win):
        super().__init__(core, win)
        c = field_card(tr('Obraz'))
        self.drop = DropZone(tr('Přetáhněte sem obraz k vypálení'), tr('ISO · IMG · BIN/CUE · MDF · NRG'), "burn")
        self.drop.dropped.connect(lambda ps: self.set_image(ps[0]))
        c.lay.addWidget(self.drop)
        self.path = QLineEdit()
        self.path.setPlaceholderText(tr('Cesta k obrazu'))
        self.path.textChanged.connect(self.update_status)
        c.lay.addLayout(row(self.path, btn(tr('Vybrat…'), "folder", None, self.browse), stretch=0))
        self.img_info = label("", "Muted", wrap=True)
        c.lay.addWidget(self.img_info)
        self.lay.addWidget(c)
        self.status = StatusLine()
        self.lay.addWidget(self.status)

        self.drive = DriveCombo(writers_only=True)
        self.drive.currentIndexChanged.connect(self.update_status)
        self.field(tr('Vypalovačka'), self.drive)
        self.speed = QComboBox()
        self.speed.addItem(tr('Nejvyšší možná'), "auto")
        for s in (2, 4, 8, 16, 24, 32, 48):
            self.speed.addItem(f"{s}×", str(s))
        self.speed.setCurrentIndex(max(0, self.speed.findData(str(core.c.get("burn_speed")))))
        self.mode = QComboBox()
        self.mode.addItem(tr('Disc-at-once (doporučeno)'), "sao")
        self.mode.addItem(tr('Track-at-once'), "tao")
        self.mode.setCurrentIndex(max(0, self.mode.findData(core.c.get("burn_mode"))))
        self.field(tr('Rychlost'), self.speed)
        self.field(tr('Režim'), self.mode)
        self.t_verify = Toggle(core.c.get("burn_verify"))
        self.t_eject = Toggle(core.c.get("burn_eject"))
        self.t_dummy = Toggle(False)
        self.side_lay.addWidget(SettingRow(tr('Ověřit po vypálení'), tr('Porovná disk s obrazem bajt po bajtu.'), self.t_verify))
        self.side_lay.addWidget(SettingRow(tr('Vysunout po dokončení'), "", self.t_eject))
        self.side_lay.addWidget(SettingRow(tr('Zkušební průchod'), tr('Simuluje vypalování bez zápisu (jen kontrola).'), self.t_dummy))

        self.go = btn(tr('Vypálit'), "burn", "Primary", self.start)
        self.stop = btn(tr('Zrušit'), "x", "Danger", core.cancel_job)
        self.stop.setVisible(False)
        self.side_lay.addStretch()
        self.side_lay.addWidget(self.go)
        self.side_lay.addWidget(self.stop)
        self.jv = JobView()
        self.lay.addWidget(self.jv)
        self.lay.addStretch()
        core.drives_changed.connect(self.drive.set_drives)
        self.drive.set_drives(core.drives)

    def set_image(self, p):
        self.path.setText(p)

    def browse(self):
        f, _ = QFileDialog.getOpenFileName(self, tr('Vyberte obraz disku'), self.core.c.get("image_dir"), img_filter())
        if f:
            self.path.setText(f)

    def img_size(self):
        p = self.path.text().strip()
        if not p or not os.path.isfile(p):
            return 0, None
        inf = images.image_info(p)
        return inf["size"], inf

    def update_status(self, *_):
        size, inf = self.img_size()
        if inf:
            self.img_info.setText(f"{inf['kind']} · {images.human_size(size)}" + (f" · {inf['label']}" if inf["label"] else ""))
        else:
            self.img_info.setText(tr('Vyberte soubor obrazu.') if not self.path.text().strip() else tr('Soubor neexistuje.'))
        d = self.drive.current_drive()
        lvl, text = burner.check_media(d, size, bool(inf and inf.get("audio")))
        self.status.set(lvl, text)
        self.go.setEnabled(lvl == "ok" and bool(inf) and not self.core.busy())

    def on_busy(self, busy):
        self.stop.setVisible(busy and self.core.job is not None and self.core.job.kind == "burn")
        self.update_status()

    def start(self):
        size, inf = self.img_size()
        d = self.drive.current_drive()
        if not inf or not d:
            return
        if not confirm(self, tr('Vypálit disk?'),
                       tr('Obraz „{n}“ se zapíše na disk v mechanice {dev}. Zápis nelze vrátit zpět.').format(
                           n=os.path.basename(inf["path"]), dev=d["dev"]), tr('Vypálit')):
            return
        c = self.core.c
        c.set("burn_verify", self.t_verify.isChecked())
        c.set("burn_eject", self.t_eject.isChecked())
        c.set("burn_speed", self.speed.currentData())
        c.set("burn_mode", self.mode.currentData())
        self.core.start_job("burn", tr('Vypalování {n}').format(n=os.path.basename(inf["path"])), tasks.task_burn,
                            inf["path"], d["dev"], self.speed.currentData(), self.mode.currentData(),
                            self.t_verify.isChecked(), self.t_eject.isChecked(), self.t_dummy.isChecked(),
                            view=self.jv)


# =============================================================== Kopie disku
class CopyPage(Page):
    title = tr('Kopírovat disk')
    subtitle = tr('Přečte zdrojový disk, vyzve vás k vložení prázdného a vypálí kopii.')
    side = True

    def __init__(self, core, win):
        super().__init__(core, win)
        self.status = StatusLine()
        self.lay.addWidget(self.status)
        self.hint = label(tr('Máte-li jen jednu mechaniku, aplikace po přečtení disk vysune a vyzve vás k vložení prázdného.'), "Muted", wrap=True)
        self.lay.addWidget(self.hint)
        self.src = DriveCombo()
        self.dst = DriveCombo(writers_only=True)
        self.field(tr('Zdroj (čtený disk)'), self.src)
        self.field(tr('Cíl (vypalovačka)'), self.dst)
        self.t_keep = Toggle(core.c.get("copy_keep_image"))
        self.t_verify = Toggle(True)
        self.side_lay.addWidget(SettingRow(tr('Ponechat také obraz'), tr('Uloží ISO do složky s obrazy.'), self.t_keep))
        self.side_lay.addWidget(SettingRow(tr('Ověřit kopii'), "", self.t_verify))
        self.go = btn(tr('Zkopírovat disk'), "copy", "Primary", self.start)
        self.stop = btn(tr('Zrušit'), "x", "Danger", core.cancel_job)
        self.stop.setVisible(False)
        self.side_lay.addStretch()
        self.side_lay.addWidget(self.go)
        self.side_lay.addWidget(self.stop)
        self.jv = JobView()
        self.lay.addWidget(self.jv)
        self.lay.addStretch()
        core.drives_changed.connect(self.set_drives)
        self.src.currentIndexChanged.connect(self.update_status)
        self.dst.currentIndexChanged.connect(self.update_status)
        self.set_drives(core.drives)

    def set_drives(self, lst):
        self.src.set_drives(lst)
        self.dst.set_drives(lst)
        self.update_status()

    def update_status(self, *_):
        s, d = self.src.current_drive(), self.dst.current_drive()
        if not s:
            self.status.set("error", tr('Nenalezena žádná optická mechanika.'))
        elif not d:
            self.status.set("error", tr('Nenalezena žádná vypalovačka.'))
        elif not s["has_media"]:
            self.status.set("warn", tr('Vložte zdrojový disk.'))
        else:
            self.status.set("ok", s["text"])
        self.go.setEnabled(bool(s and d and s["has_media"]) and not self.core.busy())

    def on_busy(self, busy):
        self.stop.setVisible(busy and self.core.job is not None and self.core.job.kind == "copy")
        self.update_status()

    def start(self):
        s, d = self.src.current_drive(), self.dst.current_drive()
        if not s or not d:
            return
        self.core.c.set("copy_keep_image", self.t_keep.isChecked())
        self.core.start_job("copy", tr('Kopie disku'), tasks.task_copy, s["dev"], d["dev"],
                            self.t_keep.isChecked(), self.core.c.get("image_dir"), self.t_verify.isChecked(),
                            self.core.c.get("burn_speed"), self.core.c.get("burn_mode"), view=self.jv)


# =============================================================== Katalog
class LibraryPage(Page):
    title = tr('Katalog obrazů')
    subtitle = tr('Přehled obrazů disků ve vašich složkách.')

    def __init__(self, core, win):
        super().__init__(core, win)
        self.lay.addLayout(row(btn(tr('Prohledat složky'), "search", "Primary", self.scan),
                               btn(tr('Přidat soubor…'), "plus", None, self.add), None))
        self.tbl = table([tr('Název'), tr('Typ'), tr('Velikost'), tr('Popisek')])
        self.tbl.setMinimumHeight(300)
        self.tbl.itemSelectionChanged.connect(self.sel)
        self.lay.addWidget(self.tbl)
        self.b_mount = btn(tr('Připojit'), "disc", None, self.do_mount)
        self.b_burn = btn(tr('Vypálit'), "burn", None, self.do_burn)
        self.b_sum = btn(tr('Kontrolní součet'), "hash", None, self.do_sum)
        self.b_open = btn(tr('Ukázat ve složce'), "folder", None, self.do_open)
        self.b_del = btn(tr('Odebrat z katalogu'), "trash", None, self.do_remove)
        self.lay.addLayout(row(self.b_mount, self.b_burn, self.b_sum, self.b_open, None, self.b_del))
        self.empty = label(tr('Katalog je prázdný. Klikněte na „Prohledat složky“.'), "Muted")
        self.lay.addWidget(self.empty)
        self.lay.addStretch()
        core.catalog_changed.connect(self.fill)
        self.fill()

    def on_show(self):
        self.fill()

    def fill(self):
        items = sorted(self.core.catalog.all(), key=lambda e: e.get("added", 0), reverse=True)
        self.tbl.setRowCount(len(items))
        self.empty.setVisible(not items)
        for r, e in enumerate(items):
            miss = not os.path.exists(e["path"])
            col = "danger" if miss else None
            self.tbl.setItem(r, 0, item(os.path.basename(e["path"]), data=e["path"], tip=e["path"], color=col))
            self.tbl.setItem(r, 1, item(e.get("kind", "")))
            self.tbl.setItem(r, 2, item(images.human_size(e.get("size", 0))))
            self.tbl.setItem(r, 3, item(e.get("label", "")))
        self.sel()

    def current(self):
        r = self.tbl.currentRow()
        it = self.tbl.item(r, 0) if r >= 0 else None
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def sel(self):
        on = self.current() is not None
        for b in (self.b_mount, self.b_burn, self.b_sum, self.b_open, self.b_del):
            b.setEnabled(on)

    def scan(self):
        self.toast(tr('Hledám obrazy…'), "info")

        def done(n):
            self.core.catalog_changed.emit()
            self.toast(tr('Nalezeno nových obrazů: {n}').format(n=n), "ok")
        run_async(self.core.catalog.scan, [d for d in self.core.c.get("watch_dirs") if os.path.isdir(d)], on_done=done)

    def add(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr('Vyberte obraz disku'), self.core.c.get("image_dir"), img_filter())
        for f in files:
            self.core.catalog.add(f)
        self.fill()

    def do_mount(self):
        self.core.mount_images([self.current()])

    def do_burn(self):
        self.win.pages["burn"].set_image(self.current())
        self.core.navigate.emit("burn")

    def do_sum(self):
        self.win.pages["tools"].set_checksum_file(self.current())
        self.core.navigate.emit("tools")

    def do_open(self):
        open_path(os.path.dirname(self.current()))

    def do_remove(self):
        self.core.catalog.remove(self.current())
        self.fill()


# =============================================================== Nástroje
class ToolsPage(Page):
    title = tr('Nástroje')
    subtitle = tr('ISO ze složky, převod formátů, kontrolní součty a mazání disků.')

    def __init__(self, core, win):
        super().__init__(core, win)
        # ISO ze složky
        c = field_card(tr('ISO ze složky'))
        self.f_dir = QLineEdit()
        self.f_dir.setPlaceholderText(tr('Složka, ze které se vytvoří obraz'))
        self.f_label = QLineEdit()
        self.f_label.setPlaceholderText(tr('Popisek disku'))
        c.lay.addLayout(row(self.f_dir, btn(tr('Vybrat…'), "folder", None, self.pick_dir), stretch=0))
        c.lay.addLayout(row(label(tr('Popisek'), "Muted"), self.f_label, btn(tr('Vytvořit ISO'), "disc", "Primary", self.make_iso), stretch=1))
        self.lay.addWidget(c)
        # Převod
        c = field_card(tr('Převod na ISO'))
        self.c_file = QLineEdit()
        self.c_file.setPlaceholderText(tr('BIN/CUE, MDF nebo NRG soubor'))
        c.lay.addLayout(row(self.c_file, btn(tr('Vybrat…'), "folder", None, self.pick_conv), stretch=0))
        c.lay.addLayout(row(None, btn(tr('Převést'), "convert", "Primary", self.convert)))
        self.lay.addWidget(c)
        # Součet
        c = field_card(tr('Kontrolní součet'))
        self.s_file = QLineEdit()
        self.s_file.setPlaceholderText(tr('Soubor obrazu'))
        self.s_exp = QLineEdit()
        self.s_exp.setPlaceholderText(tr('Očekávaný součet (volitelné)'))
        self.s_algo = QComboBox()
        for a in ("sha256", "sha1", "md5", "sha512"):
            self.s_algo.addItem(a.upper(), a)
        c.lay.addLayout(row(self.s_file, btn(tr('Vybrat…'), "folder", None, self.pick_sum), stretch=0))
        c.lay.addLayout(row(self.s_algo, self.s_exp, btn(tr('Spočítat'), "hash", "Primary", self.checksum), stretch=1))
        self.s_result = QLineEdit()
        self.s_result.setReadOnly(True)
        c.lay.addWidget(self.s_result)
        self.lay.addWidget(c)
        # Mazání
        c = field_card(tr('Vymazat přepisovatelný disk'))
        self.e_drive = DriveCombo(writers_only=True)
        self.e_mode = QComboBox()
        self.e_mode.addItem(tr('Rychlé'), "fast")
        self.e_mode.addItem(tr('Úplné'), "all")
        c.lay.addWidget(self.e_drive)
        c.lay.addLayout(row(self.e_mode, btn(tr('Vymazat'), "erase", "Danger", self.erase), None))
        self.lay.addWidget(c)
        core.drives_changed.connect(self.e_drive.set_drives)
        self.e_drive.set_drives(core.drives)

        self.stop = btn(tr('Zrušit'), "x", "Danger", core.cancel_job)
        self.stop.setVisible(False)
        self.lay.addLayout(row(self.stop, None))
        self.jv = JobView()
        self.lay.addWidget(self.jv)
        self.lay.addStretch()

    def on_busy(self, busy):
        self.stop.setVisible(busy and self.core.job is not None and self.core.job.kind in ("iso", "convert", "checksum", "erase"))

    def set_checksum_file(self, p):
        self.s_file.setText(p)
        self.s_result.clear()

    def pick_dir(self):
        p = pick_folder(self)
        if p:
            self.f_dir.setText(p)
            if not self.f_label.text():
                self.f_label.setText(mkiso.volume_label(os.path.basename(p.rstrip("/"))))

    def pick_conv(self):
        f, _ = QFileDialog.getOpenFileName(self, tr('Vyberte obraz disku'), "", tr('Obrazy') + " (*.cue *.bin *.mdf *.nrg);;" + tr('Všechny soubory') + " (*)")
        if f:
            self.c_file.setText(f)

    def pick_sum(self):
        f, _ = QFileDialog.getOpenFileName(self, tr('Vyberte obraz disku'), self.core.c.get("image_dir"), img_filter())
        if f:
            self.set_checksum_file(f)

    def make_iso(self):
        folder = self.f_dir.text().strip()
        if not os.path.isdir(folder):
            self.toast(tr('Vyberte existující složku.'), "warn")
            return
        base = images.safe_name(os.path.basename(folder.rstrip("/")) or "disk")
        out = images.unique_path(self.core.c.get("image_dir"), base, ".iso")
        self.core.start_job("iso", tr('ISO ze složky {n}').format(n=os.path.basename(folder)), tasks.task_iso,
                            folder, out, mkiso.volume_label(self.f_label.text() or base), view=self.jv)

    def convert(self):
        f = self.c_file.text().strip()
        if not os.path.isfile(f):
            self.toast(tr('Vyberte existující soubor.'), "warn")
            return
        self.core.start_job("convert", tr('Převod {n}').format(n=os.path.basename(f)), tasks.task_convert, f,
                            self.core.c.get("image_dir"), view=self.jv)

    def checksum(self):
        f = self.s_file.text().strip()
        if not os.path.isfile(f):
            self.toast(tr('Vyberte existující soubor.'), "warn")
            return
        self.s_result.clear()
        job = self.core.start_job("checksum", tr('Kontrolní součet {n}').format(n=os.path.basename(f)), tasks.task_checksum,
                                  f, self.s_algo.currentData(), self.s_exp.text(), view=self.jv)
        if job:
            job.done.connect(lambda ok, msg, res: self.s_result.setText((res or {}).get("hash", "")))

    def erase(self):
        d = self.e_drive.current_drive()
        if not d:
            return
        if not confirm(self, tr('Vymazat disk?'), tr('Všechna data na disku v mechanice {dev} budou nenávratně smazána.').format(dev=d["dev"]),
                       tr('Vymazat'), danger=True):
            return
        self.core.start_job("erase", tr('Mazání disku'), tasks.task_erase, d["dev"], self.e_mode.currentData(), view=self.jv)


# =============================================================== Protokol
class LogPage(Page):
    title = tr('Protokol')
    subtitle = tr('Poslední provedené operace.')

    def __init__(self, core, win):
        super().__init__(core, win)
        self.lay.addLayout(row(None, btn(tr('Vymazat protokol'), "trash", None, self.clear)))
        self.tbl = table([tr('Čas'), tr('Operace'), tr('Výsledek'), tr('Podrobnosti')], stretch_col=3)
        self.tbl.setMinimumHeight(360)
        self.lay.addWidget(self.tbl)
        self.lay.addStretch()
        core.log_changed.connect(self.fill)
        self.fill()

    def on_show(self):
        self.fill()

    def clear(self):
        self.core.oplog.clear()
        self.fill()

    def fill(self):
        items = list(reversed(self.core.oplog.all()))
        self.tbl.setRowCount(len(items))
        for r, e in enumerate(items):
            self.tbl.setItem(r, 0, item(time.strftime("%d.%m.%Y %H:%M", time.localtime(e["ts"]))))
            self.tbl.setItem(r, 1, item(e["title"]))
            self.tbl.setItem(r, 2, item(tr('Úspěch') if e["ok"] else tr('Chyba'), color="ok" if e["ok"] else "danger"))
            self.tbl.setItem(r, 3, item(e.get("detail", "")))


# =============================================================== Nastavení
if sys.platform == "win32":
    TOOLS = [  # ve Windows: ffmpeg a dvdauthor jsou přibalené v instalaci
        ("ffmpeg", tr('převody zvuku a videa'), "ffmpeg"),
        ("ffprobe", tr('zjištění délky souborů'), "ffmpeg"),
        ("dvdauthor", tr('vytvoření DVD-Video'), "dvdauthor"),
    ]
else:
  TOOLS = [  # nástroj, k čemu, balíček (fedora/debian/arch)
    ("udisksctl", tr('připojení obrazů'), "udisks2"),
    ("xorriso", tr('vypalování a ISO'), "xorriso"),
    ("cdrdao", tr('BIN/CUE a audio disky'), "cdrdao"),
    ("bchunk", tr('převod BIN/CUE'), "bchunk"),
    ("eject", tr('vysunutí disku'), "eject"),
    ("ffmpeg", tr('převody zvuku a videa'), "ffmpeg"),
    ("dvdauthor", tr('vytvoření DVD-Video'), "dvdauthor"),
    ("cdparanoia", tr('čtení audio CD'), "cdparanoia"),
    ("genisoimage", tr('ISO pro DVD-Video'), "genisoimage"),
    ("mdf2iso", tr('formát MDF'), "mdf2iso"),
    ("nrg2iso", tr('formát NRG'), "nrg2iso"),
]


class SettingsPage(Page):
    title = tr('Nastavení')

    def __init__(self, core, win):
        super().__init__(core, win)
        c = core.c
        card = Card()
        card.lay.addWidget(label(tr('Vzhled'), "H2"))
        self.theme = QComboBox()
        for k, v in THEME_NAMES.items():
            self.theme.addItem(tr(v), k)
        self.theme.setCurrentIndex(max(0, self.theme.findData(c.get("theme"))))
        self.theme.currentIndexChanged.connect(lambda *_: win.change_theme(self.theme.currentData()))
        card.lay.addWidget(SettingRow(tr('Motiv'), "", self.theme, "settings"))
        self.lang = QComboBox()
        for k, t in (("auto", tr('Podle systému')), ("cs", "Čeština"), ("en", "English")):
            self.lang.addItem(t, k)
        self.lang.setCurrentIndex(max(0, self.lang.findData(c.get("language"))))
        self.lang.currentIndexChanged.connect(self.set_lang)
        card.lay.addWidget(SettingRow(tr('Jazyk'), tr('Změna se projeví po restartu aplikace.'), self.lang, "info"))
        self.lay.addWidget(card)

        card = Card()
        card.lay.addWidget(label(tr('Chování'), "H2"))
        self.toggles = {}
        for key, t, d in (("open_after_mount", tr('Otevřít disk po připojení'), tr('Po připojení obrazu otevře jeho obsah ve správci souborů.')),
                          ("tray_on_close", tr('Zavření okna schová aplikaci do lišty'), tr('Aplikace běží dál a hlídá připojené disky.')),
                          ("notify", tr('Upozornění na dokončení'), tr('Zobrazí oznámení po dokončení dlouhé úlohy.'))):
            tg = Toggle(c.get(key))
            tg.toggled.connect(lambda v, k=key: c.set(k, v))
            self.toggles[key] = tg
            card.lay.addWidget(SettingRow(t, d, tg))
        self.lay.addWidget(card)

        card = Card()
        card.lay.addWidget(label(tr('Složky'), "H2"))
        self.imgdir = QLineEdit(c.get("image_dir"))
        self.imgdir.editingFinished.connect(lambda: c.set("image_dir", self.imgdir.text().strip() or DEFAULT_IMAGE_DIR))
        card.lay.addWidget(label(tr('Složka pro nové obrazy'), "Muted"))
        card.lay.addLayout(row(self.imgdir, btn(tr('Procházet…'), "folder", None, self.browse), stretch=0))
        self.lay.addWidget(card)

        self.tools_card = Card()
        self.tools_card.lay.addWidget(label(tr('Použité nástroje'), "H2"))
        self.tools_box = QVBoxLayout()
        self.tools_card.lay.addLayout(self.tools_box)
        self.lay.addWidget(self.tools_card)

        card = Card()
        card.lay.addWidget(label(f"{APP_NAME} {VERSION}", "H2"))
        card.lay.addWidget(label(tr('Virtuální mechanika a vypalování disků pro Linux. Licence GPL-3.0.'), "Muted", wrap=True))
        card.lay.addLayout(row(btn("GitHub", "link", None, lambda: QDesktopServices.openUrl(QUrl("https://github.com/krovak1/diskforge"))), None))
        self.lay.addWidget(card)
        self.lay.addStretch()
        self.check_tools()

    def on_show(self):
        self.check_tools()

    def set_lang(self):
        self.core.c.set("language", self.lang.currentData())
        self.toast(tr('Jazyk se změní po restartu aplikace.'), "info")

    def browse(self):
        p = pick_folder(self, self.imgdir.text())
        if p:
            self.imgdir.setText(p)
            self.core.c.set("image_dir", p)

    def check_tools(self):
        while self.tools_box.count():
            w = self.tools_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        fam = tasks_family()
        for exe, why, pkg in TOOLS:
            ok = shutil.which(exe) is not None
            r = QWidget()
            h = QHBoxLayout(r)
            h.setContentsMargins(0, 4, 0, 4)
            ic = QLabel()
            ic.setPixmap(pixmap("check" if ok else "alert", T["ok"] if ok else T["warn"], 18))
            h.addWidget(ic)
            h.addWidget(label(f"{exe}  ·  {why}", None))
            h.addStretch()
            if not ok:
                h.addWidget(label(install_hint(fam, pkg), "Muted"))
            self.tools_box.addWidget(r)


def tasks_family():
    from ..procs import distro_family
    return distro_family()


def install_hint(fam, pkg):
    pkg = {"mdf2iso": "mdf2iso", "nrg2iso": "nrg2iso"}.get(pkg, pkg)
    cmd = {"fedora": "sudo dnf install", "debian": "sudo apt install", "arch": "sudo pacman -S", "suse": "sudo zypper install"}.get(fam, "")
    if fam == "arch" and pkg == "xorriso":
        pkg = "libisoburn"
    return f"{cmd} {pkg}".strip()
