"""Datový disk s file managerem ve stylu Dolphinu."""
import os
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFileSystemModel
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit,
                             QListWidget, QListWidgetItem, QSplitter, QTreeView, QTreeWidget,
                             QTreeWidgetItem)

from .. import burner, images, mkiso, tasks
from ..i18n import tr
from .common import DriveCombo, StatusLine, btn, pick_folder
from .core import run_async
from .dialogs import confirm
from .pages import field_card
from .pages2 import JobPage, speed_combo
from .widgets import SettingRow, Toggle, label


def _size_text(n):
    return images.human_size(n)


class DataPage(JobPage):
    title = tr('Datový disk')
    subtitle = tr('Sestavte obsah disku: nahoře struktura disku, dole plnohodnotný správce souborů.')
    kinds = ("data",)

    def __init__(self, core, win):
        super().__init__(core, win)
        self.roots = []
        self._nodes = 0
        self._hist = []
        self._hi = -1
        self._places = self._place_list()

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
        self.tree.setMinimumHeight(205)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        top.lay.addWidget(self.tree)
        self.lay.addWidget(top)

        bottom = field_card(tr('Soubory v počítači'))
        toolbar = QHBoxLayout()
        toolbar.setSpacing(5)
        self.b_back = btn("←", None, None, self.go_back)
        self.b_fwd = btn("→", None, None, self.go_forward)
        self.b_up = btn("↑", None, None, self.go_up)
        self.b_home = btn("⌂", None, None, lambda: self.navigate(os.path.expanduser("~")))
        for b in (self.b_back, self.b_fwd, self.b_up, self.b_home):
            b.setFixedWidth(34)
            toolbar.addWidget(b)
        self.path = QLineEdit(os.path.expanduser("~"))
        self.path.returnPressed.connect(lambda: self.navigate(self.path.text().strip()))
        toolbar.addWidget(self.path, 1)
        self.b_add = btn(tr('Přidat na disk'), "plus", "Primary", self.add_selected)
        toolbar.addWidget(self.b_add)
        bottom.lay.addLayout(toolbar)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.places = QListWidget()
        self.places.setFixedWidth(165)
        self.places.setAlternatingRowColors(True)
        for name, p in self._places:
            it = QListWidgetItem(name)
            it.setData(Qt.ItemDataRole.UserRole, p)
            self.places.addItem(it)
        self.places.currentItemChanged.connect(self._place_clicked)
        split.addWidget(self.places)

        self.model = QFileSystemModel(self)
        self.model.setRootPath(os.path.expanduser("~"))
        self.fs = QTreeView()
        self.fs.setModel(self.model)
        self.fs.setAlternatingRowColors(True)
        self.fs.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.fs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fs.setUniformRowHeights(True)
        self.fs.setSortingEnabled(True)
        self.fs.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.fs.setMinimumHeight(255)
        self.fs.setColumnWidth(0, 290)
        self.fs.setColumnWidth(1, 95)
        self.fs.setColumnWidth(2, 150)
        self.fs.doubleClicked.connect(self._double_click)
        split.addWidget(self.fs)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        bottom.lay.addWidget(split)

        info = QHBoxLayout()
        self.fs_status = label("", "Muted")
        info.addWidget(self.fs_status, 1)
        info.addWidget(btn(tr('Přidat složku…'), "folder", None, self.add_folder))
        info.addWidget(btn(tr('Obnovit'), "refresh", None, lambda: self.navigate(self.current_path(), False)))
        bottom.lay.addLayout(info)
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
        self.navigate(os.path.expanduser("~"))
        self.recalc()

    @staticmethod
    def _place_list():
        home = os.path.expanduser("~")
        out = [(tr('Domů'), home)]
        for name, sub in ((tr('Plocha'), "Desktop"), (tr('Dokumenty'), "Documents"), (tr('Stažené'), "Downloads"),
                          (tr('Obrázky'), "Pictures"), (tr('Hudba'), "Music"), (tr('Videa'), "Videos")):
            p = os.path.join(home, sub)
            if os.path.isdir(p):
                out.append((name, p))
        if sys.platform == "win32":
            for letter in "CDEFGH":
                p = f"{letter}:\\"
                if os.path.isdir(p):
                    out.append((p, p))
        else:
            out.append((tr('Kořen systému'), "/"))
        return out

    def _place_clicked(self, cur, _prev):
        if cur:
            self.navigate(cur.data(Qt.ItemDataRole.UserRole))

    def current_path(self):
        return self.model.filePath(self.fs.rootIndex())

    def navigate(self, path, add_history=True):
        path = os.path.abspath(os.path.expanduser(path.strip().strip('"').strip("'")))
        if not os.path.isdir(path):
            self.toast(tr('Složka neexistuje: {p}').format(p=path), "warn")
            return
        self.fs.setRootIndex(self.model.index(path))
        self.path.setText(path)
        if add_history:
            self._hist = self._hist[:self._hi + 1]
            if not self._hist or self._hist[-1] != path:
                self._hist.append(path)
            self._hi = len(self._hist) - 1
        self.b_back.setEnabled(self._hi > 0)
        self.b_fwd.setEnabled(self._hi < len(self._hist) - 1)
        self.b_up.setEnabled(os.path.dirname(path) != path)
        n = self.model.rowCount(self.fs.rootIndex())
        self.fs_status.setText(tr('{n} položek').format(n=n))

    def go_back(self):
        if self._hi > 0:
            self._hi -= 1
            self.navigate(self._hist[self._hi], False)
            self.b_back.setEnabled(self._hi > 0)
            self.b_fwd.setEnabled(True)

    def go_forward(self):
        if self._hi < len(self._hist) - 1:
            self._hi += 1
            self.navigate(self._hist[self._hi], False)
            self.b_back.setEnabled(True)
            self.b_fwd.setEnabled(self._hi < len(self._hist) - 1)

    def go_up(self):
        p = self.current_path()
        parent = os.path.dirname(p.rstrip(os.sep))
        if parent and parent != p:
            self.navigate(parent)

    def _double_click(self, idx):
        p = self.model.filePath(idx)
        if os.path.isdir(p):
            self.navigate(p)
        elif os.path.isfile(p):
            self.add_paths([p])

    def _selected_fs(self):
        sm = self.fs.selectionModel()
        return [self.model.filePath(i) for i in sm.selectedRows(0)] if sm else []

    def add_selected(self):
        self.add_paths(self._selected_fs())

    def add_folder(self):
        p = pick_folder(self, self.current_path())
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
