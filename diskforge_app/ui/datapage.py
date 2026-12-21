"""Datový disk: nahoře struktura disku (K3b), dole správce souborů ve stylu Dolphinu."""
import os

from PyQt6.QtCore import QDir, QSize, QStorageInfo, Qt, pyqtSignal
from PyQt6.QtGui import QFileSystemModel, QIcon
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog,
                             QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QProgressBar,
                             QPushButton, QSplitter, QStackedWidget, QToolButton, QTreeView, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import burner, images, mkiso, tasks
from ..i18n import tr
from .common import DriveCombo, StatusLine, btn
from .core import run_async
from .dialogs import confirm
from .pages import field_card
from .pages2 import JobPage, speed_combo
from .theme import icon as app_icon
from .widgets import SettingRow, Toggle, label

HOME = os.path.expanduser("~")
SKIP_FS = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs", "cgroup", "cgroup2", "efivarfs",
           "securityfs", "pstore", "bpf", "tracefs", "debugfs", "configfs", "fusectl", "mqueue", "hugetlbfs",
           "autofs", "ramfs", "devpts", "binfmt_misc", "nsfs", "fuse.portal", "fuse.gvfsd-fuse"}


def _size_text(n):
    return images.human_size(n)


def _sicon(names, fallback):
    """Ikona z motivu systému (Breeze/Adwaita…), jinak vlastní ikona aplikace."""
    for n in names:
        ic = QIcon.fromTheme(n)
        if not ic.isNull():
            return ic
    return app_icon(fallback, None, 22)


def _count_word(n):
    if n == 1:
        return tr('1 položka')
    if 2 <= n <= 4:
        return tr('{n} položky').format(n=n)
    return tr('{n} položek').format(n=n)


class DolphinModel(QFileSystemModel):
    """Složky ukazují počet položek, datum je ve tvaru 15.12.26 v 9:59."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cnt = {}

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return {0: tr('Název'), 1: tr('Velikost'), 2: tr('Typ'), 3: tr('Změněno')}.get(section, "")
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.isValid():
            if index.column() == 1 and self.isDir(index):
                p = self.filePath(index)
                if p not in self._cnt:
                    try:
                        hidden = bool(self.filter() & QDir.Filter.Hidden)
                        self._cnt[p] = sum(1 for n in os.listdir(p) if hidden or not n.startswith('.'))
                    except OSError:
                        self._cnt[p] = None
                n = self._cnt[p]
                return "" if n is None else _count_word(n)
            if index.column() == 3:
                d = self.lastModified(index)
                return d.toString("dd.MM.yy 'v' H:mm") if d.isValid() else ""
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == 1:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return super().data(index, role)

    def reset_counts(self):
        self._cnt.clear()


class DiscTree(QTreeWidget):
    dropped = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()


def _tool(text, slot, checkable=False):
    b = QToolButton()
    b.setText(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    b.setMinimumWidth(48)
    b.clicked.connect(slot)
    return b


class DataPage(JobPage):
    title = tr('Datový disk')
    subtitle = tr('Nahoře vidíte strukturu disku, dole vybíráte soubory jako v Dolphinu. Soubory lze také přetáhnout myší.')
    kinds = ("data",)

    def __init__(self, core, win):
        super().__init__(core, win)
        self.roots = []
        self._nodes = 0
        self._hist, self._hi = [], -1
        self._cur = HOME

        top = field_card(tr('Struktura disku'))
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.summary = label(tr('Disk je zatím prázdný.'), "Muted", wrap=True)
        bar.addWidget(self.summary, 1)
        bar.addWidget(btn(tr('Odebrat'), "trash", None, self.remove_selected))
        bar.addWidget(btn(tr('Vyčistit'), "x", None, self.clear))
        top.lay.addLayout(bar)
        self.tree = DiscTree()
        self.tree.dropped.connect(self.add_paths)
        self.tree.setHeaderLabels([tr('Název'), tr('Velikost'), tr('Typ')])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setMinimumHeight(150)
        hd = self.tree.header()
        hd.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hd.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        top.lay.addWidget(self.tree)
        self.lay.addWidget(top)

        bottom = field_card(tr('Správce souborů'))
        bottom.lay.setSpacing(6)
        tb = QHBoxLayout()
        tb.setSpacing(0)
        self.b_back = _tool(tr('Zpět'), self.go_back)
        self.b_fwd = _tool(tr('Vpřed'), self.go_forward)
        self.b_up = _tool(tr('Nahoru'), self.go_up)
        self.b_back.setText("‹\n" + tr('Zpět'))
        self.b_fwd.setText("›\n" + tr('Vpřed'))
        self.b_up.setText("︿\n" + tr('Nahoru'))
        for b in (self.b_back, self.b_fwd, self.b_up):
            tb.addWidget(b)
        tb.addWidget(self._vsep())
        self.v_det = _tool("☰\n" + tr('Podrobnosti'), lambda: self.set_view(0), True)
        self.v_cmp = _tool("▤\n" + tr('Kompaktní'), lambda: self.set_view(1), True)
        self.v_ico = _tool("▦\n" + tr('Ikony'), lambda: self.set_view(2), True)
        for b in (self.v_det, self.v_cmp, self.v_ico):
            tb.addWidget(b)
        tb.addWidget(self._vsep())
        self.b_new = _tool("＋\n" + tr('Nová složka'), self.new_folder)
        tb.addWidget(self.b_new)
        self.b_hidden = _tool("◌\n" + tr('Skryté'), self.toggle_hidden, True)
        tb.addWidget(self.b_hidden)
        tb.addStretch()
        self.b_add = btn(tr('Přidat na disk'), "plus", "Primary", self.add_selected)
        tb.addWidget(self.b_add)
        self._tbtn = [self.b_back, self.b_fwd, self.b_up, self.v_det, self.v_cmp, self.v_ico, self.b_new, self.b_hidden]
        for b in self._tbtn:
            b.setProperty("full", b.text())
        self._add_text = tr('Přidat na disk')
        self._compact_on = False
        bottom.lay.addLayout(tb)

        crumb_row = QHBoxLayout()
        crumb_row.setSpacing(4)
        self.crumbs = QWidget()
        self.crumb_lay = QHBoxLayout(self.crumbs)
        self.crumb_lay.setContentsMargins(4, 0, 4, 0)
        self.crumb_lay.setSpacing(0)
        crumb_row.addWidget(self.crumbs, 1)
        self.path = QLineEdit()
        self.path.setVisible(False)
        self.path.returnPressed.connect(lambda: (self.navigate(self.path.text()), self._edit_path(False)))
        crumb_row.addWidget(self.path, 1)
        self.b_edit = _tool("✎", lambda: self._edit_path(not self.path.isVisible()))
        self.b_edit.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.b_edit.setMinimumWidth(30)
        crumb_row.addWidget(self.b_edit)
        bottom.lay.addLayout(crumb_row)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        self.side = QListWidget()
        self.side.setFixedWidth(205)
        self.side.setFrameShape(QFrame.Shape.NoFrame)
        self.side.setIconSize(QSize(24, 24))
        self.side.setUniformItemSizes(False)
        self.side.setStyleSheet("QListWidget::item{padding:6px 6px;}")
        self.side.itemClicked.connect(self._side_clicked)
        split.addWidget(self.side)

        self.model = DolphinModel(self)
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.AllDirs)
        self.model.setRootPath("/")
        self.model.setIconProvider(self.model.iconProvider())

        self.det = QTreeView()
        self.det.setModel(self.model)
        self.det.setIconSize(QSize(32, 32))
        self.det.setAlternatingRowColors(True)
        self.det.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.det.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.det.setSortingEnabled(True)
        self.det.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.det.setUniformRowHeights(True)
        self.det.setDragEnabled(True)
        self.det.setRootIsDecorated(True)
        self.det.setItemsExpandable(True)
        self.det.setColumnHidden(2, True)
        self.det.setStyleSheet("QTreeView::item{height:40px;}")
        h = self.det.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.det.setColumnWidth(1, 110)
        self.det.setColumnWidth(3, 140)
        self.det.doubleClicked.connect(self._open)

        self.lst = QListView()
        self.lst.setModel(self.model)
        self.lst.setSelectionModel(self.det.selectionModel())
        self.lst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lst.setDragEnabled(True)
        self.lst.setUniformItemSizes(True)
        self.lst.setResizeMode(QListView.ResizeMode.Adjust)
        self.lst.setWrapping(True)
        self.lst.doubleClicked.connect(self._open)

        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(240)
        self.stack.addWidget(self.det)
        self.stack.addWidget(self.lst)
        split.addWidget(self.stack)
        split.setStretchFactor(1, 1)
        split.setMinimumHeight(380)
        bottom.lay.addWidget(split)
        self.fs_status = label("", "Muted")
        bottom.lay.addWidget(self.fs_status)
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
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.build_sidebar()
        self.set_view(0)
        self.navigate(HOME)
        self.recalc()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._set_compact(self.width() < 1150)

    def _set_compact(self, on):
        if on == self._compact_on:
            return
        self._compact_on = on
        for b in self._tbtn:
            full = b.property("full") or ""
            b.setText(full.split("\n")[0] if on else full)
            b.setToolTip(full.split("\n")[-1])
        self.b_add.setText("" if on else self._add_text)
        self.b_add.setToolTip(self._add_text)
        self.det.setColumnHidden(3, on)
        self.side.setFixedWidth(172 if on else 205)

    @staticmethod
    def _vsep():
        f = QFrame()
        f.setFrameShape(QFrame.Shape.VLine)
        f.setFrameShadow(QFrame.Shadow.Sunken)
        return f

    def on_show(self):
        self.build_sidebar()

    # ------------------------------------------------------------- postranní panel
    def _header_item(self, text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setPointSizeF(max(8.0, f.pointSizeF() - 1))
        it.setFont(f)
        it.setSizeHint(QSize(180, 30))
        return it

    def _place(self, name, path, names, fallback):
        it = QListWidgetItem(name)
        it.setData(Qt.ItemDataRole.UserRole, path)
        it.setIcon(_sicon(names, fallback))
        it.setSizeHint(QSize(180, 38))
        self.side.addItem(it)

    def _device(self, v, name, names, fallback):
        it = QListWidgetItem()
        it.setData(Qt.ItemDataRole.UserRole, v.rootPath())
        it.setSizeHint(QSize(170, 46))
        self.side.addItem(it)
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(_sicon(names, fallback).pixmap(26, 26))
        ic.setFixedWidth(28)
        row.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(3)
        lab = QLabel(name)
        lab.setToolTip(v.rootPath())
        pb = QProgressBar()
        pb.setTextVisible(False)
        pb.setFixedHeight(5)
        tot = max(1, v.bytesTotal())
        pb.setRange(0, 1000)
        pb.setValue(int(1000 * (tot - v.bytesAvailable()) / tot))
        col.addWidget(lab)
        col.addWidget(pb)
        row.addLayout(col, 1)
        w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.side.setItemWidget(it, w)

    def build_sidebar(self):
        self.side.clear()
        self.side.addItem(self._header_item(tr('Místa')))
        places = (
            (tr('Domovská složka'), "", ["user-home", "folder-home"], "home"),
            (tr('Pracovní plocha'), "Desktop", ["user-desktop", "folder-desktop"], "monitor"),
            (tr('Dokumenty'), "Documents", ["folder-documents"], "file"),
            (tr('Stažené soubory'), "Downloads", ["folder-download", "folder-downloads"], "download"),
            (tr('Hudba'), "Music", ["folder-music", "folder-sound"], "audio"),
            (tr('Obrázky'), "Pictures", ["folder-pictures", "folder-image"], "camera"),
            (tr('Videa'), "Videos", ["folder-videos", "folder-video"], "video"),
            (tr('Filmy'), "Filmy", ["folder-videos", "folder-video"], "video"),
        )
        for name, sub, names, fb in places:
            p = os.path.join(HOME, sub) if sub else HOME
            if os.path.isdir(p):
                self._place(name, p, names, fb)
        fixed, removable, seen = [], [], set()
        for v in QStorageInfo.mountedVolumes():
            rp = v.rootPath()
            fs = bytes(v.fileSystemType()).decode(errors="ignore")
            if not v.isValid() or not v.isReady() or fs in SKIP_FS or v.bytesTotal() <= 0:
                continue
            if rp.startswith(("/boot", "/sys", "/proc", "/snap", "/var/lib")):
                continue
            dev = bytes(v.device()).decode(errors="ignore")
            if dev in seen:
                continue
            seen.add(dev)
            nm = v.displayName() or v.name() or rp
            if nm == "/":
                nm = tr('Kořen systému')
            (removable if rp.startswith(("/run/media", "/media")) else fixed).append((v, nm, fs))
        if fixed:
            self.side.addItem(self._header_item(tr('Zařízení')))
            for v, nm, fs in fixed:
                self._device(v, nm, ["drive-harddisk", "drive-harddisk-solidstate"], "database")
        if removable:
            self.side.addItem(self._header_item(tr('Odpojitelná zařízení')))
            for v, nm, fs in removable:
                if fs in ("udf", "iso9660"):
                    self._device(v, nm, ["media-optical-dvd", "media-optical", "drive-optical"], "disc")
                else:
                    self._device(v, nm, ["drive-removable-media", "drive-removable-media-usb"], "usb")

    def _side_clicked(self, it):
        p = it.data(Qt.ItemDataRole.UserRole)
        if p:
            self.navigate(p)

    # ------------------------------------------------------------- navigace
    def set_view(self, i):
        self.stack.setCurrentIndex(0 if i == 0 else 1)
        for k, b in enumerate((self.v_det, self.v_cmp, self.v_ico)):
            b.setChecked(k == i)
        if i == 1:
            self.lst.setViewMode(QListView.ViewMode.ListMode)
            self.lst.setIconSize(QSize(28, 28))
            self.lst.setGridSize(QSize(260, 36))
            self.lst.setFlow(QListView.Flow.TopToBottom)
        elif i == 2:
            self.lst.setViewMode(QListView.ViewMode.IconMode)
            self.lst.setIconSize(QSize(72, 72))
            self.lst.setGridSize(QSize(120, 110))
            self.lst.setFlow(QListView.Flow.LeftToRight)
            self.lst.setMovement(QListView.Movement.Static)
        self.lst.setRootIndex(self.model.index(self._cur))

    def toggle_hidden(self):
        f = QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.AllDirs
        if self.b_hidden.isChecked():
            f |= QDir.Filter.Hidden
        self.model.setFilter(f)
        self.model.reset_counts()
        self.navigate(self._cur, False)

    def _edit_path(self, on):
        self.path.setVisible(on)
        self.crumbs.setVisible(not on)
        if on:
            self.path.setText(self._cur)
            self.path.setFocus()
            self.path.selectAll()

    def _rebuild_crumbs(self):
        while self.crumb_lay.count():
            w = self.crumb_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        parts, p = [], self._cur
        while True:
            parts.append(p)
            par = os.path.dirname(p.rstrip(os.sep)) or os.sep
            if par == p:
                break
            p = par
        parts.reverse()
        for i, pp in enumerate(parts):
            name = (os.path.basename(pp.rstrip(os.sep)) or os.sep)
            b = QPushButton(name)
            b.setFlat(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if i == len(parts) - 1:
                f = b.font()
                f.setBold(True)
                b.setFont(f)
            b.clicked.connect(lambda _=False, x=pp: self.navigate(x))
            self.crumb_lay.addWidget(b)
            if i < len(parts) - 1:
                self.crumb_lay.addWidget(QLabel("›"))
        self.crumb_lay.addStretch()

    def navigate(self, path, add_history=True):
        path = os.path.abspath(os.path.expanduser((path or "").strip().strip('"').strip("'")))
        if not os.path.isdir(path):
            self.toast(tr('Složka neexistuje: {p}').format(p=path), "warn")
            return
        self._cur = path
        idx = self.model.index(path)
        self.det.setRootIndex(idx)
        self.lst.setRootIndex(idx)
        if add_history:
            self._hist = self._hist[:self._hi + 1]
            if not self._hist or self._hist[-1] != path:
                self._hist.append(path)
            self._hi = len(self._hist) - 1
        self.b_back.setEnabled(self._hi > 0)
        self.b_fwd.setEnabled(self._hi < len(self._hist) - 1)
        self.b_up.setEnabled(os.path.dirname(path) != path)
        self._rebuild_crumbs()
        self._edit_path(False)
        try:
            n = len([x for x in os.listdir(path) if self.b_hidden.isChecked() or not x.startswith('.')])
            self.fs_status.setText(_count_word(n))
        except OSError:
            self.fs_status.setText("")

    def go_back(self):
        if self._hi > 0:
            self._hi -= 1
            self.navigate(self._hist[self._hi], False)

    def go_forward(self):
        if self._hi < len(self._hist) - 1:
            self._hi += 1
            self.navigate(self._hist[self._hi], False)

    def go_up(self):
        par = os.path.dirname(self._cur.rstrip(os.sep)) or os.sep
        if par != self._cur:
            self.navigate(par)

    def new_folder(self):
        name, ok = QInputDialog.getText(self, tr('Nová složka'), tr('Název složky:'))
        if ok and name.strip():
            try:
                os.makedirs(os.path.join(self._cur, name.strip()), exist_ok=False)
                self.model.reset_counts()
            except OSError as e:
                self.toast(str(e), "danger")

    def _open(self, idx):
        p = self.model.filePath(idx)
        if os.path.isdir(p):
            self.navigate(p)
        elif os.path.isfile(p):
            self.add_paths([p])

    def _selected_fs(self):
        sm = self.det.selectionModel()
        return [self.model.filePath(i) for i in sm.selectedRows(0)] if sm else []

    def add_selected(self):
        sel = self._selected_fs()
        if not sel:
            self.toast(tr('Nejprve vyberte soubory nebo složky.'), "info")
            return
        self.add_paths(sel)

    # ------------------------------------------------------------- struktura disku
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
        gone = {it.data(0, Qt.ItemDataRole.UserRole) for it in self.tree.selectedItems()
                if it.data(0, Qt.ItemDataRole.UserRole) in self.roots}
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
        ip = self.model.iconProvider()
        for p in self.roots:
            isd = os.path.isdir(p)
            it = QTreeWidgetItem([os.path.basename(p.rstrip(os.sep)) or p, "", tr('Složka') if isd else tr('Soubor')])
            it.setData(0, Qt.ItemDataRole.UserRole, p)
            it.setToolTip(0, p)
            it.setIcon(0, ip.icon(ip.IconType.Folder if isd else ip.IconType.File))
            self.tree.addTopLevelItem(it)
            if isd:
                self._fill(it, p, 0)
            else:
                try:
                    it.setText(1, _size_text(os.path.getsize(p)))
                except OSError:
                    pass
        self.tree.expandToDepth(0)

    def _fill(self, parent, path, depth):
        if depth > 6 or self._nodes > 900:
            return
        try:
            entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            return
        ip = self.model.iconProvider()
        for e in entries:
            if e.name.startswith('.'):
                continue
            self._nodes += 1
            isd = e.is_dir()
            child = QTreeWidgetItem([e.name, "", tr('Složka') if isd else tr('Soubor')])
            child.setToolTip(0, e.path)
            child.setIcon(0, ip.icon(ip.IconType.Folder if isd else ip.IconType.File))
            parent.addChild(child)
            if isd:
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
                                 else tr('Disk je zatím prázdný. Přidejte soubory ze správce souborů nebo je sem přetáhněte.'))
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
