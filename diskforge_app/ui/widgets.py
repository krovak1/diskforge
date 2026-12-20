"""Vlastní widgety: animovaný disk, kruhový průběh, přepínač, dlaždice, karty, toast."""
import math

from PyQt6.QtCore import (Qt, QTimer, QPropertyAnimation, QEasingCurve, pyqtProperty, pyqtSignal,
                          QRectF, QPointF, QSize)
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QLinearGradient, QRadialGradient,
                         QPainterPath, QFont, QConicalGradient)
from PyQt6.QtWidgets import (QWidget, QFrame, QLabel, QVBoxLayout, QHBoxLayout, QPushButton,
                             QGraphicsDropShadowEffect, QSizePolicy, QAbstractButton)

from .theme import T, qc, pixmap, icon, nav_color
from ..i18n import tr


def shadow(w, blur=28, alpha=60, dy=6):
    e = QGraphicsDropShadowEffect(w)
    e.setBlurRadius(blur)
    e.setOffset(0, dy)
    e.setColor(qc("shadow", alpha))
    w.setGraphicsEffect(e)
    return w


def label(text, obj=None, wrap=False, muted=False):
    l = QLabel(text)
    if obj:
        l.setObjectName(obj)
    if muted:
        l.setProperty("muted", True)
    l.setWordWrap(wrap)
    return l


def hline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background:{T['border']};")
    return f


class Card(QFrame):
    def __init__(self, obj="Card", parent=None, pad=18, spacing=10):
        super().__init__(parent)
        self.setObjectName(obj)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(pad, pad, pad, pad)
        self.lay.setSpacing(spacing)



# ------------------------------------------------------------------ animovaný disk

class DiscWidget(QWidget):
    """Točící se disk: akcentová barva = připraveno, zelená = hotovo, oranžová = pozor, červená = chyba."""

    def __init__(self, size=150, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._state = "ok"
        self._phase = 0.0
        self._spin = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

    def set_state(self, state, spinning=False):
        self._state = state
        self._spin = spinning
        self.update()

    def _tick(self):
        self._phase = (self._phase + (0.07 if self._spin else 0.012)) % 1000
        if self.isVisible():
            self.update()

    def color(self):
        return {"ok": qc("accent"), "done": qc("ok"), "warn": qc("warn"), "danger": qc("danger"),
                "busy": qc("accent")}.get(self._state, qc("accent"))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        c = self.color()
        cx, cy = w / 2, h / 2
        pulse = (math.sin(self._phase * 2.0) + 1) / 2
        for i in range(3):                                    # pulzující záře
            r = w * (0.38 + 0.05 * i + 0.03 * pulse)
            g = QRadialGradient(QPointF(cx, cy), r)
            cc = QColor(c)
            cc.setAlpha(int(40 - i * 12 + pulse * 10))
            g.setColorAt(0.55, cc)
            cc2 = QColor(c)
            cc2.setAlpha(0)
            g.setColorAt(1.0, cc2)
            p.setBrush(QBrush(g))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), r, r)
        R = w * 0.33
        base = QLinearGradient(QPointF(cx - R, cy - R), QPointF(cx + R, cy + R))      # tělo disku
        base.setColorAt(0, c.lighter(135))
        base.setColorAt(1, c.darker(150))
        p.setBrush(QBrush(base))
        p.setPen(QPen(c.lighter(165), 1.5))
        p.drawEllipse(QPointF(cx, cy), R, R)
        sheen = QConicalGradient(QPointF(cx, cy), -self._phase * 120)                  # duhový lesk
        for pos, col in ((0.0, QColor(255, 255, 255, 120)), (0.12, QColor(255, 255, 255, 0)),
                         (0.38, QColor(120, 220, 255, 70)), (0.5, QColor(255, 255, 255, 110)),
                         (0.62, QColor(255, 255, 255, 0)), (0.88, QColor(255, 140, 220, 60)),
                         (1.0, QColor(255, 255, 255, 120))):
            sheen.setColorAt(pos, col)
        p.setBrush(QBrush(sheen))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), R * 0.97, R * 0.97)
        p.setBrush(Qt.BrushStyle.NoBrush)                                              # drážky
        p.setPen(QPen(QColor(255, 255, 255, 38), 1))
        for k in (0.82, 0.66, 0.5):
            p.drawEllipse(QPointF(cx, cy), R * k, R * k)
        hub = R * 0.3
        p.setBrush(qc("bg"))
        p.setPen(QPen(c.lighter(170), 1.5))
        p.drawEllipse(QPointF(cx, cy), hub, hub)
        p.setBrush(QColor(255, 255, 255, 60))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), hub * 0.42, hub * 0.42)
        if self._spin:                                                                  # rotující prstenec
            rr = w * 0.45
            cg = QConicalGradient(QPointF(cx, cy), -self._phase * 240)
            a = QColor(c)
            a.setAlpha(230)
            b = QColor(c)
            b.setAlpha(0)
            cg.setColorAt(0, a)
            cg.setColorAt(0.35, b)
            cg.setColorAt(1, b)
            p.setPen(QPen(QBrush(cg), 4, cap=Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        if self._state in ("done", "warn", "danger"):                                  # odznak stavu
            br = w * 0.13
            bx, by = cx + R * 0.82, cy + R * 0.82
            p.setBrush(QBrush(c))
            p.setPen(QPen(QColor(255, 255, 255, 220), 2))
            p.drawEllipse(QPointF(bx, by), br, br)
            pen = QPen(QColor("white"), br * 0.28, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            if self._state == "done":
                path = QPainterPath()
                path.moveTo(bx - br * 0.5, by)
                path.lineTo(bx - br * 0.12, by + br * 0.4)
                path.lineTo(bx + br * 0.52, by - br * 0.38)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
            elif self._state == "warn":
                p.drawLine(QPointF(bx, by - br * 0.5), QPointF(bx, by + br * 0.1))
                p.drawPoint(QPointF(bx, by + br * 0.5))
            else:
                d = br * 0.42
                p.drawLine(QPointF(bx - d, by - d), QPointF(bx + d, by + d))
                p.drawLine(QPointF(bx + d, by - d), QPointF(bx - d, by + d))
        p.end()


class RingProgress(QWidget):
    def __init__(self, size=210, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._value = 0.0
        self._target = 0.0
        self._indeterminate = True
        self._phase = 0
        self.center_text = ""
        self.sub_text = ""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

    def set_value(self, v):
        self._indeterminate = v is None
        if v is not None:
            self._target = max(0.0, min(1.0, v))
        self.update()

    def _tick(self):
        self._phase = (self._phase + 4) % 360
        self._value += (self._target - self._value) * 0.12
        if self.isVisible():
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        pw = 14 if w >= 150 else max(7, int(w * 0.085))
        m = pw
        r = QRectF(m, m, w - 2 * m, w - 2 * m)
        p.setPen(QPen(qc("surface2"), pw, cap=Qt.PenCapStyle.RoundCap))
        p.drawEllipse(r)
        g = QConicalGradient(r.center(), 90)
        g.setColorAt(0, qc("accent"))
        g.setColorAt(0.5, qc("accent2"))
        g.setColorAt(1, qc("accent"))
        p.setPen(QPen(QBrush(g), pw, cap=Qt.PenCapStyle.RoundCap))
        if self._indeterminate:
            p.drawArc(r, int((90 - self._phase) * 16), int(-80 * 16))
        else:
            span = int(-self._value * 360 * 16)
            if span:
                p.drawArc(r, 90 * 16, span)
        p.setPen(qc("text"))
        f = QFont(self.font())
        f.setPixelSize(int(w * 0.17))
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        txt = self.center_text or ("…" if self._indeterminate else f"{int(round(self._value * 100))} %")
        p.drawText(QRectF(0, w * 0.32, w, w * 0.25), Qt.AlignmentFlag.AlignCenter, txt)
        f.setPixelSize(max(9, int(w * 0.058)))
        f.setWeight(QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(qc("muted"))
        p.drawText(QRectF(10, w * 0.56, w - 20, w * 0.14), Qt.AlignmentFlag.AlignCenter, self.sub_text)
        p.end()

class Toggle(QAbstractButton):
    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 26)
        self._pos = 1.0 if checked else 0.0
        self.anim = QPropertyAnimation(self, b"pos", self)
        self.anim.setDuration(160)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on):
        self.anim.stop()
        self.anim.setStartValue(self._pos)
        self.anim.setEndValue(1.0 if on else 0.0)
        self.anim.start()

    def setCheckedSilently(self, on):
        self.blockSignals(True)
        self.setChecked(on)
        self._pos = 1.0 if on else 0.0
        self.blockSignals(False)
        self.update()

    def get_pos(self):
        return self._pos

    def set_pos(self, v):
        self._pos = v
        self.update()

    pos = pyqtProperty(float, get_pos, set_pos)

    def sizeHint(self):
        return QSize(46, 26)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        off = qc("border")
        on = qc("accent")
        c = QColor(int(off.red() + (on.red() - off.red()) * self._pos),
                   int(off.green() + (on.green() - off.green()) * self._pos),
                   int(off.blue() + (on.blue() - off.blue()) * self._pos))
        if not self.isEnabled():
            c.setAlpha(110)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(0, 0, 46, 26), 13, 13)
        p.setBrush(QColor("white"))
        x = 3 + self._pos * 20
        p.drawEllipse(QRectF(x, 3, 20, 20))
        p.end()

class SettingRow(QWidget):
    """Řádek nastavení: ikona, nadpis, popis, ovládací prvek vpravo."""

    def __init__(self, title, desc="", control=None, icon_name=None, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(14)
        if icon_name:
            ic = QLabel()
            ic.setPixmap(pixmap(icon_name, T["accent"], 22))
            ic.setFixedWidth(26)
            lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = label(title, "H3")
        col.addWidget(self.title)
        self.desc = label(desc, "Muted", wrap=True)
        col.addWidget(self.desc)
        self.desc.setVisible(bool(desc))
        lay.addLayout(col, 1)
        if control is not None:
            lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        self.control = control

# ------------------------------------------------------------------ navigace

class NavButton(QPushButton):
    def __init__(self, text, icon_name, parent=None):
        super().__init__(text.replace("&", "&&"), parent)
        self.icon_name = icon_name
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(38)
        self.badge = 0
        self._style()
        self.toggled.connect(lambda _: self._style())

    def set_badge(self, n):
        self.badge = n
        self.update()

    def _style(self):
        on = self.isChecked()
        self.setIcon(icon(self.icon_name, nav_color(self.icon_name), 20, 2.1 if on else 1.8))
        self.setIconSize(QSize(20, 20))
        self.setStyleSheet(
            f"QPushButton{{text-align:left;padding-left:18px;border:none;border-radius:10px;"
            f"background:{T['hover'] if on else 'transparent'};color:{T['text'] if on else T['muted']};"
            f"font-weight:{'700' if on else '600'};font-size:13.5px;}}"
            f"QPushButton:hover{{background:{T['hover']};color:{T['text']};}}")

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("accent"))
            p.drawRoundedRect(QRectF(0, 10, 4, self.height() - 20), 2, 2)
        if self.badge:
            txt = str(self.badge) if self.badge < 100 else "99+"
            r = QRectF(self.width() - 40, (self.height() - 20) / 2, 28, 20)
            p.setBrush(qc("danger"))
            p.drawRoundedRect(r, 10, 10)
            p.setPen(QColor("white"))
            f = QFont(self.font())
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)
        p.end()

# ------------------------------------------------------------------ dlaždice a karty

class Tile(QFrame):
    clicked = pyqtSignal()

    def __init__(self, icon_name, title, desc, color_key="accent", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(150)
        self.color_key = color_key
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 18)
        lay.setSpacing(6)
        self.ic = QLabel()
        self.ic.setFixedSize(46, 46)
        self.ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ic.setPixmap(pixmap(icon_name, T[color_key], 24, 2))
        c = qc(color_key, 38)
        self.ic.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},{c.alpha()}); border-radius: 12px;")
        lay.addWidget(self.ic)
        lay.addSpacing(4)
        lay.addWidget(label(title, "H3"))
        lay.addWidget(label(desc, "Muted", wrap=True))
        lay.addStretch()
        self._hover = False

    def enterEvent(self, e):
        self.setStyleSheet(f"#Card{{border:1px solid {T[self.color_key]};}}")

    def leaveEvent(self, e):
        self.setStyleSheet("")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

class StatCard(QFrame):
    clicked = pyqtSignal()

    def __init__(self, icon_name, title, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.ic = QLabel()
        self.icon_name = icon_name
        top.addWidget(self.ic)
        top.addSpacing(4)
        top.addWidget(label(title, "Muted"))
        top.addStretch()
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        top.addWidget(self.dot)
        lay.addLayout(top)
        self.value = label("—", "H2")
        self.sub = label("", "Muted", wrap=True)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)
        self.set("—", "", "ok")

    def set(self, value, sub, state="ok"):
        col = {"ok": T["ok"], "warn": T["warn"], "danger": T["danger"], "info": T["info"], "off": T["muted"]}[state]
        self.ic.setPixmap(pixmap(self.icon_name, col, 18))
        self.dot.setStyleSheet(f"background:{col}; border-radius:5px;")
        self.value.setText(value)
        self.sub.setText(sub)

    def mouseReleaseEvent(self, e):
        self.clicked.emit()

class DropZone(QFrame):
    dropped = pyqtSignal(list)

    def __init__(self, title, subtitle="", icon_name="disc", parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)
        self._over = False
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic = QLabel()
        ic.setPixmap(pixmap(icon_name, T["muted"], 30))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(ic)
        t = label(title, "H3")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        s = label(subtitle, "Muted")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(s)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = qc("accent") if self._over else qc("border")
        pen = QPen(c, 2, Qt.PenStyle.DashLine)
        pen.setDashPattern([5, 4])
        p.setPen(pen)
        p.setBrush(qc("accent", 20) if self._over else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)
        p.end()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._over = True
            self.update()

    def dragLeaveEvent(self, e):
        self._over = False
        self.update()

    def dropEvent(self, e):
        self._over = False
        self.update()
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)

class Toast(QFrame):
    """Krátké oznámení v okně (vpravo dole)."""

    def __init__(self, parent, text, kind="info", ms=3800):
        super().__init__(parent)
        col = {"info": T["info"], "ok": T["ok"], "warn": T["warn"], "danger": T["danger"]}[kind]
        ic = {"info": "info", "ok": "check", "warn": "alert", "danger": "alert"}[kind]
        self.setStyleSheet(f"QFrame{{background:{T['surface2']};border:1px solid {col};border-radius:12px;}}"
                           f"QLabel{{border:none;background:transparent;}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 16, 10)
        i = QLabel()
        i.setPixmap(pixmap(ic, col, 20))
        lay.addWidget(i)
        t = QLabel(text)
        t.setWordWrap(True)
        t.setMaximumWidth(360)
        lay.addWidget(t)
        shadow(self, 30, 90)
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()
        QTimer.singleShot(ms, self.deleteLater)

    def _place(self):
        par = self.parentWidget()
        others = [w for w in par.findChildren(Toast) if w is not self and w.isVisible()]
        y = par.height() - self.height() - 24 - sum(w.height() + 10 for w in others)
        self.move(par.width() - self.width() - 24, y)

class ProblemRow(QFrame):
    def __init__(self, level, title, desc, fix_text=None, on_fix=None, parent=None):
        super().__init__(parent)
        col = {"danger": T["danger"], "warn": T["warn"], "info": T["info"]}[level]
        self.setObjectName("Card2")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(12)
        bar = QFrame()
        bar.setFixedWidth(4)
        bar.setStyleSheet(f"background:{col};border-radius:2px;")
        lay.addWidget(bar)
        ic = QLabel()
        ic.setPixmap(pixmap("alert" if level != "info" else "info", col, 22))
        lay.addWidget(ic)
        cl = QVBoxLayout()
        cl.setSpacing(2)
        cl.addWidget(label(title, "H3"))
        if desc:
            cl.addWidget(label(desc, "Muted", wrap=True))
        lay.addLayout(cl, 1)
        if fix_text and on_fix:
            b = QPushButton(fix_text)
            b.setObjectName("Fix")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(on_fix)
            lay.addWidget(b)
