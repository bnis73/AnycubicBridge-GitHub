"""Draws the app icon with Qt and writes src/acbridge/data/icon.png and installer/icon.ico (no extra packages)."""
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QLinearGradient

ROOT = Path(__file__).resolve().parents[1]


def draw(size):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 256
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor("#3B82F6"))
    g.setColorAt(1, QColor("#1D4ED8"))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 52 * s, 52 * s)
    # a bridge arch over four filament dots
    pen = QPen(QColor("white"), 18 * s, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    path = QPainterPath()
    path.moveTo(48 * s, 150 * s)
    path.cubicTo(80 * s, 70 * s, 176 * s, 70 * s, 208 * s, 150 * s)
    p.drawPath(path)
    p.drawLine(int(40 * s), int(150 * s), int(216 * s), int(150 * s))
    p.setPen(Qt.NoPen)
    for i, c in enumerate(("#F87171", "#FBBF24", "#34D399", "#F9FAFB")):
        p.setBrush(QColor(c))
        p.drawEllipse(QRectF((58 + i * 40) * s, 176 * s, 22 * s, 22 * s))
    p.end()
    return img


def main():
    QGuiApplication(sys.argv)
    data = ROOT / "src" / "acbridge" / "data"
    draw(256).save(str(data / "icon.png"))
    (ROOT / "installer").mkdir(exist_ok=True)
    ok = draw(256).save(str(ROOT / "installer" / "icon.ico"), "ICO")
    print("icon.png written; icon.ico", "written" if ok else "NOT written (no Qt ico plugin)")


if __name__ == "__main__":
    main()
