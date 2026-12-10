"""Render the documentation screenshots (docs/screenshots/app_*.png) without any printer.

The ACE slots come from tests/fixtures/ace_real_captures.json: real multiColorBox answers from a Kobra S1 Max with an
ACE 2 Pro and two Kobra S1 with an ACE Pro, with message ids and time stamps removed. Printer names, IP addresses and
the G-code job are examples. Nothing is sent to a network; the printer connections are never started.

    .venv\\Scripts\\python tools\\make_screenshots.py [output folder]
"""
import base64
import copy
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(tempfile.mkdtemp(prefix="acbridge_shots_"))
os.environ["ACBRIDGE_HOME"] = str(WORK / "home")          # private settings, nothing of the real user's is read
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from acbridge.core import orca, orca_sync  # noqa: E402
from acbridge.core.lan import state  # noqa: E402
from acbridge.core.settings import PrinterConfig  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshots"
CAP = json.loads((ROOT / "tests" / "fixtures" / "ace_real_captures.json").read_text(encoding="utf-8"))
ORCA = WORK / "OrcaSlicer"
orca.orca_config_dirs = lambda: [ORCA]                    # an example OrcaSlicer configuration, not the user's
orca.orca_running = lambda: False

PRINTERS = [  # name, host, model, capture, info
    ("Kobra S1 Max", "192.168.1.50", "20029", "kobra_s1_max_ace2pro",
     dict(firmware="2.7.1.4", nozzle_temp=27.0, bed_temp=24.0, chamber_temp=23.0, light_on=True)),
    ("Kobra S1 – workshop", "192.168.1.51", "20025", "kobra_s1_acepro_petg",
     dict(firmware="2.7.2.7", nozzle_temp=25.0, bed_temp=23.0, light_on=False)),
    ("Kobra S1 – office", "192.168.1.52", "20025", "kobra_s1_acepro_pla",
     dict(firmware="2.7.2.7", nozzle_temp=26.0, bed_temp=24.0, light_on=True)),
]
PRESETS = {"Kobra S1 Max 0.4 – My settings": ("Anycubic Kobra S1 Max 0.4 nozzle", "192.168.1.50"),
           "Kobra S1 workshop 0.4": ("Anycubic Kobra S1 0.4 nozzle", "192.168.1.51"),
           "Kobra S1 office 0.4": ("Anycubic Kobra S1 0.4 nozzle", "192.168.1.52")}


def thumbnail_png(size=300):
    """A four-colour cube drawn with Qt, used as the example job's slicer thumbnail."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    c, s = size / 2, size * 0.28
    top = [QPointF(c, c - s), QPointF(c + s, c - s / 2), QPointF(c, c), QPointF(c - s, c - s / 2)]
    left = [QPointF(c - s, c - s / 2), QPointF(c, c), QPointF(c, c + s), QPointF(c - s, c + s / 2)]
    right = [QPointF(c, c), QPointF(c + s, c - s / 2), QPointF(c + s, c + s / 2), QPointF(c, c + s)]
    for poly, colour in ((top, "#F3E500"), (left, "#FFFFFF"), (right, "#7C4D3A")):
        p.setBrush(QColor(colour))
        p.setPen(QColor("#333333"))
        p.drawPolygon(QPolygonF(poly))
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def example_job(path):
    from conftest import make_gcode
    make_gcode(path, colours=("#FFFFFF", "#7C4D3A", "#212721", "#EF60A3"), types=("PLA",) * 4,
               first=(220,) * 4, other=(210,) * 4, bed=(60, 60), layers=12, printer="Anycubic Kobra S1 Max")
    b64 = base64.b64encode(thumbnail_png()).decode("ascii")
    text = path.read_text(encoding="utf-8").splitlines()
    i = next(n for n, line in enumerate(text) if line.startswith("; thumbnail begin"))
    chunks = ["; " + b64[k:k + 76] for k in range(0, len(b64), 76)]
    text[i:i + 2] = ["; thumbnail begin 300x300 %d" % len(b64)] + chunks
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    return path


def orca_presets():
    m = ORCA / "user" / "default" / "machine"
    m.mkdir(parents=True, exist_ok=True)
    for name, (inherits, host) in PRESETS.items():
        (m / (name + ".json")).write_text(json.dumps({
            "from": "User", "inherits": inherits, "name": name, "print_host": host, "host_type": "octoprint",
            "printer_settings_id": name, "version": "2.5.0.3"}, indent=4), encoding="utf-8")


def device_page(ctx, pid):
    """The status page Anycubic Bridge serves to OrcaSlicer's Device tab, rendered offline (no HTTP server)."""
    import io
    from PySide6.QtGui import QTextDocument

    class Fake:
        wfile = io.BytesIO()
        path = "/"

        class server:  # noqa: N801
            server_address = ("127.0.0.1", 17127)

        class sync:  # noqa: N801
            @staticmethod
            def note(*a):
                pass

        def send_response(self, code):
            pass

        def send_header(self, *a):
            pass

        def end_headers(self):
            pass
    f = Fake()
    conn = ctx.manager.conns[pid]
    orca_sync._Handler._page(f, conn.cfg, conn.snapshot(), pid)
    doc = QTextDocument()
    doc.setHtml(f.wfile.getvalue().decode("utf-8"))
    doc.setTextWidth(900)
    img = QImage(900, int(doc.size().height()) + 10, QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    doc.drawContents(p)
    p.end()
    img.save(str(OUT / "app_orca_device_page.png"))


def wait(app, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    from acbridge.app import Context
    from acbridge.ui import theme
    from acbridge.ui.dialogs import SettingsDialog
    from acbridge.ui.main_window import MainWindow
    from acbridge.ui.materials_dialog import MaterialsDialog
    from acbridge.ui.orca_sync_dialog import OrcaSyncDialog
    from acbridge.ui.printer_card import PrinterCard
    from acbridge.ui.send_dialog import SendDialog
    theme.apply(app, "dark")

    ctx = Context()
    ids = []
    for name, host, model, _cap, _info in PRINTERS:
        cfg = PrinterConfig(name=name, host=host, model_id=model, auto_connect=False)   # never connects
        ctx.settings.upsert_printer(cfg)
        ids.append(cfg.id)
    ctx.manager.start()
    model_names = {"20029": "Anycubic Kobra S1 Max", "20025": "Anycubic Kobra S1"}
    for pid, (name, host, model, cap, info) in zip(ids, PRINTERS):
        conn = ctx.manager.conns[pid]
        st = state.PrinterStatus(online=True, state="idle", model_name=model_names[model], printer_name=name, **info)
        state.apply(st, "multiColorBox", copy.deepcopy(CAP[cap]))
        st.ace_updated_at = time.time()
        with conn._lock:
            conn.status = st

    orca_presets()
    orca_sync.auto_link(ctx.settings)

    win = MainWindow(ctx)
    ctx.window = win
    win.resize(1180, 940)
    win.show()
    win.rebuild()
    wait(app, 1.5)
    win.grab().save(str(OUT / "app_main_window.png"))

    for pid, (name, *_rest) in zip(ids, PRINTERS):
        card = PrinterCard(ctx.manager.conns[pid].cfg)
        card.resize(800, 300)
        card.update_view(ctx.manager.conns[pid])
        card.adjustSize()
        card.grab().save(str(OUT / ("app_card_%s.png" % PRINTERS[ids.index(pid)][3])))

    job = example_job(WORK / "Four_colour_cube_PLA.gcode")
    d = SendDialog(str(job), ctx, printer_id=ids[0])
    d.resize(1150, 780)
    d.show()
    t = time.time()
    while d.info is None and time.time() - t < 15:
        wait(app, 0.05)
    wait(app, 1.0)
    d.grab().save(str(OUT / "app_set_and_send.png"))
    d.close()

    for dlg, name, size in ((SettingsDialog(ctx.settings, win), "app_settings.png", (720, 820)),
                            (MaterialsDialog(ctx.materials, win), "app_materials.png", (980, 640)),
                            (OrcaSyncDialog(ctx, win), "app_orcaslicer_sync.png", (1000, 520))):
        dlg.resize(*size)
        dlg.show()
        wait(app, 0.8)
        dlg.grab().save(str(OUT / name))
        dlg.close()

    device_page(ctx, ids[2])

    for conn in ctx.manager.conns.values():
        conn.stop()
    win._quitting = True
    print("screenshots written to", OUT)


if __name__ == "__main__":
    main()
