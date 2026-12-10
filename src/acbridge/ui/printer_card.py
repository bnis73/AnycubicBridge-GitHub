"""One printer in the main list: status, temperatures, progress, firmware, ACE and job controls."""

import time

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget, QMenu, QToolButton)

from ..core import printers
from ..i18n import T, tr, duration
from . import ace_view
from .widgets import Pill, Swatch, card, label, state_pill


def _t(v):
    return "–" if v is None else "%d" % round(v)


class PrinterCard(QFrame):
    action = Signal(str, str)   # printer id, action

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.cfg = cfg
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        top = QHBoxLayout()
        self.name = label(cfg.name or cfg.host, "big")
        top.addWidget(self.name)
        self.sim = Pill(tr("simulated"), "#8E6CEF")
        self.sim.setToolTip(tr("simulated_tip"))
        self.sim.setVisible(cfg.simulator)
        top.addWidget(self.sim)
        top.addStretch(1)
        self.pill = Pill("", "#6B7280")
        top.addWidget(self.pill)
        more = QToolButton()
        more.setText("⋯")
        more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(more)
        self.act_connect = menu.addAction(tr("connect"), lambda: self.action.emit(cfg.id, "connect"))
        self.act_disconnect = menu.addAction(tr("disconnect"), lambda: self.action.emit(cfg.id, "disconnect"))
        menu.addAction(tr("refresh"), lambda: self.action.emit(cfg.id, "refresh"))
        menu.addAction(tr("edit"), lambda: self.action.emit(cfg.id, "edit"))
        menu.addSeparator()
        menu.addAction(tr("remove"), lambda: self.action.emit(cfg.id, "remove"))
        more.setMenu(menu)
        top.addWidget(more)
        root.addLayout(top)

        self.sub = label("", "muted")
        root.addWidget(self.sub)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        self.t_nozzle, self.t_bed, self.t_chamber = label("–", "h2"), label("–", "h2"), label("–", "h2")
        for col, (title, w) in enumerate(((tr("hotend"), self.t_nozzle), (tr("bed"), self.t_bed),
                                          (tr("chamber"), self.t_chamber))):
            grid.addWidget(label(title, "muted"), 0, col)
            grid.addWidget(w, 1, col)
        self.chamber_col = (grid.itemAtPosition(0, 2).widget(), self.t_chamber)
        grid.setColumnStretch(3, 1)
        root.addLayout(grid)

        self.job = QWidget()
        jl = QVBoxLayout(self.job)
        jl.setContentsMargins(0, 0, 0, 0)
        self.job_name = label("", wrap=True)
        jl.addWidget(self.job_name)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        jl.addWidget(self.bar)
        self.job_meta = label("", "muted")
        jl.addWidget(self.job_meta)
        root.addWidget(self.job)

        self.ace_box = QWidget()
        self.ace_lay = QVBoxLayout(self.ace_box)
        self.ace_lay.setContentsMargins(0, 0, 0, 0)
        self.ace_lay.setSpacing(4)
        root.addWidget(self.ace_box)
        ace_bar = QHBoxLayout()
        self.ace_stamp = label("", "muted")
        self.ace_stamp.setStyleSheet("font-size: 8pt;")
        ace_bar.addWidget(self.ace_stamp)
        ace_bar.addStretch(1)
        root.addLayout(ace_bar)
        self.b_ace = QPushButton(tr("refresh_ace"))
        self.b_ace.clicked.connect(lambda: self.action.emit(cfg.id, "refresh_ace"))

        btns = QHBoxLayout()
        self.b_pause = QPushButton(tr("pause"))
        self.b_pause.clicked.connect(lambda: self.action.emit(cfg.id, "pause"))
        self.b_resume = QPushButton(tr("resume"))
        self.b_resume.clicked.connect(lambda: self.action.emit(cfg.id, "resume"))
        self.b_stop = QPushButton(tr("stop"))
        self.b_stop.setObjectName("danger")
        self.b_stop.clicked.connect(lambda: self.action.emit(cfg.id, "stop"))
        self.b_light = QPushButton(tr("light"))
        self.b_light.setCheckable(True)
        self.b_light.clicked.connect(lambda on: self.action.emit(cfg.id, "light_on" if on else "light_off"))
        for b in (self.b_pause, self.b_resume, self.b_stop):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(self.b_ace)
        btns.addWidget(self.b_light)
        root.addLayout(btns)
        self.error = label("", wrap=True)
        self.error.setStyleSheet("color: #E5484D;")
        root.addWidget(self.error)

    def update_view(self, conn):
        cfg = conn.cfg
        s = conn.snapshot()
        model = printers.get(cfg.model_id)
        self.name.setText(cfg.name or s.printer_name or cfg.host)
        text, colour = state_pill(s.state, s.preparing)
        if s.preparing and s.phase:
            text += " · " + s.phase.replace("_", " ")
        self.pill.set(text, colour)
        sub = [model.name if model.model_id else (s.model_name or tr("unknown")), "%s:%s" % (cfg.host, cfg.info_port)]
        if s.firmware:
            sub.append("%s %s" % (tr("firmware"), s.firmware))
        self.sub.setText("  ·  ".join(sub))
        self.t_nozzle.setText("%s / %s °C" % (_t(s.nozzle_temp), _t(s.nozzle_target)))
        self.t_bed.setText("%s / %s °C" % (_t(s.bed_temp), _t(s.bed_target)))
        has_chamber = model.chamber_heater or bool(s.chamber_temp)
        self.t_chamber.setText("%s / %s °C" % (_t(s.chamber_temp), _t(s.chamber_target)))
        for w in self.chamber_col:
            w.setVisible(has_chamber)
        active = s.state in ("printing", "paused", "busy") and s.online
        self.job.setVisible(active or (s.state == "finished" and bool(s.filename)))
        self.job_name.setText(s.filename or "")
        self.bar.setValue(int(s.progress or 0))
        meta = []
        if s.total_layers:
            meta.append("%s %d/%d" % (tr("layer"), s.layer, s.total_layers))
        if s.remaining_s is not None and s.state in ("printing", "paused"):
            meta.append("%s %s" % (tr("remaining"), duration(s.remaining_s)))
        self.job_meta.setText("  ·  ".join(meta))
        self.b_pause.setVisible(s.state == "printing")
        self.b_resume.setVisible(s.state == "paused")
        self.b_stop.setVisible(s.state in ("printing", "paused"))
        self.b_light.setVisible(s.online)
        if s.light_on is not None:
            self.b_light.setChecked(bool(s.light_on))
        self.act_connect.setVisible(not conn.enabled or not s.online)
        self.act_disconnect.setVisible(conn.enabled)
        self.error.setVisible(bool(conn.error) and not s.online)
        if conn.error_code:
            key = "err_" + conn.error_code
            self.error.setText(tr(key, detail=conn.error) if key in T else tr("conn_error", msg=conn.error or conn.error_code))
        self._ace(s)

    def _ace(self, s):
        sig = (s.online, s.ace_reported, s.ace_error, tuple(
            (bid, u.model_id, u.loaded_slot, u.humidity, u.temp,
             tuple((sl.index, sl.type, tuple(sl.color or ()), tuple(map(tuple, sl.colors)), sl.status, sl.sku,
                    sl.edit_status, sl.percent, sl.reported) for sl in u.slots))
            for bid, u in sorted(s.ace_units.items())))
        stamp = time.strftime("%H:%M:%S", time.localtime(s.ace_updated_at)) if s.ace_updated_at else ""
        self.ace_stamp.setText(tr("ace_updated", time=stamp) if stamp else "")
        self.ace_stamp.setVisible(bool(stamp) and s.online)
        self.b_ace.setVisible(s.online)
        if sig == getattr(self, "_ace_sig", None):
            return
        self._ace_sig = sig
        _clear(self.ace_lay)
        if not s.online:
            return
        if not s.ace_reported:
            self.ace_lay.addWidget(label(tr("ace_unknown_err", msg=s.ace_error) if s.ace_error else tr("ace_waiting"),
                                         "muted", wrap=True))
            return
        if not s.ace_units:
            self.ace_lay.addWidget(label(tr("no_ace"), "muted"))
            return
        for bid in sorted(s.ace_units):
            u = s.ace_units[bid]
            extra = [tr("ace_humidity", h=u.humidity) if u.humidity is not None else tr("ace_humidity_unknown")]
            if u.temp is not None:
                extra.append(tr("ace_temp", t=u.temp))
            self.ace_lay.addWidget(label("%s  (%s)" % (u.name, ", ".join(extra)), "muted"))
            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(0)
            for col, sl in enumerate(u.slots):
                cell = QWidget()
                cl = QHBoxLayout(cell)
                cl.setContentsMargins(0, 0, 0, 0)
                cl.setSpacing(5)
                cl.addWidget(Swatch(sl.color, 18, empty=sl.empty, colours=sl.colors))
                txt = QVBoxLayout()
                txt.setSpacing(0)
                top = label("%d  %s" % (sl.index + 1, (sl.type or tr("unknown")) if not sl.empty else tr("slot_empty")))
                if u.loaded_slot == sl.index:
                    top.setStyleSheet("font-weight: 700;")
                txt.addWidget(top)
                if sl.empty:
                    sub = "" if sl.reported else tr("unknown")
                else:
                    sub = sl.hex or tr("colour_unknown_short")
                    if sl.multicolour:
                        sub = tr("ace_multicolour", n=len(sl.colors))
                    sub += "  ·  " + ("RFID" if sl.rfid else (tr("ace_src_manual") if sl.source == "manual" else "?"))
                    if sl.percent is not None:
                        sub += "  ·  %d %%" % sl.percent
                    if not sl.ready:
                        sub += "  ·  " + ace_view.state_text(sl)
                small = label(sub, "muted")
                small.setStyleSheet("font-size: 8pt;")
                txt.addWidget(small)
                cl.addLayout(txt)
                cell.setToolTip(ace_view.tooltip(sl, u.loaded_slot == sl.index))
                grid.addWidget(cell, col // 4, col % 4)
            grid.setColumnStretch(4, 1)
            self.ace_lay.addLayout(grid)


def _clear(layout):
    """Empty a layout now: widgets are hidden and detached at once (deleteLater alone leaves them painted until the
    event loop gets round to deleting them)."""
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())
            item.layout().deleteLater()
