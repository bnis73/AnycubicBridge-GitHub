"""OrcaSlicer filament sync: which OrcaSlicer printer profile belongs to which printer, and the local sync service."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..core import orca, orca_sync
from ..i18n import tr
from .widgets import label


class OrcaSyncDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle(tr("osync_title"))
        self.resize(900, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr("osync_intro"), wrap=True))
        self.warn = label("", wrap=True)
        self.warn.setStyleSheet("color: #E5A000;")
        lay.addWidget(self.warn)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("osync_col_profile"), tr("osync_col_printer"), tr("osync_col_state"),
                                              tr("osync_col_address")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        lay.addWidget(self.table, 1)
        self.preload = QCheckBox(tr("osync_preload"))
        self.preload.setChecked(bool(ctx.settings.get("orca_preload", True)))
        self.preload.toggled.connect(lambda on: ctx.settings.set("orca_preload", bool(on)))
        lay.addWidget(self.preload)
        self.result = label("", "muted", wrap=True)
        lay.addWidget(self.result)
        btns = QHBoxLayout()
        self.b_link = QPushButton(tr("osync_link"))
        self.b_link.setObjectName("primary")
        self.b_link.clicked.connect(self.do_link)
        self.b_unlink = QPushButton(tr("osync_unlink"))
        self.b_unlink.clicked.connect(self.do_unlink)
        self.b_now = QPushButton(tr("osync_preload_now"))
        self.b_now.clicked.connect(self.do_preload)
        b_refresh = QPushButton(tr("refresh"))
        b_refresh.clicked.connect(self.fill)
        close = QPushButton(tr("close"))
        close.clicked.connect(self.accept)
        for b in (self.b_link, self.b_unlink, self.b_now, b_refresh):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)
        self.fill()

    def fill(self):
        self.rows = orca_sync.link_status(self.ctx.settings)
        printers = [c for c in self.ctx.settings.printers() if not c.simulator]
        self.table.setRowCount(len(self.rows))
        self.combos = []
        for i, r in enumerate(self.rows):
            self.table.setItem(i, 0, QTableWidgetItem(r["name"]))
            box = QComboBox()
            box.addItem(tr("osync_none"), "")
            for c in printers:
                box.addItem("%s  (%s)" % (c.name or c.host, c.host), c.id)
            idx = box.findData(r["printer_id"] or "")
            box.setCurrentIndex(max(idx, 0))
            self.table.setCellWidget(i, 1, box)
            self.combos.append(box)
            state = tr("osync_linked", port=r["port"]) if r["linked"] else tr("osync_not_linked")
            self.table.setItem(i, 2, QTableWidgetItem(state))
            self.table.setItem(i, 3, QTableWidgetItem(str(r["host"] or "")))
        running = orca.orca_running()
        self.warn.setText(tr("orca_running") if running else "")
        self.warn.setVisible(running)
        for b in (self.b_link, self.b_unlink, self.b_now):
            b.setEnabled(not running)

    def do_link(self):
        pairs = []
        for r, box in zip(self.rows, self.combos):
            pid = box.currentData()
            if pid and (not r["linked"] or pid != r["printer_id"]):
                pairs.append((r["path"], pid))
        if not pairs:
            self.result.setText(tr("osync_nothing"))
            return
        try:
            names = orca_sync.link(self.ctx.settings, pairs)
        except RuntimeError:
            QMessageBox.warning(self, tr("osync_title"), tr("orca_running"))
            return
        if self.ctx.sync:
            self.ctx.sync.start()
        self.result.setText(tr("osync_linked_done", names=", ".join(names)))
        self.fill()

    def do_unlink(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        paths = [self.rows[i]["path"] for i in rows if self.rows[i]["linked"]]
        if not paths:
            self.result.setText(tr("osync_select_linked"))
            return
        try:
            names = orca_sync.unlink(paths)
        except RuntimeError:
            QMessageBox.warning(self, tr("osync_title"), tr("orca_running"))
            return
        self.result.setText(tr("osync_unlinked_done", names=", ".join(names)))
        self.fill()

    def do_preload(self):
        def status_for(pid):
            conn = self.ctx.manager.get(pid)
            return conn.snapshot() if conn else None
        names = orca_sync.preload_colours(status_for)
        self.result.setText(tr("osync_preloaded", names=", ".join(names)) if names else tr("osync_preload_none"))
