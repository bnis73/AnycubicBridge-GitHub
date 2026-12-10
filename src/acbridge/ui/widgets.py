"""Small shared widgets and a worker helper."""

import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPen
from PySide6.QtWidgets import QFrame, QLabel, QHBoxLayout, QWidget, QVBoxLayout, QSizePolicy

from .theme import LEVEL_COLORS, STATE_COLORS
from ..i18n import tr


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object)
    progress = Signal(object)


class Worker(QRunnable):
    """Run fn(*args, progress=callable) off the UI thread; results come back as Qt signals."""

    def __init__(self, fn, *args, with_progress=False, **kw):
        super().__init__()
        self.fn, self.args, self.kw, self.with_progress = fn, args, kw, with_progress
        self.signals = _Signals()

    def run(self):
        try:
            if self.with_progress:
                self.kw["progress"] = lambda *a: self.signals.progress.emit(a)
            result = self.fn(*self.args, **self.kw)
        except Exception as e:  # noqa: BLE001 - reported to the UI
            e.trace = traceback.format_exc()
            self.signals.failed.emit(e)
        else:
            self.signals.done.emit(result)


def run_async(fn, *args, on_done=None, on_fail=None, on_progress=None, **kw):
    w = Worker(fn, *args, with_progress=on_progress is not None, **kw)
    if on_done:
        w.signals.done.connect(on_done)
    if on_fail:
        w.signals.failed.connect(on_fail)
    if on_progress:
        w.signals.progress.connect(on_progress)
    QThreadPool.globalInstance().start(w)
    return w


def colour_icon(rgb, size=18, empty=False, border="#888", colours=None):
    """A round swatch. rgb None = colour unknown (grey ring with "?"); empty = dashed ring; several colours
    (a multi-colour filament's color_group) = pie slices."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(border), 1))
    rect = pm.rect().adjusted(1, 1, -1, -1)
    if empty:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(border), 1, Qt.DashLine))
        p.drawEllipse(rect)
    elif not rgb:
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect)
        f = p.font()
        f.setPixelSize(max(8, int(size * 0.7)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(border))
        p.drawText(pm.rect(), Qt.AlignCenter, "?")
    elif colours and len(colours) > 1:
        step = 5760 // len(colours)
        for i, c in enumerate(colours):
            p.setBrush(QColor(*c[:3]))
            p.drawPie(rect, 1440 - i * step, -step)
    else:
        p.setBrush(QColor(*rgb[:3]))
        p.drawEllipse(rect)
    p.end()
    return QIcon(pm)


class Swatch(QLabel):
    def __init__(self, rgb=None, size=20, empty=False, parent=None, colours=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.set_colour(rgb, empty, colours)

    def set_colour(self, rgb, empty=False, colours=None):
        self.setPixmap(colour_icon(rgb, self.width(), empty, colours=colours).pixmap(QSize(self.width(), self.height())))


class Pill(QLabel):
    def __init__(self, text="", colour="#6B7280", parent=None):
        super().__init__(text, parent)
        self.set(text, colour)

    def set(self, text, colour):
        self.setText(text)
        self.setStyleSheet("QLabel { background: %s; color: white; border-radius: 9px; padding: 2px 9px; font-weight: 600; }" % colour)


def state_pill(state, preparing=False):
    key = "preparing" if preparing and state == "printing" else state
    return tr("state_" + key), STATE_COLORS.get(state, "#6B7280")


def card(parent=None, name="card"):
    f = QFrame(parent)
    f.setObjectName(name)
    return f


def label(text="", obj=None, wrap=False):
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    if wrap:
        lb.setWordWrap(True)
    return lb


class IssueList(QWidget):
    """Errors, warnings and info as coloured lines."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(3)

    def set_items(self, items):
        """items: [(level, text)]"""
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        order = {"error": 0, "warning": 1, "info": 2}
        for level, text in sorted(items, key=lambda x: order.get(x[0], 3)):
            row = QLabel("●  " + text)
            row.setWordWrap(True)
            row.setStyleSheet("QLabel { color: %s; }" % LEVEL_COLORS.get(level, "#888"))
            row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            self.lay.addWidget(row)
