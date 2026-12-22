"""Datový disk: nahoře struktura disku (K3b), dole správce souborů ve stylu Dolphinu."""
import os

from PyQt6.QtCore import QDir, QFileInfo, QMimeDatabase, QSize, QStorageInfo, Qt, pyqtSignal
from PyQt6.QtGui import QFileSystemModel, QIcon
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog,
                             QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu, QProgressBar,
                             QPushButton, QSizePolicy, QSplitter, QStackedWidget, QToolButton, QTreeView, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import burner, images, mkiso, tasks
from ..i18n import tr
from .common import DriveCombo, StatusLine, btn
from PyQt6.QtWidgets import QComboBox
from .core import run_async
from .dialogs import confirm
from .pages import field_card
from .pages2 import JobPage, speed_combo
from .theme import ICONS, T, icon as app_icon, pixmap
from .widgets import SettingRow, Toggle, label

ICONS.update({
    "nav_back": '<path d="M15 5l-7 7 7 7"/>',
    "nav_fwd": '<path d="M9 5l7 7-7 7"/>',
    "nav_up": '<path d="M5 15l7-7 7 7"/><path d="M12 8v12"/>',
    "view_det": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M9 9.5v10"/>',
    "view_cmp": '<path d="M4 6.5h16M4 10.5h16M4 14.5h16M4 18.5h16"/>',
    "view_ico": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>',
    "folder_plus": '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z"/><path d="M12 10.5v5M9.5 13h5"/>',
    "eye_off": '<path d="M2.5 12S6 5.5 12 5.5c1.6 0 3 .5 4.2 1.2M21.5 12S18 18.5 12 18.5c-1.6 0-3-.5-4.2-1.2"/><circle cx="12" cy="12" r="2.8"/><path d="M4 4l16 16"/>',
    "pencil": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "drop_box": '<path d="M3.5 7.5 12 3.5l8.5 4v9L12 20.5l-8.5-4z"/><path d="M3.5 7.5 12 11.5l8.5-4M12 11.5v9"/>',
})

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
    removeRequested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Delete:
            self.removeRequested.emit()
        else:
            super().keyPressEvent(e)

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


def _tool(text, slot, checkable=False, ico=None):
    b = QToolButton()
    b.setText(text)
    if ico:
        b.setIcon(app_icon(ico, None, 20))
        b.setIconSize(QSize(20, 20))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    b.setMinimumWidth(34)
    b.setMinimumHeight(34)
    b.setStyleSheet(f"QToolButton{{border:1px solid transparent;border-radius:7px;padding:5px;}}"
                    f"QToolButton:hover{{background:{T['hover']};}}"
                    f"QToolButton:checked{{background:{T['surface2']};border-color:{T['accent']};}}")
    b.setToolTip(text)
    b.clicked.connect(slot)
    return b


class EmptyDrop(QFrame):
    """Prázdný stav struktury disku: velká ikona, popis a tlačítka; přijímá přetáhnuté soubory."""
    dropped = pyqtSignal(list)

    def __init__(self, add_files, add_dir):
        super().__init__()
        self.setObjectName("DropEmpty")
        self.setAcceptDrops(True)
        self.setStyleSheet(f"#DropEmpty{{border:2px dashed {T['border']};border-radius:12px;background:transparent;}}")
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.setSpacing(10)
        v.setContentsMargins(16, 16, 16, 16)
        ic = QLabel()
        ic.setPixmap(pixmap("drop_box", T["accent"], 42))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(ic)
        t = label(tr('Přetáhněte sem soubory a složky'), "H3")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(t)
        d = label(tr('nebo je vyberte ve správci souborů níže'), "Muted")
        d.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(d)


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
        self.size = 0
        self._compact_on = False

        top = field_card(tr('Struktura disku'))
        cap = QHBoxLayout()
        top.lay.setSpacing(10)
        cap.setSpacing(10)
        self.medium = QComboBox()
        for name, size in ((tr('CD-R 700 MB'), 734003200), (tr('DVD 4,7 GB'), 4700000000),
                           (tr('DVD DL 8,5 GB'), 8540000000), (tr('BD 25 GB'), 25025314816)):
            self.medium.addItem(name, size)
        self.medium.setCurrentIndex(1)
        self.medium.currentIndexChanged.connect(self._update_capacity)
        self.medium.setMinimumWidth(150)
        cap.addWidget(self.medium)
        self.capbar = QProgressBar()
        self.capbar.setRange(0, 1000)
        self.capbar.setTextVisible(False)
        self.capbar.setFixedHeight(12)
        cap.addStretch()
        self.summary = label(tr('Disk je zatím prázdný.'), "Muted")
        cap.addWidget(self.summary)
        top.lay.addLayout(cap)
        top.lay.addWidget(self.capbar)
        self.capbar.setToolTip(tr('Velikost'))
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(btn(tr('Přidat soubory…'), "plus", None, self.pick_files))
        bar.addWidget(btn(tr('Přidat složku…'), "folder_plus", None, self.pick_dir))
        bar.addStretch()
        self.remove_btn = btn(tr('Odebrat'), "trash", None, self.remove_selected)
        self.remove_btn.setEnabled(False)
        bar.addWidget(self.remove_btn)
        self.clear_btn = btn(tr('Vyčistit'), "x", None, self.clear)
        self.clear_btn.setEnabled(False)
        bar.addWidget(self.clear_btn)
        top.lay.addLayout(bar)
        self.tree = DiscTree()
        self.tree.dropped.connect(self.add_paths)
        self.tree.removeRequested.connect(self.remove_selected)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.setHeaderLabels([tr('Název'), tr('Velikost'), tr('Typ')])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setIconSize(QSize(20, 20))
        self.tree.itemSelectionChanged.connect(lambda: self.remove_btn.setEnabled(any(
            it.data(0, Qt.ItemDataRole.UserRole) in self.roots for it in self.tree.selectedItems())))
        self.tree.setIndentation(22)
        self.tree.setUniformRowHeights(True)
        self.tree.setStyleSheet("QTreeWidget::item{height:32px;}")
        hd = self.tree.header()
        hd.setStretchLastSection(False)
        hd.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hd.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.empty = EmptyDrop(self.pick_files, self.pick_dir)
        self.empty.dropped.connect(self.add_paths)
        self.tree_stack = QStackedWidget()
        self.tree_stack.setMinimumHeight(120)
        self.tree_stack.addWidget(self.empty)
        self.tree_stack.addWidget(self.tree)
        top.lay.addWidget(self.tree_stack, 1)
        self.status = StatusLine()
        top.lay.addWidget(self.status)
        workspace = QSplitter(Qt.Orientation.Vertical)
        workspace.setChildrenCollapsible(False)
        workspace.setHandleWidth(8)
        workspace.addWidget(top)
        self.lay.setContentsMargins(24, 22, 24, 20)
        self.lay.setSpacing(12)

        bottom = field_card(tr('Správce souborů'))
        bottom.lay.setSpacing(6)
        tb = QHBoxLayout()
        tb.setSpacing(4)
        self.b_back = _tool(tr('Zpět'), self.go_back, ico="nav_back")
        self.b_fwd = _tool(tr('Vpřed'), self.go_forward, ico="nav_fwd")
        self.b_up = _tool(tr('Nahoru'), self.go_up, ico="nav_up")
        for b in (self.b_back, self.b_fwd, self.b_up):
            tb.addWidget(b)
        tb.addWidget(self._vsep())
        self.v_det = _tool(tr('Podrobnosti'), lambda: self.set_view(0), True, "view_det")
        self.v_cmp = _tool(tr('Kompaktní'), lambda: self.set_view(1), True, "view_cmp")
        self.v_ico = _tool(tr('Ikony'), lambda: self.set_view(2), True, "view_ico")
        for b in (self.v_det, self.v_cmp, self.v_ico):
            tb.addWidget(b)
        tb.addWidget(self._vsep())
        self.b_new = _tool(tr('Nová složka'), self.new_folder, ico="folder_plus")
        tb.addWidget(self.b_new)
        self.b_hidden = _tool(tr('Skryté'), self.toggle_hidden, True, "eye_off")
        tb.addWidget(self.b_hidden)
        tb.addStretch()
        self.b_add = btn(tr('Přidat na disk'), "plus", "Primary", self.add_selected)
        tb.addWidget(self.b_add)
        self._tbtn = [self.b_back, self.b_fwd, self.b_up, self.v_det, self.v_cmp, self.v_ico, self.b_new, self.b_hidden]
        self._add_text = tr('Přidat na disk')
        self._compact_on = False
        toolbar = QFrame()
        toolbar.setObjectName("DataToolbar")
        toolbar.setStyleSheet(f"#DataToolbar{{background:{T['surface2']};border:1px solid {T['border']};border-radius:9px;}}")
        tb.setContentsMargins(5, 4, 5, 4)
        toolbar.setLayout(tb)
        bottom.lay.addWidget(toolbar)

        crumb_row = QHBoxLayout()
        crumb_row.setSpacing(4)
        self.crumbs = QFrame()
        self.crumbs.setObjectName("DataBreadcrumbs")
        self.crumbs.setStyleSheet(f"#DataBreadcrumbs{{background:{T['surface2']};border:1px solid {T['border']};border-radius:8px;}}")
        self.crumb_lay = QHBoxLayout(self.crumbs)
        self.crumb_lay.setContentsMargins(4, 0, 4, 0)
        self.crumb_lay.setSpacing(0)
        crumb_row.addWidget(self.crumbs, 1)
        self.path = QLineEdit()
        self.path.setVisible(False)
        self.path.returnPressed.connect(lambda: (self.navigate(self.path.text()), self._edit_path(False)))
        crumb_row.addWidget(self.path, 1)
        self.b_edit = _tool(tr('Upravit cestu'), lambda: self._edit_path(not self.path.isVisible()), ico="pencil")
        self.b_edit.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.b_edit.setMinimumWidth(30)
        crumb_row.addWidget(self.b_edit)
        bottom.lay.addLayout(crumb_row)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        self.side = QListWidget()
        self.side.setMinimumWidth(130)
        self.side.setMaximumWidth(240)
        self.side.setFrameShape(QFrame.Shape.NoFrame)
        self.side.setIconSize(QSize(20, 20))
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side.setUniformItemSizes(False)
        self.side.setStyleSheet(f"QListWidget{{background:{T['surface2']};border-radius:8px;}}"
                                "QListWidget::item{padding:4px 6px;border-radius:6px;}")
        self.side.itemClicked.connect(self._side_clicked)
        split.addWidget(self.side)

        self.model = DolphinModel(self)
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.AllDirs)
        self.model.setRootPath("/")
        self.model.setIconProvider(self.model.iconProvider())

        self.det = QTreeView()
        self.det.setModel(self.model)
        self.det.setIconSize(QSize(24, 24))
        self.det.setAlternatingRowColors(True)
        self.det.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.det.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.det.setSortingEnabled(True)
        self.det.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.det.setUniformRowHeights(True)
        self.det.setDragEnabled(True)
        self.det.setRootIsDecorated(False)
        self.det.setItemsExpandable(False)
        self.det.setColumnHidden(2, True)
        self.det.setStyleSheet(f"QTreeView{{background:{T['surface']};alternate-background-color:{T['surface2']};"
                               f"border:1px solid {T['border']};border-radius:8px;}}"
                               "QTreeView::item{height:32px;}")
        h = self.det.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.det.setColumnWidth(1, 125)
        self.det.setColumnWidth(3, 165)
        self.det.doubleClicked.connect(self._open)

        self.lst = QListView()
        self.lst.setModel(self.model)
        self.lst.setSelectionModel(self.det.selectionModel())
        self.lst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lst.setDragEnabled(True)
        self.lst.setUniformItemSizes(True)
        self.lst.setSpacing(4)
        self.lst.setStyleSheet(f"QListView{{background:{T['surface']};border:1px solid {T['border']};border-radius:8px;}}")
        self.lst.setResizeMode(QListView.ResizeMode.Adjust)
        self.lst.setWrapping(True)
        self.lst.doubleClicked.connect(self._open)

        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(240)
        self.stack.addWidget(self.det)
        self.stack.addWidget(self.lst)
        split.addWidget(self.stack)
        split.setStretchFactor(1, 1)
        split.setMinimumHeight(220)
        split.setSizes([210, 600])
        bottom.lay.addWidget(split, 1)
        self.fs_status = label("", "Muted")
        bottom.lay.addWidget(self.fs_status)
        workspace.addWidget(bottom)
        workspace.setStretchFactor(0, 1)
        workspace.setStretchFactor(1, 2)
        workspace.setSizes([280, 480])
        workspace.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.lay.addWidget(workspace, 1)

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
        self.side_lay.addWidget(label(tr('Struktura disku'), "H2"))
        self.side_capacity = label("", "Muted", wrap=True)
        self.side_lay.addWidget(self.side_capacity)
        self.go = btn(tr('Vypálit disk'), "burn", "Primary", self.start)
        self.save = btn(tr('Uložit jako ISO…'), "disc", None, self.save_iso)
        self.make_job_bar(self.go, self.save)
        # JobPage adds a trailing stretch; this workspace should fill the viewport.
        self.lay.takeAt(self.lay.count() - 1)
        self.size = 0
        self._trunc = False
        core.drives_changed.connect(self.drive.set_drives)
        self.drive.set_drives(core.drives)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.build_sidebar()
        self.set_view(0)
        self.navigate(HOME)
        self.recalc()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "_tbtn") and hasattr(self, "side"):
            self._set_compact(self.width() < 1400)

    def _set_compact(self, on):
        if on == self._compact_on:
            return
        self._compact_on = on
        style = Qt.ToolButtonStyle.ToolButtonIconOnly if on else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        for b in self._tbtn:
            b.setToolButtonStyle(style)
        self.b_add.setText("" if on else self._add_text)
        self.b_add.setToolTip(self._add_text)
        self.det.setColumnHidden(3, on)
        self.side.setMaximumWidth(190 if on else 240)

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
            b.setObjectName("Ghost")
            b.setToolTip(pp)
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
            if name.strip() in (".", "..") or os.path.basename(name.strip()) != name.strip():
                self.toast(tr('Název složky:'), "warn")
                return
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

    def pick_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr('Vyberte soubory'), self._cur)
        if files:
            self.add_paths(files)

    def pick_dir(self):
        p = QFileDialog.getExistingDirectory(self, tr('Vyberte složku'), self._cur)
        if p:
            self.add_paths([p])

    def _tree_menu(self, pos):
        if not self.tree.selectedItems():
            return
        m = QMenu(self)
        m.addAction(app_icon("trash", None, 18), tr('Odebrat z disku'), self.remove_selected)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _type_text(self, path, isd):
        if isd:
            return tr('Složka')
        t = QMimeDatabase().mimeTypeForFile(path, QMimeDatabase.MatchMode.MatchExtension).comment()
        return t or tr('Soubor')

    def refresh_tree(self):
        self.tree.clear()
        self._nodes = 0
        self._trunc = False
        ip = self.model.iconProvider()
        for p in self.roots:
            isd = os.path.isdir(p)
            it = QTreeWidgetItem([os.path.basename(p.rstrip(os.sep)) or p, "", self._type_text(p, isd)])
            it.setData(0, Qt.ItemDataRole.UserRole, p)
            it.setToolTip(0, p)
            it.setIcon(0, ip.icon(QFileInfo(p)))
            self.tree.addTopLevelItem(it)
            if isd:
                total = self._fill(it, p, 0)
                it.setText(1, ("≥ " if self._trunc else "") + _size_text(total))
            else:
                try:
                    it.setText(1, _size_text(os.path.getsize(p)))
                except OSError:
                    pass
        self.tree.expandToDepth(0)
        self.tree_stack.setCurrentIndex(1 if self.roots else 0)
        self.clear_btn.setEnabled(bool(self.roots))

    def _fill(self, parent, path, depth):
        """Naplní větev a vrátí součet velikostí souborů (u zkrácených větví přibližně)."""
        total = 0
        if depth > 6 or self._nodes > 900:
            self._trunc = True
            return total
        try:
            entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
        except OSError:
            return total
        ip = self.model.iconProvider()
        for e in entries:
            if e.name.startswith('.'):
                continue
            self._nodes += 1
            isd = e.is_dir(follow_symlinks=False)
            child = QTreeWidgetItem([e.name, "", self._type_text(e.path, isd)])
            child.setToolTip(0, e.path)
            child.setIcon(0, ip.icon(QFileInfo(e.path)))
            parent.addChild(child)
            if isd:
                sub = self._fill(child, e.path, depth + 1)
                child.setText(1, _size_text(sub))
                total += sub
            else:
                try:
                    sz = e.stat().st_size
                    child.setText(1, _size_text(sz))
                    total += sz
                except OSError:
                    pass
            if self._nodes > 900:
                self._trunc = True
                parent.addChild(QTreeWidgetItem(["…", "", tr('Další položky skryty')]))
                return total
        return total

    def _update_capacity(self, *_):
        cap = self.medium.currentData() or 1
        used = self.size
        self.capbar.setValue(min(1000, int(1000 * used / cap)))
        self.capbar.setToolTip(f"{_size_text(used)} / {_size_text(cap)} ({used / cap:.0%})")
        over = used > cap
        col = T["danger"] if over else (T["warn"] if used > cap * 0.9 else T["accent"])
        self.capbar.setStyleSheet(f"QProgressBar::chunk{{background:{col};border-radius:5px;}}")
        n = len(self.roots)
        if hasattr(self, "side_capacity"):
            self.side_capacity.setText(f"{self.medium.currentText()}\n{_size_text(used)} / {_size_text(cap)} · {used / cap:.0%}")
        if n:
            self.summary.setText(tr('{used} z {cap} · {n} položek').format(used=_size_text(used), cap=_size_text(cap), n=n))
        else:
            self.summary.setText(tr('Disk je zatím prázdný'))

    def recalc(self, *_):
        items = list(self.roots)
        gen = self._gen = getattr(self, "_gen", 0) + 1

        def done(n):
            if gen != self._gen:
                return
            self.size = n
            self._update_capacity()
            lvl, text = burner.check_media(self.drive.current_drive(), int(n * 1.03) + 1048576) if items else ("info", tr('Přidejte soubory nebo složky.'))
            self.status.set(lvl if lvl != "info" else "info", text)
            self.go.setEnabled(bool(items) and lvl == "ok" and not self.core.busy())
            self.save.setEnabled(bool(items) and not self.core.busy())
        def failed(msg):
            if gen == self._gen:
                self.status.set("error", msg)
                self.go.setEnabled(False)
                self.save.setEnabled(False)
        if items:
            self.go.setEnabled(False)
            self.save.setEnabled(False)
            run_async(mkiso.items_size, items, on_done=done, on_error=lambda msg: failed(msg))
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
