"""Vytvoří diskforge.ico z ikony aplikace (spouští se při sestavení pro Windows)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, root)
from PyQt6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from diskforge_app.ui.main_window import app_icon  # noqa: E402

app = QApplication([])
sizes = [16, 24, 32, 48, 64, 128, 256]
pngs = []
for s in sizes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    app_icon(s).pixmap(s, s).save(buf, "PNG")
    pngs.append(bytes(ba))
out = os.path.join(os.path.dirname(__file__), "diskforge.ico")
head = b"\0\0\1\0" + len(sizes).to_bytes(2, "little")
off = 6 + 16 * len(sizes)
dirs, data = b"", b""
for s, p in zip(sizes, pngs):
    dirs += bytes([s % 256, s % 256, 0, 0]) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little") \
        + len(p).to_bytes(4, "little") + (off + len(data)).to_bytes(4, "little")
    data += p
open(out, "wb").write(head + dirs + data)
print("OK", out, len(head + dirs + data))
