"""Barvy, ikony a styl aplikace (stejný vzhled jako Strážce a Čistič)."""
from functools import lru_cache

from PyQt6.QtCore import Qt, QByteArray, QRectF
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor
from PyQt6.QtSvg import QSvgRenderer

THEMES = {
    "dark": {
        "bg": "#0d1014", "side": "#11151a", "surface": "#161b21", "surface2": "#1c222a",
        "hover": "#232a33", "border": "#262d36", "text": "#e8ebf0", "muted": "#8a94a3",
        "accent": "#14b8a6", "accent2": "#0ea5e9", "accent_text": "#04211e",
        "ok": "#22c55e", "warn": "#f59e0b", "danger": "#ef4444", "info": "#3b82f6",
        "shadow": "#000000",
    },
    "light": {
        "bg": "#f3f5f8", "side": "#ffffff", "surface": "#ffffff", "surface2": "#f0f3f6",
        "hover": "#e8edf2", "border": "#dde3ea", "text": "#141a22", "muted": "#5f6b7a",
        "accent": "#0d9488", "accent2": "#0284c7", "accent_text": "#ffffff",
        "ok": "#16a34a", "warn": "#d97706", "danger": "#dc2626", "info": "#2563eb",
        "shadow": "#8090a0",
    },
    # Světlý „Mušle“: perleťový podklad, tmavě modrofialová skořápka, duhový lesk perleti
    "mussel": {
        "bg": "#f4f2f8", "side": "#ece9f4", "surface": "#ffffff", "surface2": "#f4f1f9",
        "hover": "#e8e3f2", "border": "#ddd7e8", "text": "#1c1e35", "muted": "#6a6782",
        "accent": "#3d4a8f", "accent2": "#7b5aa6", "accent_text": "#ffffff",
        "ok": "#17876a", "warn": "#c07812", "danger": "#c0334f", "info": "#3a6ccf",
        "shadow": "#9b90b5",
        "nacre": True,
    },
}

T = dict(THEMES["dark"])


LIGHT = False
THEME_NAMES = {"dark": "Tmavý", "light": "Světlý", "mussel": "Mušle"}


def set_theme(name):
    global LIGHT
    T.clear()
    T.update(THEMES.get(name, THEMES["dark"]))
    LIGHT = name in ("light", "mussel")
    _render.cache_clear()


# 24×24 tahové ikony (vlastní kresba)
ICONS = {
    "home": '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h5v-6h3v6h5V10"/>',
    "scan": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "update": '<path d="M20 12a8 8 0 1 1-2.4-5.7L20 8.5"/><path d="M20 3.5v5h-5"/>',
    "shield": '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8 7.5 9.5 4.4-1.5 7.5-4.9 7.5-9.5V6z"/>',
    "shieldcheck": '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8 7.5 9.5 4.4-1.5 7.5-4.9 7.5-9.5V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    "box": '<path d="M3.5 7.5 12 3.5l8.5 4v9L12 20.5l-8.5-4z"/><path d="M3.5 7.5 12 11.5l8.5-4M12 11.5v9"/>',
    "tools": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>',
    "log": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.75" cy="6.5" r=".9"/><circle cx="4.75" cy="12" r=".9"/><circle cx="4.75" cy="17.5" r=".9"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>',
    "bolt": '<path d="M13 2.5 4.5 13.5H11l-1 8 8.5-11H12z"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16v4"/>',
    "folder": '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z"/>',
    "usb": '<rect x="7" y="10" width="10" height="11" rx="2"/><path d="M9 10V3h6v7M10.5 6h.01M13.5 6h.01"/>',
    "file": '<path d="M6 2.5h8.5L19 7v14.5H6z"/><path d="M14 2.5V7h5"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "alert": '<path d="M12 3.5 2.5 20h19z"/><path d="M12 10v4.5M12 17.2h.01"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.7h.01"/>',
    "play": '<path d="M7 4.5v15l12-7.5z"/>',
    "pause": '<path d="M8 5v14M16 5v14"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
    "trash": '<path d="M4 6.5h16M9.5 6.5V4h5v2.5M6 6.5l1 14h10l1-14"/>',
    "restore": '<path d="M3.5 4.5v5h5"/><path d="M4 9.5A8.5 8.5 0 1 1 3.5 13"/>',
    "send": '<path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "database": '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.8"/><path d="M4.5 5.5v13c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8v-13M4.5 12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8"/>',
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    "flask": '<path d="M9.5 3h5M10 3v6l-5.5 10a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3"/><path d="M7.5 15h9"/>',
    "wrench": '<path d="M14.5 6.5a4 4 0 0 0 5 5L12 19a2.1 2.1 0 0 1-3-3z"/><path d="M14.5 6.5 17 4l3 3-2.5 2.5"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "power": '<path d="M12 3v8"/><path d="M6.5 6.5a7.5 7.5 0 1 0 11 0"/>',
    "wifi": '<path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19.2" r=".9"/>',
    "ethernet": '<rect x="4" y="9" width="16" height="11" rx="2"/><path d="M8 9V5.5h8V9M8 13v3M11 13v3M14 13v3M17 13v3"/>',
    "camera": '<rect x="2.5" y="6.5" width="13" height="11" rx="2"/><path d="m15.5 10.5 6-3.5v10l-6-3.5"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>',
    "firewall": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M3 9.3h18M3 14.7h18M9 4v5.3M15 4v5.3M6 9.3v5.4M12 9.3v5.4M18 9.3v5.4M9 14.7V20M15 14.7V20"/>',
    "spy": '<circle cx="7" cy="15" r="3.2"/><circle cx="17" cy="15" r="3.2"/><path d="M10.2 15h3.6M2.5 11h19M5 11l2-6h10l2 6"/>',
    "score": '<path d="M4 18a8 8 0 1 1 16 0"/><path d="m12 18 4-5"/><circle cx="12" cy="18" r="1.2"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.5 9.5h5v5h-5zM9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
}

ICONS.update({
    "disc": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.6"/><path d="M5.6 8.3A7.2 7.2 0 0 1 9 5.2"/>',
    "burn": '<path d="M12 21a6 6 0 0 0 6-6c0-3-2-5-3.5-7-.4 1.6-1.3 2.6-2.5 3 .3-2.6-.8-5.6-3-8-.2 3.2-3.5 5.2-3.5 9.5A6 6 0 0 0 12 21z"/>',
    "copy": '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5V5A1.5 1.5 0 0 0 14 3.5H5A1.5 1.5 0 0 0 3.5 5v9A1.5 1.5 0 0 0 5 15.5h3.5"/>',
    "eject": '<path d="M5 15.5 12 6l7 9.5z"/><path d="M5 19.5h14"/>',
    "library": '<rect x="3.5" y="4" width="4.5" height="16" rx="1"/><rect x="10" y="4" width="4.5" height="16" rx="1"/><path d="m16.5 6.5 4 1-3 12.5-4-1z"/>',
    "hash": '<path d="M9 4 7.5 20M16.5 4 15 20M4.5 9h16M3.5 15h16"/>',
    "download": '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
    "erase": '<path d="m7 20-3.5-3.5a1.5 1.5 0 0 1 0-2.1L13 5a1.5 1.5 0 0 1 2.1 0l4.5 4.5a1.5 1.5 0 0 1 0 2.1L11 20z"/><path d="M8 11.5l5 5M11 20h9"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "convert": '<path d="M4 8h13M13.5 4.5 17 8l-3.5 3.5M20 16H7M10.5 12.5 7 16l3.5 3.5"/>',
    "data": '<path d="M12 3.5 4 7.5v9l8 4 8-4v-9z"/><path d="M4 7.5l8 4 8-4M12 11.5v9"/>',
    "audio": '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
    "audiorip": '<path d="M9 15V5l9-2v10"/><circle cx="6.5" cy="15" r="2.5"/><circle cx="15.5" cy="13" r="2.5"/><path d="M12 19.5v2m0 0 -2-2m2 2 2-2"/>',
    "video": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18M3 15h18M8 5v14M16 5v14"/>',
    "dvdrip": '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="m10.5 8.2 4 2.3-4 2.3zM8 20h8M12 16.5V20"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
})

# barvy ikon v postranním menu (každá položka svou barvou – jako v Linux Store)
NAV_COLORS = {
    "home": "#14b8a6", "disc": "#3b82f6", "download": "#22c55e", "burn": "#f97316", "copy": "#a855f7",
    "library": "#eab308", "tools": "#06b6d4", "log": "#ec4899", "settings": "#94a3b8",
    "data": "#f43f5e", "audio": "#d946ef", "audiorip": "#38bdf8", "video": "#ef4444", "dvdrip": "#84cc16",
}


def nav_color(name):
    c = QColor(NAV_COLORS.get(name, T.get("accent", "#14b8a6")))
    if LIGHT:                    # na světlém podkladu trochu tmavší, ať je ikona dobře vidět
        c = c.darker(118)
    return c.name()


@lru_cache(maxsize=512)
def _render(name, color, size, stroke):
    body = ICONS.get(name, ICONS["info"])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p, QRectF(0, 0, size * 2, size * 2))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def pixmap(name, color=None, size=20, stroke=1.8):
    return _render(name, color or T["text"], size, stroke)


def icon(name, color=None, size=20, stroke=1.8):
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, stroke))
    return ic


def qc(key, alpha=None):
    c = QColor(T.get(key, key))
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def stylesheet():
    t = T
    extra = ""
    if t.get("nacre"):
        extra = f"""
#Sidebar {{ background: qlineargradient(x1:0,y1:0,x2:0.4,y2:1, stop:0 #f3effa, stop:0.45 #e9eef8, stop:0.8 #f1eaf3, stop:1 #ebe8f5);
    border-right: 1px solid {t['border']}; }}
#Root {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #f6f3fa, stop:0.5 #f2f4f9, stop:1 #f6f1f6); }}
#Card {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #ffffff, stop:1 #fbf9fe); }}
QPushButton#Primary {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #2f3a78, stop:0.55 {t['accent']}, stop:1 {t['accent2']}); }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {t['accent']}, stop:0.5 #6d8fd0, stop:1 {t['accent2']}); }}
"""
    return f"""
* {{ font-family: "Inter", "Noto Sans", "Cantarell", "DejaVu Sans", sans-serif; }}
QWidget {{ color: {t['text']}; font-size: 13px; }}
QMainWindow, #Root {{ background: {t['bg']}; }}
#Sidebar {{ background: {t['side']}; border-right: 1px solid {t['border']}; }}
#Brand {{ font-size: 18px; font-weight: 700; letter-spacing: .3px; }}
#BrandSub {{ color: {t['muted']}; font-size: 11px; }}
QLabel#H1 {{ font-size: 26px; font-weight: 700; }}
QLabel#H2 {{ font-size: 17px; font-weight: 650; }}
QLabel#H3 {{ font-size: 14px; font-weight: 650; }}
QLabel#Muted, QLabel[muted="true"] {{ color: {t['muted']}; }}
QLabel#Big {{ font-size: 34px; font-weight: 750; }}
#Card {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 14px; }}
#SidePanel {{ background: {t['side']}; border-left: 1px solid {t['border']}; }}
#Card2 {{ background: {t['surface2']}; border: 1px solid {t['border']}; border-radius: 12px; }}
#Hero {{ border-radius: 18px; border: 1px solid {t['border']}; }}
QPushButton {{ background: {t['surface2']}; border: 1px solid {t['border']}; border-radius: 9px;
    padding: 8px 16px; font-weight: 600; }}
QPushButton:hover {{ background: {t['hover']}; }}
QPushButton:pressed {{ background: {t['border']}; }}
QPushButton:disabled {{ color: {t['muted']}; }}
QPushButton#Primary {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {t['accent']}, stop:1 {t['accent2']});
    color: white; border: none; }}
QPushButton#Primary:hover {{ background: {t['accent']}; }}
QPushButton#Primary:disabled {{ background: {t['border']}; color: {t['muted']}; }}
QPushButton#Danger {{ background: {t['danger']}; color: white; border: none; }}
QPushButton#Ghost {{ background: transparent; border: none; color: {t['accent']}; padding: 6px 8px; }}
QPushButton#Ghost:hover {{ background: {t['hover']}; }}
QPushButton#Fix {{ background: transparent; border: 1px solid {t['accent']}; color: {t['accent']}; padding: 6px 14px; }}
QPushButton#Fix:hover {{ background: {t['accent']}; color: white; }}
QLineEdit, QComboBox, QSpinBox, QTimeEdit, QPlainTextEdit, QTextEdit {{
    background: {t['surface2']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 6px 9px;
    selection-background-color: {t['accent']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QTimeEdit:focus {{ border: 1px solid {t['accent']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {t['surface']}; border: 1px solid {t['border']};
    selection-background-color: {t['hover']}; selection-color: {t['text']}; outline: 0; }}
QPlainTextEdit#Console {{ font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace; font-size: 12px; }}
QTableWidget, QTreeWidget, QListWidget {{ background: {t['surface']}; border: 1px solid {t['border']};
    border-radius: 10px; gridline-color: transparent; alternate-background-color: {t['surface2']};
    selection-background-color: {t['hover']}; selection-color: {t['text']}; outline: 0; }}
QTableWidget::item, QListWidget::item {{ padding: 6px; border: none; }}
QHeaderView::section {{ background: {t['surface']}; color: {t['muted']}; border: none;
    border-bottom: 1px solid {t['border']}; padding: 8px 6px; font-weight: 600; font-size: 12px; }}
QTableCornerButton::section {{ background: {t['surface']}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['border']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QCheckBox {{ spacing: 9px; }}
QCheckBox, QRadioButton {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 10px; }}
QCheckBox::indicator {{ border: 2px solid {t['muted']}; border-radius: 5px; background: transparent; }}
QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
QRadioButton::indicator {{ border: 2px solid {t['muted']}; background: transparent; }}
QRadioButton::indicator:checked {{ border: 2px solid {t['accent']};
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {t['accent']}, stop:0.55 {t['accent']}, stop:0.65 transparent); }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {t['muted']}; padding: 9px 16px; margin-right: 4px;
    border-bottom: 2px solid transparent; font-weight: 600; }}
QTabBar::tab:selected {{ color: {t['text']}; border-bottom: 2px solid {t['accent']}; }}
QTabBar::tab:hover {{ color: {t['text']}; }}
QToolTip {{ background: {t['surface2']}; color: {t['text']}; border: 1px solid {t['border']}; padding: 6px; border-radius: 6px; }}
QMenu {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t['hover']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 5px 8px; }}
QProgressBar {{ background: {t['surface2']}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 4px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {t['accent']}, stop:1 {t['accent2']}); }}
QDialog {{ background: {t['bg']}; }}
QMessageBox {{ background: {t['bg']}; }}
""" + extra
