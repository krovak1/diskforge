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
