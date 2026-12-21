"""UI balíček: kompatibilní importy PyQt6 a opravy stylu (šipky rozbalovacích menu)."""
import os
import tempfile

from PyQt6 import QtWidgets as _QtWidgets

if not hasattr(_QtWidgets, "QFileSystemModel"):
    from PyQt6.QtGui import QFileSystemModel as _QFileSystemModel
    _QtWidgets.QFileSystemModel = _QFileSystemModel

from . import theme as _theme  # noqa: E402

_orig_stylesheet = _theme.stylesheet


def _arrow(name, d, color):
    folder = os.path.join(tempfile.gettempdir(), "diskforge-ui")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{name}-{color.lstrip('#')}.svg")
    if not os.path.exists(path):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">'
               f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" '
               'stroke-linejoin="round"/></svg>')
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
    return path.replace("\\", "/")


def _stylesheet_with_arrows():
    t = _theme.T
    col = t.get("muted", "#8a94a3")
    down = _arrow("down", "M3.5 6l4.5 4.5L12.5 6", col)
    up = _arrow("up", "M3.5 10l4.5-4.5L12.5 10", col)
    extra = f"""
QComboBox {{ padding-right: 30px; min-height: 20px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 28px; border: none; }}
QComboBox::down-arrow {{ image: url({down}); width: 14px; height: 14px; }}
QComboBox:on {{ border: 1px solid {t['accent']}; }}
QSpinBox {{ padding-right: 30px; }}
QSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 24px; border: none; }}
QSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 24px; border: none; }}
QSpinBox::up-arrow {{ image: url({up}); width: 12px; height: 12px; }}
QSpinBox::down-arrow {{ image: url({down}); width: 12px; height: 12px; }}
"""
    return _orig_stylesheet() + extra


_theme.stylesheet = _stylesheet_with_arrows


# ---- responzivní chování všech stránek -------------------------------------------------
from PyQt6.QtCore import Qt as _Qt  # noqa: E402
from PyQt6.QtWidgets import QComboBox as _QComboBox, QLabel as _QLabel, QWidget as _QWidget  # noqa: E402
from . import common as _common  # noqa: E402

_page_init = _common.Page.__init__
_page_field = _common.Page.field


def _responsive_init(self, *a, **k):
    _page_init(self, *a, **k)
    self.scroll.setHorizontalScrollBarPolicy(_Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    if getattr(self, "side_lay", None) is not None:
        self.side_lay.setContentsMargins(22, 30, 28, 24)       # vpravo mezera od okraje okna


def _responsive_field(self, text, widget):
    """Rozbalovací pole v pravém panelu se musí umět zúžit, jinak panel přeteče přes okraj okna."""
    boxes = [widget] if isinstance(widget, _QComboBox) else widget.findChildren(_QComboBox)
    for cb in boxes:
        cb.setSizeAdjustPolicy(_QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(6)
    return _page_field(self, text, widget)


def _wrap_panel_labels(self):
    """Dlouhé popisky (např. u přepínačů) se zalomí; jinak jejich šířka roztáhne celý panel přes okraj okna."""
    panel = getattr(self, "panel", None)
    if panel is None:
        return
    for lb in panel.findChildren(_QLabel):
        if lb.text() and not lb.wordWrap():
            lb.setWordWrap(True)
            lb.setMinimumWidth(0)


def _responsive_resize(self, e):
    _QWidget.resizeEvent(self, e)
    panel = getattr(self, "panel", None)
    if panel is not None:
        panel.setFixedWidth(290 if self.width() < 1000 else _common.SIDE_WIDTH)
        _wrap_panel_labels(self)


_common.Page.__init__ = _responsive_init
_common.Page.field = _responsive_field
_common.Page.resizeEvent = _responsive_resize
