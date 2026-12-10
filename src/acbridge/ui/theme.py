"""Dark and light themes (Fusion style + palette + a small style sheet)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#2F7BF6"
COLORS = {
    "dark": {"bg": "#16181D", "panel": "#1F2229", "card": "#252932", "border": "#343944", "text": "#E8EAF0",
             "muted": "#9AA1AE", "input": "#1A1D23"},
    "light": {"bg": "#F3F5F8", "panel": "#FFFFFF", "card": "#FFFFFF", "border": "#D9DEE6", "text": "#1C2230",
              "muted": "#5F6878", "input": "#FFFFFF"},
}
STATE_COLORS = {"idle": "#2DB36B", "printing": "#2F7BF6", "paused": "#E8A317", "finished": "#2DB36B",
                "cancelled": "#8A93A3", "error": "#E5484D", "busy": "#8E6CEF", "offline": "#6B7280"}
LEVEL_COLORS = {"error": "#E5484D", "warning": "#E8A317", "info": "#5B8DEF"}


def system_is_dark():
    app = QApplication.instance()
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return app.palette().color(QPalette.Window).lightness() < 128


def resolve(theme):
    if theme == "system":
        return "dark" if system_is_dark() else "light"
    return "dark" if theme == "dark" else "light"


def apply(app, theme):
    mode = resolve(theme)
    c = COLORS[mode]
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(c["bg"]))
    pal.setColor(QPalette.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.Base, QColor(c["input"]))
    pal.setColor(QPalette.AlternateBase, QColor(c["panel"]))
    pal.setColor(QPalette.Text, QColor(c["text"]))
    pal.setColor(QPalette.Button, QColor(c["panel"]))
    pal.setColor(QPalette.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ToolTipBase, QColor(c["card"]))
    pal.setColor(QPalette.ToolTipText, QColor(c["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(c["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(c["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(c["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(c["muted"]))
    app.setPalette(pal)
    app.setStyleSheet("""
        QWidget {{ font-size: 10pt; }}
        QFrame#card {{ background: {card}; border: 1px solid {border}; border-radius: 10px; }}
        QFrame#panel {{ background: {panel}; border: 1px solid {border}; border-radius: 10px; }}
        QLabel#title {{ font-size: 15pt; font-weight: 600; }}
        QLabel#h1 {{ font-size: 16pt; font-weight: 700; }}
        QLabel#h2 {{ font-size: 11.5pt; font-weight: 600; }}
        QLabel#muted {{ color: {muted}; }}
        QLabel#big {{ font-size: 13pt; font-weight: 600; }}
        QPushButton {{ padding: 6px 12px; border-radius: 6px; border: 1px solid {border}; background: {panel}; }}
        QPushButton:hover {{ border-color: {accent}; }}
        QPushButton:disabled {{ color: {muted}; }}
        QPushButton#primary {{ background: {accent}; color: white; border: none; font-weight: 600; padding: 8px 18px; }}
        QPushButton#primary:disabled {{ background: {border}; color: {muted}; }}
        QPushButton#danger {{ color: #E5484D; }}
        QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ padding: 4px 6px; border: 1px solid {border}; border-radius: 5px; background: {input}; }}
        QProgressBar {{ border: 1px solid {border}; border-radius: 5px; text-align: center; background: {input}; height: 14px; }}
        QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}
        QScrollArea {{ border: none; background: transparent; }}
        QGroupBox {{ border: 1px solid {border}; border-radius: 8px; margin-top: 14px; padding-top: 8px; font-weight: 600; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
        QToolTip {{ border: 1px solid {border}; padding: 4px; }}
    """.format(accent=ACCENT, **c))
    return mode
