"""Hlavní okno, systémová lišta a příkazy z příkazové řádky / správce souborů."""
import os

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QMainWindow, QMenu, QStackedWidget,
                             QSystemTrayIcon, QVBoxLayout, QWidget)

from ..config import APP_NAME, VERSION
from ..i18n import tr
from .core import Core
from .dialogs import confirm
from .pages2 import AudioBurnPage, AudioRipPage, VideoPage
from .dvdpage import DvdRipPage
from .datapage import DataPage
from .pages import (BurnPage, CopyPage, LibraryPage, LogPage, MountsPage, OverviewPage, RipPage, SettingsPage,
                    ToolsPage, img_filter)
from .theme import T, icon, set_theme as apply_theme, stylesheet
from .widgets import NavButton, Toast, label

APP_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2dd4bf"/><stop offset="1" stop-color="#0284c7"/></linearGradient>
<linearGradient id="gl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".38"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>
<rect x="6" y="6" width="116" height="116" rx="28" fill="url(#bg)"/><rect x="6" y="6" width="116" height="58" rx="28" fill="url(#gl)"/>
<circle cx="64" cy="64" r="38" fill="#fff" fill-opacity=".9"/><circle cx="64" cy="64" r="28" fill="none" stroke="#0e7490" stroke-opacity=".25" stroke-width="2"/>
<path d="M33 54a33 33 0 0 1 20-20" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/>
<circle cx="64" cy="64" r="11" fill="#0d7a8a"/><circle cx="64" cy="64" r="4.5" fill="#e6fbff"/></svg>"""


def app_icon(size=128):
    r = QSvgRenderer(QByteArray(APP_SVG.encode()))
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p, QRectF(0, 0, size, size))
    p.end()
    return QIcon(pm)


PAGES = [
    ("home", tr('Přehled'), OverviewPage),
    ("disc", tr('Virtuální disky'), MountsPage),
    ("download", tr('Vytvořit obraz'), RipPage),
    ("burn", tr('Vypálit obraz'), BurnPage),
    ("data", tr('Datový disk'), DataPage),
    ("audio", tr('MP3 → Audio CD'), AudioBurnPage),
    ("audiorip", tr('Audio CD → MP3'), AudioRipPage),
    ("video", tr('MP4 → DVD Video'), VideoPage),
    ("dvdrip", tr('DVD → MP4'), DvdRipPage),
    ("copy", tr('Kopie disku'), CopyPage),
    ("library", tr('Katalog'), LibraryPage),
    ("tools", tr('Nástroje'), ToolsPage),
    ("log", tr('Protokol'), LogPage),
    ("settings", tr('Nastavení'), SettingsPage),
]


class MainWindow(QMainWindow):
    def __init__(self, core: Core, start_hidden=False):
        super().__init__()
        self.core = core
        self.quitting = False
        self.current = "home"
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(980, 640)
        self._fit_to_screen()
        self._build()
        self._tray()
        core.toast.connect(self.show_toast)
        core.navigate.connect(self.go)
        core.busy_changed.connect(self._busy)
        core.job_progress.connect(self._progress)
        core.mounts_changed.connect(self._mounts)
        core.start_polling()
        if not start_hidden:
            self.show()

    def _fit_to_screen(self):
        """Výchozí velikost podle obrazovky (na 1920×1080 asi 1690×980), vystředit."""
        scr = QApplication.primaryScreen()
        if scr is None:
            self.resize(1360, 860)
            return
        g = scr.availableGeometry()
        w = max(980, min(1700, int(g.width() * 0.88)))
        h = max(640, min(1000, int(g.height() * 0.92)))
        self.resize(w, h)
        self.move(g.x() + (g.width() - w) // 2, g.y() + (g.height() - h) // 2)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        sb = getattr(self, "sidebar", None)
        if sb is not None:
            sb.setFixedWidth(250 if self.width() >= 1250 else 214)

    def _build(self):
        root = QWidget()
        root.setObjectName("Root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(250 if self.width() >= 1250 else 214)
        self.sidebar = side
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 20, 14, 16)
        sl.setSpacing(2)
        brand = QHBoxLayout()
        from PyQt6.QtWidgets import QLabel
        logo = QLabel()
        logo.setPixmap(app_icon(46).pixmap(46, 46))
        brand.addWidget(logo)
        bc = QVBoxLayout()
        bc.setSpacing(0)
        bc.addWidget(label(APP_NAME, "Brand"))
        bc.addWidget(label(tr('Virtuální mechanika a vypalování'), "BrandSub"))
        brand.addLayout(bc, 1)
        sl.addLayout(brand)
        sl.addSpacing(18)
        self.nav, self.pages = {}, {}
        self.stack = QStackedWidget()
        for key, title, cls in PAGES:
            b = NavButton(title, key)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            sl.addWidget(b)
            self.nav[key] = b
            page = cls(self.core, self)
            self.pages[key] = page
            self.stack.addWidget(page)
        sl.addStretch()
        self.side_status = label("", "BrandSub", wrap=True)
        sl.addWidget(self.side_status)
        sl.addWidget(label(tr('Verze {v}').format(v=VERSION), "BrandSub"))
        h.addWidget(side)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.go(self.current)
        self._mounts(self.core.mounts)

    def go(self, key):
        if key not in self.pages:
            return
        self.current = key
        for k, b in self.nav.items():
            b.setChecked(k == key)
        self.stack.setCurrentWidget(self.pages[key])
        self.pages[key].on_show()

    def change_theme(self, name):
        self.core.c.set("theme", name)
        apply_theme(name)
        QApplication.instance().setStyleSheet(stylesheet())
        self._build()
        self._tray_icons()
        for p in self.pages.values():
            p.on_busy(self.core.busy())

    def show_toast(self, text, kind="info"):
        Toast(self.centralWidget(), text, kind)

    def _busy(self, busy):
        for p in self.pages.values():
            p.on_busy(busy)
        if not busy:
            self.tray.setToolTip(APP_NAME)

    def _progress(self, frac, text):
        if frac is not None:
            self.tray.setToolTip(f"{APP_NAME} – {int(frac * 100)} %")

    def _mounts(self, lst):
        self.nav["disc"].set_badge(len(lst))
        self.side_status.setText(tr('Připojených obrazů: {n}').format(n=len(lst)))

    def _tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        self.tray_menu = QMenu()
        self._tray_icons()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(lambda r: self.bring_up() if r in (
            QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _tray_icons(self):
        m = self.tray_menu
        m.clear()
        m.addAction(icon("home"), tr('Otevřít DiskForge'), self.bring_up)
        m.addSeparator()
        m.addAction(icon("disc"), tr('Připojit obraz…'), self.pick_and_mount)
        m.addAction(icon("eject"), tr('Odpojit všechny obrazy'), self.core.unmount_all)
        m.addSeparator()
        m.addAction(icon("power"), tr('Ukončit'), self.quit_app)

    def pick_and_mount(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr('Vyberte obraz disku'), self.core.c.get("image_dir"), img_filter())
        self.core.mount_images(files)

    def bring_up(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def handle_args(self, a):
        """a: dict z příkazové řádky / druhé instance."""
        if a.get("mount"):
            self.core.mount_images(a["mount"])
            self.go("disc")
        if a.get("unmount_all"):
            self.core.unmount_all()
        if a.get("burn"):
            self.pages["burn"].set_image(a["burn"])
            self.go("burn")
        if a.get("burn_page"):
            self.go("burn")
        if a.get("rip"):
            self.go("download")
        if a.get("iso_folder"):
            t = self.pages["tools"]
            t.f_dir.setText(a["iso_folder"])
            t.f_label.setText(os.path.basename(a["iso_folder"].rstrip("/")))
            self.go("tools")
        if a.get("checksum"):
            self.pages["tools"].set_checksum_file(a["checksum"])
            self.go("tools")
        if not a.get("tray_only"):
            self.bring_up()

    def closeEvent(self, e):
        if not self.quitting and self.core.c.get("tray_on_close") and QSystemTrayIcon.isSystemTrayAvailable():
            e.ignore()
            self.hide()
        else:
            self.quit_app(e)

    def quit_app(self, event=None):
        if self.core.busy():
            if not confirm(self, tr('Ukončit aplikaci?'), tr('Právě probíhá úloha. Ukončení ji přeruší.'), tr('Ukončit'), danger=True):
                if event is not None:
                    event.ignore()
                return
            self.core.cancel_job()
            self.core.job.wait(5000)
        self.quitting = True
        if event is not None:
            event.accept()
        QApplication.quit()
