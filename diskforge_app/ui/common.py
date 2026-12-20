"""Společné pomůcky stránek: tlačítka, tabulky, základní stránka, panel průběhu úlohy."""
import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                             QPlainTextEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout,
                             QWidget)

from ..i18n import tr
from .theme import T, icon, pixmap, qc
from .widgets import Card, RingProgress, label


def btn(text, icon_name=None, obj=None, slot=None, color=None):
    b = QPushButton(text)
    if obj:
        b.setObjectName(obj)
    if icon_name:
        b.setIcon(icon(icon_name, color or ("white" if obj in ("Primary", "Danger") else T["text"]), 17))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def table(headers, stretch_col=0):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    t.setWordWrap(False)
    t.verticalHeader().setDefaultSectionSize(38)
    h = t.horizontalHeader()
    h.setHighlightSections(False)
    h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    for i in range(len(headers)):
        h.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch if i == stretch_col
                               else QHeaderView.ResizeMode.ResizeToContents)
    return t


def item(text, data=None, tip=None, color=None):
    it = QTableWidgetItem(str(text))
    if data is not None:
        it.setData(Qt.ItemDataRole.UserRole, data)
    it.setToolTip(tip or str(text))
    if color:
        it.setForeground(qc(color))
    return it


def pick_folder(parent, start=""):
    return QFileDialog.getExistingDirectory(parent, tr('Vyberte složku'), start or os.path.expanduser("~"))


SIDE_WIDTH = 340


class Page(QWidget):
    """Základ stránky. Při side = True má tři panely: navigace | obsah | parametry (self.side vpravo)."""
    title = ""
    subtitle = ""
    side = False

    def __init__(self, core, win):
        super().__init__()
        self.core, self.win = core, win
        if self.side:
            outer = QHBoxLayout(self)
            outer.setSpacing(0)
        else:
            outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(36, 30, 36, 30)
        self.lay.setSpacing(18)
        if self.title:
            self.lay.addWidget(label(self.title, "H1"))
            if self.subtitle:
                self.lay.addWidget(label(self.subtitle, "Muted", wrap=True))
        self.scroll.setWidget(inner)
        outer.addWidget(self.scroll, 1)
        if self.side:
            self.panel = QFrame()
            self.panel.setObjectName("SidePanel")
            self.panel.setFixedWidth(SIDE_WIDTH)
            pl = QVBoxLayout(self.panel)
            pl.setContentsMargins(0, 0, 0, 0)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            w = QWidget()
            w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
            self.side_lay = QVBoxLayout(w)
            self.side_lay.setContentsMargins(20, 30, 20, 24)
            self.side_lay.setSpacing(12)
            self.side_lay.addWidget(label(tr('Parametry'), "H2"))
            sc.setWidget(w)
            pl.addWidget(sc)
            outer.addWidget(self.panel)

    def field(self, text, widget):
        """Popisek nad ovládacím prvkem v pravém panelu."""
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        v.addWidget(label(text, "Muted"))
        v.addWidget(widget)
        self.side_lay.addWidget(box)
        return widget

    def toast(self, text, kind="info"):
        self.core.toast.emit(text, kind)

    def on_show(self):
        pass

    def on_busy(self, busy):
        pass


class StatusLine(QFrame):
    """Barevný řádek stavu (ok / warn / error / info) s ikonou."""

    COLORS = {"ok": "ok", "warn": "warn", "error": "danger", "info": "info"}
    ICONS = {"ok": "check", "warn": "alert", "error": "alert", "info": "info"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card2")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(12)
        self.bar = QFrame()
        self.bar.setFixedWidth(4)
        lay.addWidget(self.bar)
        self.ic = QLabel()
        self.ic.setFixedWidth(24)
        lay.addWidget(self.ic)
        self.text = QLabel()
        self.text.setWordWrap(True)
        lay.addWidget(self.text, 1)
        self.set("info", "")

    def set(self, level, text):
        col = T[self.COLORS[level]]
        self.bar.setStyleSheet(f"background:{col};border-radius:2px;")
        self.ic.setPixmap(pixmap(self.ICONS[level], col, 20))
        self.text.setText(text)


class DriveCombo(QComboBox):
    """Výběr optické mechaniky; data položky = cesta zařízení."""

    def __init__(self, writers_only=False, parent=None):
        super().__init__(parent)
        self.writers_only = writers_only
        self.drives = []
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_drives(self, drives):
        cur = self.current_dev()
        self.drives = [d for d in drives if d["can_write"] or not self.writers_only]
        self.blockSignals(True)
        self.clear()
        if not self.drives:
            self.addItem(tr('Nenalezena žádná optická mechanika') if not self.writers_only
                         else tr('Nenalezena žádná vypalovačka'), "")
        for d in self.drives:
            self.addItem(f"{d['name']} ({d['dev']}) — {d['text']}", d["dev"])
        i = self.findData(cur)
        self.setCurrentIndex(max(0, i))
        self.blockSignals(False)
        self.currentIndexChanged.emit(self.currentIndex())

    def current_dev(self):
        return self.currentData() or ""

    def current_drive(self):
        dev = self.current_dev()
        return next((d for d in self.drives if d["dev"] == dev), None)


class JobView(Card):
    """Průběh úlohy: malý kruh s procenty, stav a protokol. Schovaný, dokud nic neběží."""

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        top = QHBoxLayout()
        top.setSpacing(16)
        self.ring = RingProgress(96)
        self.ring.set_value(0.0)
        top.addWidget(self.ring)
        col = QVBoxLayout()
        col.addStretch()
        self.title = label("", "H2")
        self.status = label("", "Muted", wrap=True)
        col.addWidget(self.title)
        col.addWidget(self.status)
        col.addStretch()
        top.addLayout(col, 1)
        self.lay.addLayout(top)
        self.console = QPlainTextEdit()
        self.console.setObjectName("Console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(600)
        self.console.setMinimumHeight(110)
        self.console.setMaximumHeight(160)
        self.lay.addWidget(self.console)
        self.job = None
        self.setVisible(False)

    def reset(self):
        self.console.clear()
        self.ring.center_text = ""
        self.ring.set_value(0.0)
        self.job = None
        self.setVisible(False)

    def bind(self, job):
        self.job = job
        self.console.clear()
        self.ring.center_text = ""
        self.ring.sub_text = ""
        self.ring.set_value(None)
        self.title.setText(job.title)
        self.status.setText(tr('Spouštím…'))
        self.setVisible(True)
        job.progress.connect(self._progress)
        job.line.connect(self._line)
        job.done.connect(self._done)

    def _progress(self, frac, text):
        self.ring.set_value(frac)
        self.ring.center_text = ""
        self.status.setText(text)

    def _line(self, text):
        self.console.appendPlainText(text)

    def _done(self, ok, msg, res):
        cancelled = bool(res and res.get("cancelled"))
        self.ring.set_value(1.0 if ok else 0.0)
        self.ring.center_text = "✓" if ok else ("—" if cancelled else "✕")
        self.title.setText(tr('Hotovo') if ok else (tr('Zrušeno') if cancelled else tr('Nepodařilo se')))
        self.status.setText(msg)
        self.job = None


# ---------------------------------------------------------------- seznam souborů (datový disk, audio CD, video)
from PyQt6.QtCore import pyqtSignal  # noqa: E402
from PyQt6.QtWidgets import QListWidget, QListWidgetItem  # noqa: E402


class _DropList(QListWidget):
    dropped = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setMinimumHeight(190)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


class FileList(QWidget):
    """Seznam souborů (a volitelně složek): přidání, přetažení myší, změna pořadí, odebrání."""
    changed = pyqtSignal()

    def __init__(self, exts=None, allow_dirs=False, add_text=None, filter_text="", parent=None):
        super().__init__(parent)
        self.exts, self.allow_dirs, self.filter_text = exts, allow_dirs, filter_text
        self.describer = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.list = _DropList()
        self.list.dropped.connect(self.add)
        self.list.model().rowsMoved.connect(lambda *_: self.changed.emit())
        lay.addWidget(self.list)
        row = QHBoxLayout()                      # dvě řady, ať se tlačítka vejdou i do užšího prostředního panelu
        row.setSpacing(8)
        row.addWidget(btn(add_text or tr('Přidat soubory…'), "plus", None, self.pick_files))
        if allow_dirs:
            row.addWidget(btn(tr('Přidat složku…'), "folder", None, self.pick_dir))
        row.addStretch()
        lay.addLayout(row)
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        row2.addWidget(btn(tr('Odebrat'), "trash", None, self.remove_selected))
        row2.addWidget(btn("▲", None, None, lambda: self.move(-1)))
        row2.addWidget(btn("▼", None, None, lambda: self.move(1)))
        row2.addStretch()
        row2.addWidget(btn(tr('Vyčistit'), "x", None, self.clear))
        lay.addLayout(row2)

    def paths(self):
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]

    def _ok(self, p):
        if os.path.isdir(p):
            return self.allow_dirs
        return os.path.isfile(p) and (not self.exts or os.path.splitext(p)[1].lower() in self.exts)

    def add(self, paths):
        have = set(self.paths())
        new = []
        for p in paths:
            p = os.path.abspath(p)
            if p in have or not self._ok(p):
                continue
            it = QListWidgetItem(self.display(p))
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setToolTip(p)
            self.list.addItem(it)
            have.add(p)
            new.append(p)
        if new:
            self.changed.emit()
        return new

    def display(self, p):
        return self.describer(p) if self.describer else os.path.basename(p) or p

    def set_text(self, path, text):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == path:
                it.setText(text)

    def pick_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr('Vyberte soubory'), os.path.expanduser("~"),
                                                (self.filter_text + ";;" if self.filter_text else "") + tr('Všechny soubory') + " (*)")
        self.add(files)

    def pick_dir(self):
        p = pick_folder(self)
        if p:
            self.add([p])

    def remove_selected(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self.changed.emit()

    def move(self, d):
        rows = sorted((self.list.row(i) for i in self.list.selectedItems()), reverse=d > 0)
        for r in rows:
            n = r + d
            if 0 <= n < self.list.count():
                it = self.list.takeItem(r)
                self.list.insertItem(n, it)
                it.setSelected(True)
        self.changed.emit()

    def clear(self):
        self.list.clear()
        self.changed.emit()
