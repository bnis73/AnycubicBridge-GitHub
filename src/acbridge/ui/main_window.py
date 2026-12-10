"""Main window: the printer list, the toolbar and the tray icon."""

import logging
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QAction, QIcon, QPixmap, QColor, QPainter
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QSystemTrayIcon, QVBoxLayout, QWidget, QApplication)

from .. import APP_NAME, __version__, paths
from ..i18n import tr
from . import theme
from .dialogs import DiscoverDialog, PrinterDialog, SettingsDialog
from .materials_dialog import MaterialsDialog
from .printer_card import PrinterCard
from .send_dialog import SendDialog
from .widgets import label, run_async

log = logging.getLogger(__name__)


def app_icon():
    p = paths.resource_dir() / "icon.png"
    if p.exists():
        return QIcon(str(p))
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    qp.setBrush(QColor("#2F7CF6"))
    qp.setPen(Qt.NoPen)
    qp.drawRoundedRect(4, 4, 56, 56, 14, 14)
    qp.setPen(QColor("white"))
    f = qp.font()
    f.setPixelSize(30)
    f.setBold(True)
    qp.setFont(f)
    qp.drawText(pm.rect(), Qt.AlignCenter, "AB")
    qp.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    printer_changed = Signal(str)       # emitted from printer threads, delivered on the UI thread
    job_from_orca = Signal(str, str)    # (G-code copy, printer id) uploaded by OrcaSlicer's Print button
    ace_changed_for_orca = Signal(list)  # ACE of linked printers changed while OrcaSlicer is open

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.cards = {}
        self.dialogs = []
        self.watch = {}                  # pid -> {"name", "comp", "seen"}
        self._quitting = False
        self.setWindowTitle("%s %s" % (APP_NAME, __version__))
        self.setWindowIcon(app_icon())
        self.resize(980, 720)
        self.printer_changed.connect(self._printer_changed, Qt.QueuedConnection)
        self.job_from_orca.connect(self._job_from_orca, Qt.QueuedConnection)
        self.ace_changed_for_orca.connect(self._ace_changed_for_orca, Qt.QueuedConnection)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 14)
        bar = QHBoxLayout()
        bar.addWidget(label(tr("app_title"), "h1"))
        bar.addStretch(1)
        self.b_open = QPushButton(tr("open_gcode"))
        self.b_open.setObjectName("primary")
        self.b_open.clicked.connect(self.choose_gcode)
        buttons = [(tr("discover"), self.discover), (tr("add_printer"), self.add_printer),
                   (tr("materials"), self.materials), (tr("osync_button"), self.orca_sync), (tr("settings"), self.settings)]
        bar.addWidget(self.b_open)
        for text, fn in buttons:
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)
        root.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        holder = QWidget()
        self.list = QVBoxLayout(holder)
        self.list.setSpacing(12)
        self.empty = QWidget()
        el = QVBoxLayout(self.empty)
        el.addStretch(1)
        el.addWidget(label(tr("no_printers"), "h2", wrap=True), 0, Qt.AlignCenter)
        row = QHBoxLayout()
        row.addStretch(1)
        for text, fn in ((tr("discover"), self.discover), (tr("add_printer"), self.add_printer),
                         (tr("sim_start"), self.start_simulator)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        el.addLayout(row)
        el.addStretch(1)
        self.list.addWidget(self.empty)
        self.list.addStretch(1)
        scroll.setWidget(holder)
        root.addWidget(scroll, 1)
        self.footer = label("", "muted")
        root.addWidget(self.footer)
        self.setCentralWidget(central)
        self.setAcceptDrops(True)

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(app_icon(), self)
            self.tray.setToolTip(APP_NAME)
            m = QMenu()
            a = QAction(tr("tray_show"), m)
            a.triggered.connect(self.bring_to_front)
            m.addAction(a)
            q = QAction(tr("tray_quit"), m)
            q.triggered.connect(self.quit)
            m.addAction(q)
            self.tray.setContextMenu(m)
            self.tray.activated.connect(lambda r: self.bring_to_front() if r == QSystemTrayIcon.Trigger else None)
            self.tray.show()
        self.rebuild()
        self._footer_timer = QTimer(self)
        self._footer_timer.timeout.connect(self._update_footer)
        self._footer_timer.start(2000)
        self._update_footer()

    # -- printer list -------------------------------------------------------------------------------------------
    def rebuild(self):
        for card in self.cards.values():
            card.setParent(None)
            card.deleteLater()
        self.cards = {}
        cfgs = self.ctx.settings.printers()
        self.empty.setVisible(not cfgs)
        for cfg in cfgs:
            card = PrinterCard(cfg)
            card.action.connect(self.card_action)
            self.list.insertWidget(self.list.count() - 1, card)
            self.cards[cfg.id] = card
            conn = self.ctx.manager.get(cfg.id)
            if conn:
                card.update_view(conn)

    def notify_change(self, pid):
        """Thread-safe entry point for the printer manager."""
        self.printer_changed.emit(pid)

    def _printer_changed(self, pid):
        conn = self.ctx.manager.get(pid)
        card = self.cards.get(pid)
        if conn and card:
            card.update_view(conn)
        for d in list(self.dialogs):
            try:
                d.printer_updated(pid)
            except RuntimeError:            # dialog already deleted
                self.dialogs.remove(d)
        if conn:
            self._check_completion(pid, conn)

    def _update_footer(self):
        conns = [self.ctx.manager.get(c.id) for c in self.ctx.settings.printers()]
        online = sum(1 for c in conns if c and c.status.online)
        sims = len(self.ctx.sims)
        text = "%d/%d online" % (online, len(conns))
        if sims:
            text += "  ·  " + tr("sim_running", n=sims)
        self.footer.setText(text)

    def card_action(self, pid, action):
        conn = self.ctx.manager.get(pid)
        cfg = self.ctx.settings.printer(pid)
        if action == "edit":
            dlg = PrinterDialog(cfg, self)
            if dlg.exec():
                self.ctx.manager.update_printer(dlg.cfg)
                self.rebuild()
            return
        if action == "remove":
            if QMessageBox.question(self, tr("remove"), tr("confirm_remove", printer=cfg.name or cfg.host)) == QMessageBox.Yes:
                self.ctx.manager.remove_printer(pid)
                self.rebuild()
            return
        if conn is None:
            return
        if action == "connect":
            conn.connect_now()
            return
        if action == "disconnect":
            conn.disconnect()
            return
        if action == "stop":
            st = conn.snapshot()
            if QMessageBox.question(self, tr("stop"), tr("confirm_stop", name=st.filename or "?", printer=cfg.name),
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            self.watch.pop(pid, None)
        fn = {"refresh": conn.refresh, "refresh_ace": conn.refresh_ace, "pause": conn.pause, "resume": conn.resume, "stop": conn.stop_print,
              "light_on": lambda: conn.set_light(True), "light_off": lambda: conn.set_light(False)}.get(action)
        if fn:
            run_async(fn, on_fail=lambda e: QMessageBox.warning(self, cfg.name, _err(e)))

    # -- toolbar ------------------------------------------------------------------------------------------------
    def choose_gcode(self):
        start = self.ctx.settings.get("last_dir") or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, tr("open_gcode"), start, tr("open_gcode_filter"))
        if path:
            self.ctx.settings.set("last_dir", str(Path(path).parent))
            self.open_job(path)

    def _job_from_orca(self, path, pid):
        self.open_job(path, pid or None)
        self.notify(tr("job_received", name=Path(path).name))

    def _ace_changed_for_orca(self, pids):
        names = [(self.ctx.settings.printer(p).name or self.ctx.settings.printer(p).host)
                 for p in pids if self.ctx.settings.printer(p)]
        if names:
            self.notify(tr("osync_changed", names=", ".join(names)))

    def orca_sync(self):
        from .orca_sync_dialog import OrcaSyncDialog
        OrcaSyncDialog(self.ctx, self).exec()

    def open_job(self, path, printer_id=None):
        self.bring_to_front()
        d = SendDialog(path, self.ctx, self, printer_id=printer_id)
        d.setAttribute(Qt.WA_DeleteOnClose)
        d.finished.connect(lambda *_: self.dialogs.remove(d) if d in self.dialogs else None)
        self.dialogs.append(d)
        d.show()
        d.raise_()
        d.activateWindow()

    def discover(self):
        dlg = DiscoverDialog(self.ctx.settings, parent=self)
        if dlg.exec():
            for cfg in dlg.selected():
                if not self.ctx.settings.find_by_host(cfg.host, cfg.info_port):
                    self.ctx.manager.add_printer(cfg)
            self.rebuild()

    def add_printer(self):
        dlg = PrinterDialog(None, self)
        if dlg.exec():
            self.ctx.manager.add_printer(dlg.cfg)
            self.rebuild()
            if self.ctx.sync:
                self.ctx.sync.start()

    def materials(self):
        MaterialsDialog(self.ctx.materials, self).exec()

    def settings(self):
        dlg = SettingsDialog(self.ctx.settings, self)
        if dlg.exec():
            theme.apply(QApplication.instance(), self.ctx.settings.get("theme"))

    def start_simulator(self):
        added = self.ctx.start_simulators()
        if added:
            self.rebuild()
            QMessageBox.information(self, tr("simulator"), tr("sim_started"))

    # -- completion ---------------------------------------------------------------------------------------------
    def watch_completion(self, pid, name, comp):
        self.watch[pid] = {"name": name, "comp": comp, "seen": False}

    def _check_completion(self, pid, conn):
        w = self.watch.get(pid)
        if not w:
            return
        st = conn.status
        if st.state in ("printing", "paused"):
            w["seen"] = True
            return
        if not w["seen"]:
            return
        cfg = conn.cfg
        if st.state == "finished":
            self.watch.pop(pid, None)
            if w["comp"].get("notify"):
                self.notify(tr("print_done_msg", printer=cfg.name, name=w["name"]))
            if w["comp"].get("light_off"):
                run_async(lambda: conn.set_light(False), on_fail=lambda e: None)
        elif st.state in ("cancelled", "error", "idle"):
            self.watch.pop(pid, None)
            if w["comp"].get("notify"):
                detail = st.last_error or (str(st.last_code) if st.last_code else tr("state_" + st.state))
                self.notify(tr("print_failed_msg", printer=cfg.name, detail=detail), warn=True)

    def notify(self, text, warn=False):
        if self.tray:
            self.tray.showMessage(APP_NAME, text, QSystemTrayIcon.Warning if warn else QSystemTrayIcon.Information, 15000)
        else:
            QMessageBox.information(self, APP_NAME, text)

    # -- window -------------------------------------------------------------------------------------------------
    def bring_to_front(self):
        self.show()
        self.setWindowState((self.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        self.raise_()
        self.activateWindow()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            p = url.toLocalFile()
            if p.lower().endswith((".gcode", ".gco", ".g")):
                self.open_job(p)

    def closeEvent(self, e):
        if not self._quitting and self.tray and (self.watch or self._serving_orca()):
            e.ignore()
            self.hide()
            self.notify(tr("still_running_tray"))
            return
        self.quit()
        e.accept()

    def _serving_orca(self):
        """OrcaSlicer fetches ACE data from this program, so closing the window keeps it running in the tray."""
        return bool(getattr(self.ctx, "sync", None) and self.ctx.sync.servers)

    def quit(self):
        self._quitting = True
        try:
            self.ctx.shutdown()
        finally:
            QApplication.instance().quit()


def _err(e):
    from ..i18n import T
    code = getattr(e, "code", "")
    for prefix in ("lan_", "err_"):
        if prefix + str(code) in T:
            return tr(prefix + str(code), detail=getattr(e, "detail", ""))
    return str(e)
