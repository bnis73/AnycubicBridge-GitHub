"""Set & Send: everything between a sliced file and a started print, on one screen."""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSpinBox, QVBoxLayout,
                               QWidget, QSizePolicy)

from ..core import ace, jobs, printers
from ..core.gcode import metadata, modify
from ..core.lan.client import LanError
from ..core.materials import check_temperature
from ..i18n import T, tr, duration
from . import ace_view
from .widgets import IssueList, Swatch, colour_icon, label, run_async, card

OPTION_KEYS = ["auto_leveling", "flow_calibration", "vibration_compensation", "timelapse"]


class SendDialog(QDialog):
    sent = Signal(str, str)   # printer id, job name

    def __init__(self, gcode_path, ctx, parent=None, printer_id=None):
        super().__init__(parent)
        self.ctx = ctx
        self.preferred_printer = printer_id      # the printer selected in OrcaSlicer when it sent the job
        self.path = Path(gcode_path)
        self.info = None
        self.printer_id = None
        self.slot_boxes = {}
        self.temp_rows = {}
        self.option_boxes = {}
        self._busy = False
        self.setWindowTitle(tr("send_title", name=self.path.name))
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.resize(1120, 780)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.recheck)
        lay = QVBoxLayout(self)
        self.loading = label(tr("reading_gcode"), "h2")
        lay.addWidget(self.loading, 0, Qt.AlignCenter)
        run_async(metadata.read, self.path, on_done=self._loaded,
                  on_fail=lambda e: self.loading.setText(tr("gcode_read_failed", msg=str(e))))

    # -- build ------------------------------------------------------------------------------------------------
    def _loaded(self, info):
        self.info = info
        self.loading.hide()
        root = self.layout()
        body = QHBoxLayout()
        body.addWidget(self._job_panel(), 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        self.right = QVBoxLayout(inner)
        self.right.setSpacing(12)
        scroll.setWidget(inner)
        body.addWidget(scroll, 1)
        root.addLayout(body, 1)

        self.right.addWidget(self._printer_section())
        self.map_group = QGroupBox(tr("mapping"))
        self.map_lay = QVBoxLayout(self.map_group)
        self.right.addWidget(self.map_group)
        self.opt_group = QGroupBox(tr("print_options"))
        self.opt_lay = QVBoxLayout(self.opt_group)
        self.right.addWidget(self.opt_group)
        self.temp_group = QGroupBox(tr("temperatures"))
        self.temp_lay = QVBoxLayout(self.temp_group)
        self.right.addWidget(self.temp_group)
        self.more_group = QGroupBox(tr("more_settings"))
        self.more_lay = QVBoxLayout(self.more_group)
        self.right.addWidget(self.more_group)
        self.right.addStretch(1)

        bottom = card(name="panel")
        bl = QVBoxLayout(bottom)
        self.issues = IssueList()
        bl.addWidget(self.issues)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        bl.addWidget(self.progress)
        row = QHBoxLayout()
        self.status = label("", "muted", wrap=True)
        row.addWidget(self.status, 1)
        self.b_copy = QPushButton(tr("save_copy"))
        self.b_copy.clicked.connect(self.save_copy)
        self.b_cancel = QPushButton(tr("cancel"))
        self.b_cancel.clicked.connect(self.reject)
        self.b_send = QPushButton(tr("send_print"))
        self.b_send.setObjectName("primary")
        self.b_send.clicked.connect(self.send)
        for b in (self.b_copy, self.b_cancel, self.b_send):
            row.addWidget(b)
        bl.addLayout(row)
        root.addWidget(bottom)
        self._build_temps()
        self._build_more()
        self._fill_printers()

    def _job_panel(self):
        w = card()
        w.setFixedWidth(310)
        lay = QVBoxLayout(w)
        info = self.info
        pic = QLabel()
        pic.setAlignment(Qt.AlignCenter)
        pic.setMinimumHeight(190)
        th = info.best_thumbnail
        pm = QPixmap()
        if th and pm.loadFromData(th.png):
            pic.setPixmap(pm.scaled(280, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            pic.setText(tr("no_preview"))
            pic.setObjectName("muted")
        lay.addWidget(pic)
        name = label(info.model_name, "big", wrap=True)
        lay.addWidget(name)
        grid = QGridLayout()
        rows = [(tr("est_time"), duration(info.estimated_time_s)),
                (tr("filament_total"), "%.1f g" % info.total_used_g if info.total_used_g else "–"),
                (tr("color_changes"), str(info.filament_changes)),
                (tr("layers"), str(info.total_layers or "–")),
                (tr("nozzle"), "%.2f mm" % info.nozzle_diameter if info.nozzle_diameter else "–"),
                (tr("sliced_for"), info.printer_model or "–"),
                (tr("generator"), info.generator or "–")]
        for i, (k, v) in enumerate(rows):
            grid.addWidget(label(k, "muted"), i, 0)
            vl = label(v, wrap=True)
            grid.addWidget(vl, i, 1)
        lay.addLayout(grid)
        lay.addSpacing(6)
        for f in info.used_filaments:
            r = QHBoxLayout()
            r.addWidget(Swatch(f.rgb, 18))
            r.addWidget(label("%s  %s" % (tr("filament_n", n=f.index + 1), f.type or "?")))
            r.addStretch(1)
            r.addWidget(label("%.1f g" % f.used_g if f.used_g else "", "muted"))
            lay.addLayout(r)
        lay.addStretch(1)
        return w

    def _printer_section(self):
        g = QGroupBox(tr("printer"))
        lay = QVBoxLayout(g)
        self.printer_combo = QComboBox()
        self.printer_combo.currentIndexChanged.connect(self._printer_changed)
        lay.addWidget(self.printer_combo)
        self.printer_note = label("", "muted", wrap=True)
        lay.addWidget(self.printer_note)
        return g

    def _fill_printers(self):
        self.printer_combo.blockSignals(True)
        self.printer_combo.clear()
        last = self.ctx.settings.get("last", {}).get("printer_id")
        sliced = printers.by_name(self.info.printer_model) if self.info.printer_model else None
        best, best_score = 0, None
        colours = len(self.info.used_filaments)
        for i, cfg in enumerate(self.ctx.settings.printers()):
            conn = self.ctx.manager.get(cfg.id)
            st = conn.snapshot() if conn else None
            self.printer_combo.addItem(self._printer_text(cfg, st), cfg.id)
            # Prefer a printer the job can actually go to: right model, free, enough ACE slots; then the last choice.
            slots = len(ace.all_slots(st.ace_units)) if st else 0
            score = ((4 if sliced and cfg.model_id == sliced.model_id else 0) + (2 if st and st.can_start else 0)
                     + (2 if colours <= 1 or slots >= colours else 0) + (1 if cfg.id == last else 0)
                     + (100 if cfg.id == self.preferred_printer else 0))
            if best_score is None or score > best_score:
                best, best_score = i, score
        self.printer_combo.blockSignals(False)
        if self.printer_combo.count():
            self.printer_combo.setCurrentIndex(best)
            self._printer_changed()
        else:
            self.recheck()

    def _printer_text(self, cfg, st):
        model = printers.get(cfg.model_id)
        state = tr("state_" + (st.state if st else "offline"))
        sim = "  [%s]" % tr("simulated") if cfg.simulator else ""
        return "%s — %s — %s%s" % (cfg.name or cfg.host, model.name if model.model_id else "?", state, sim)

    # -- per printer --------------------------------------------------------------------------------------------
    def conn(self):
        return self.ctx.manager.get(self.printer_id) if self.printer_id else None

    def model(self):
        c = self.conn()
        return printers.get(c.cfg.model_id) if c else printers.UNKNOWN

    def status_snapshot(self):
        c = self.conn()
        return c.snapshot() if c else None

    def _printer_changed(self, *_):
        self.printer_id = self.printer_combo.currentData()
        self.last = self.ctx.settings.last_for(self.printer_id) if self.printer_id else {}
        c = self.conn()
        if c and c.cfg.simulator:
            self.printer_note.setText(tr("simulated_send_note"))
        else:
            self.printer_note.setText("")
        self._build_mapping(keep=False)
        self._build_options()
        self._apply_limits()
        self._restore_more()
        self.recheck()

    def printer_updated(self, pid):
        """Called by the main window when a printer's status changed."""
        if self.info is None:
            return
        for i in range(self.printer_combo.count()):
            if self.printer_combo.itemData(i) == pid:
                c = self.ctx.manager.get(pid)
                if c:
                    self.printer_combo.setItemText(i, self._printer_text(c.cfg, c.snapshot()))
        if pid == self.printer_id and not self._busy:
            st = self.status_snapshot()
            sig = self._ace_signature(st)
            if sig != getattr(self, "_ace_sig", None):
                self._build_mapping(keep=True)
            feat = tuple(sorted((st.features or {}).items())) if st else ()
            if feat != getattr(self, "_feat_sig", None):
                self._build_options()
            self._timer.start()

    @staticmethod
    def _ace_signature(st):
        if not st:
            return None
        return (st.ace_reported, tuple((s.key, s.type, tuple(s.color or ()), tuple(map(tuple, s.colors)), s.status,
                                        s.sku, s.edit_status, s.percent, s.reported)
                                       for s in ace.all_slots(st.ace_units)))

    # -- mapping ------------------------------------------------------------------------------------------------
    def _build_mapping(self, keep):
        old = self.mapping() if keep else {}
        _clear(self.map_lay)
        self.slot_boxes = {}
        st = self.status_snapshot()
        self._ace_sig = self._ace_signature(st)
        units = st.ace_units if st else {}
        slots = [s for s in ace.all_slots(units)]
        used = self.info.used_filaments
        suggestion = ace.suggest(used, units) if slots else {}
        last_map = (self.last or {}).get("mapping", {})
        grid = QGridLayout()
        for row, f in enumerate(used):
            grid.addWidget(Swatch(f.rgb, 20), row, 0)
            grid.addWidget(label("%s · %s · %s%s" % (tr("filament_n", n=f.index + 1), f.type or "?",
                                                    ace.rgb_hex(f.rgb) or tr("colour_unknown_short"),
                                                    ("  (%.1f g)" % f.used_g) if f.used_g else "")), row, 1)
            grid.addWidget(label("→", "muted"), row, 2)
            box = QComboBox()
            box.addItem(tr("choose_slot"), None)
            for s in slots:
                box.addItem(colour_icon(s.color, 16, empty=s.empty, colours=s.colors), ace_view.combo_text(s), s.key)
                box.setItemData(box.count() - 1, ace_view.tooltip(s), Qt.ToolTipRole)
            if len(used) == 1:
                box.addItem(tr("external_spool"), ace.EXTERNAL)
            want = old.get(f.index)
            if want is None:
                lm = last_map.get(str(f.index))
                slot = next((s for s in slots if s.key == lm and s.ready and ace.family(s.type) == ace.family(f.type)), None)
                want = slot.key if slot else suggestion.get(f.index)
            if want is None and not slots and len(used) == 1:
                want = ace.EXTERNAL
            idx = box.findData(want) if want is not None else 0
            box.setCurrentIndex(max(0, idx))
            box.currentIndexChanged.connect(lambda *_: self._timer.start())
            box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            grid.addWidget(box, row, 3)
            self.slot_boxes[f.index] = box
        grid.setColumnStretch(3, 1)
        self.map_lay.addLayout(grid)
        r = QHBoxLayout()
        b_auto = QPushButton(tr("auto_map"))
        b_auto.clicked.connect(self.auto_map)
        b_ref = QPushButton(tr("refresh_ace"))
        b_ref.clicked.connect(self.refresh_printer)
        r.addWidget(b_auto)
        r.addWidget(b_ref)
        r.addStretch(1)
        self.map_lay.addLayout(r)

    def mapping(self):
        return {fi: box.currentData() for fi, box in self.slot_boxes.items() if box.currentData() is not None}

    def auto_map(self):
        st = self.status_snapshot()
        sug = ace.suggest(self.info.used_filaments, st.ace_units if st else {})
        for fi, box in self.slot_boxes.items():
            if fi in sug:
                box.setCurrentIndex(max(0, box.findData(sug[fi])))
        self.recheck()

    def refresh_printer(self):
        c = self.conn()
        if c:
            self.status.setText(tr("ace_waiting"))
            run_async(c.refresh_ace, on_done=lambda _r: self.status.setText(""),
                      on_fail=lambda e: self.status.setText(self._lan_text(e)))

    # -- options ------------------------------------------------------------------------------------------------
    def _build_options(self):
        _clear(self.opt_lay)
        self.option_boxes = {}
        st = self.status_snapshot()
        feats = (st.features if st else {}) or {}
        self._feat_sig = tuple(sorted(feats.items()))
        model = self.model()
        last = (self.last or {}).get("options", {})
        defaults = {k: v["default"] for k, v in printers.PRINT_OPTIONS.items()}
        hidden = []
        for key in OPTION_KEYS:
            meta = printers.PRINT_OPTIONS[key]
            if key not in model.print_options:
                continue
            if not feats.get(meta["feature"]):
                hidden.append(tr("feature_not_reported", opt=tr("opt_" + key), flag=meta["feature"]))
                continue
            cb = QCheckBox(tr("opt_" + key))
            cb.setChecked(bool(last.get(key, defaults[key])))
            if meta["status"] == "field":
                cb.setToolTip(tr("opt_unverified"))
            cb.toggled.connect(lambda *_: self._timer.start())
            self.opt_lay.addWidget(cb)
            self.option_boxes[key] = cb
        reasons = hidden + [tr(v) for v in printers.UNSUPPORTED_OPTIONS.values()]
        if reasons:
            self.opt_lay.addWidget(label(tr("not_available"), "muted"))
            for r in reasons:
                self.opt_lay.addWidget(label("•  " + r, "muted", wrap=True))

    def options(self):
        return {k: cb.isChecked() for k, cb in self.option_boxes.items()}

    # -- temperatures -------------------------------------------------------------------------------------------
    def _build_temps(self):
        info = self.info
        self.temps_enabled = info.has_config_block or bool(info.start_macro)
        self.temp_lay.addWidget(label(tr("temp_note"), "muted", wrap=True))
        if not self.temps_enabled:
            self.temp_lay.addWidget(label(tr("temps_disabled"), wrap=True))
            return
        grid = QGridLayout()
        heads = ["", tr("material_profile"), tr("first_layer"), tr("other_layers"), ""]
        for c, h in enumerate(heads):
            grid.addWidget(label(h, "muted"), 0, c)
        self.temp_rows = {}
        for r, f in enumerate(info.used_filaments, 1):
            sw = QWidget()
            sl = QHBoxLayout(sw)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.addWidget(Swatch(f.rgb, 16))
            sl.addWidget(label("%s %s" % (tr("filament_n", n=f.index + 1), f.type)))
            grid.addWidget(sw, r, 0)
            prof = QComboBox()
            prof.addItem(tr("as_sliced"), None)
            for m in self.ctx.materials.items:
                prof.addItem("%s (%s)" % (m.name, m.type), m.id)
            grid.addWidget(prof, r, 1)
            first, other = QSpinBox(), QSpinBox()
            for sp, val in ((first, f.nozzle_first), (other, f.nozzle_other)):
                sp.setRange(0, 350)
                sp.setSuffix(" °C")
                sp.setValue(int(val or 0))
                sp.valueChanged.connect(lambda *_: self._timer.start())
            grid.addWidget(first, r, 2)
            grid.addWidget(other, r, 3)
            rng = label("", "muted")
            grid.addWidget(rng, r, 4)
            self.temp_rows[f.index] = {"profile": prof, "first": first, "other": other, "range": rng, "f": f}
            prof.currentIndexChanged.connect(lambda _i, fi=f.index: self._profile_chosen(fi))
        r = len(info.used_filaments) + 1
        b1, b2 = metadata.original_bed(info)
        self.orig_bed = (b1, b2)
        self.bed_first, self.bed_other = QSpinBox(), QSpinBox()
        for sp, val in ((self.bed_first, b1), (self.bed_other, b2)):
            sp.setRange(0, 130)
            sp.setSuffix(" °C")
            sp.setValue(int(val or 0))
            sp.valueChanged.connect(lambda *_: self._timer.start())
        grid.addWidget(label(tr("bed_temp")), r, 0)
        grid.addWidget(self.bed_first, r, 2)
        grid.addWidget(self.bed_other, r, 3)
        self.bed_range = label("", "muted")
        grid.addWidget(self.bed_range, r, 4)
        self.chamber_label = label(tr("chamber_temp"))
        self.chamber = QSpinBox()
        self.chamber.setRange(0, 65)
        self.chamber.setSuffix(" °C")
        self.chamber.setSpecialValueText(tr("chamber_off"))
        self.orig_chamber = max((f.chamber or 0 for f in info.used_filaments), default=0)
        self.chamber.setValue(self.orig_chamber)
        self.chamber.valueChanged.connect(lambda *_: self._timer.start())
        grid.addWidget(self.chamber_label, r + 1, 0)
        grid.addWidget(self.chamber, r + 1, 2)
        self.temp_lay.addLayout(grid)
        b = QPushButton(tr("reset_temps"))
        b.clicked.connect(self.reset_temps)
        row = QHBoxLayout()
        row.addWidget(b)
        row.addStretch(1)
        self.temp_lay.addLayout(row)
        for fi in self.temp_rows:
            self._suggest_profile(fi)

    def _suggest_profile(self, fi):
        row = self.temp_rows[fi]
        m = self.ctx.materials.best_for(row["f"].type, row["f"].name)
        row["matched"] = m

    def _profile_chosen(self, fi):
        row = self.temp_rows[fi]
        mid = row["profile"].currentData()
        f = row["f"]
        if mid is None:
            row["first"].setValue(int(f.nozzle_first or 0))
            row["other"].setValue(int(f.nozzle_other or 0))
        else:
            m = self.ctx.materials.get(mid).for_printer(self.model().model_id)
            row["first"].setValue(m.nozzle_first)
            row["other"].setValue(m.nozzle_other)
            if len(self.temp_rows) == 1 or fi == self.info.used_filaments[0].index:
                self.bed_first.setValue(m.bed_first)
                self.bed_other.setValue(m.bed_other)
            if self.model().chamber_heater and m.chamber:
                self.chamber.setValue(m.chamber)
        self.recheck()

    def reset_temps(self):
        for fi, row in self.temp_rows.items():
            row["profile"].setCurrentIndex(0)
            row["first"].setValue(int(row["f"].nozzle_first or 0))
            row["other"].setValue(int(row["f"].nozzle_other or 0))
        self.bed_first.setValue(int(self.orig_bed[0] or 0))
        self.bed_other.setValue(int(self.orig_bed[1] or 0))
        self.chamber.setValue(self.orig_chamber)

    def _apply_limits(self):
        if not self.temps_enabled:
            return
        model = self.model()
        top = model.nozzle_max or 300
        for row in self.temp_rows.values():
            for k in ("first", "other"):
                row[k].setMaximum(max(top, row[k].value()))
        has_chamber = model.chamber_heater
        self.chamber_label.setVisible(has_chamber)
        self.chamber.setVisible(has_chamber)
        if has_chamber:
            self.chamber.setMaximum(model.chamber_max)

    def _range_for(self, fi):
        row = self.temp_rows[fi]
        mid = row["profile"].currentData()
        m = self.ctx.materials.get(mid) if mid else row.get("matched")
        if m:
            m = m.for_printer(self.model().model_id)
            return tuple(m.nozzle_range), tuple(m.bed_range), m.max_volumetric
        f = row["f"]
        if f.range_low and f.range_high:
            return (f.range_low, f.range_high), None, None
        return None, None, None

    def modifications(self):
        mods = modify.Modifications()
        if self.temps_enabled:
            for fi, row in self.temp_rows.items():
                f = row["f"]
                if row["first"].value() != (f.nozzle_first or 0):
                    mods.nozzle_first[fi] = row["first"].value()
                if row["other"].value() != (f.nozzle_other or 0):
                    mods.nozzle_other[fi] = row["other"].value()
            if mods.nozzle_first or mods.nozzle_other:  # complete tables keep per-tool decisions exact
                for fi, row in self.temp_rows.items():
                    mods.nozzle_first.setdefault(fi, row["first"].value())
                    mods.nozzle_other.setdefault(fi, row["other"].value())
            if self.bed_first.value() != (self.orig_bed[0] or 0):
                mods.bed_first = self.bed_first.value()
            if self.bed_other.value() != (self.orig_bed[1] or 0):
                mods.bed_other = self.bed_other.value()
            if self.model().chamber_heater and self.chamber.value() != self.orig_chamber:
                mods.chamber = self.chamber.value()
        if hasattr(self, "speed_pct"):
            mods.speed_pct = self.speed_pct.value()
            mods.flow_pct = self.flow_pct.value()
        for attr, key in (("part_fan", "part"), ("aux_fan", "aux"), ("chamber_fan", "chamber")):
            mode, val = self.fan_controls[key]
            setattr(mods, attr, modify.FanOverride(mode.currentData(), val.value()))
        return mods

    # -- more ---------------------------------------------------------------------------------------------------
    def _build_more(self):
        lay = self.more_lay
        grid = QGridLayout()
        r = 0
        self.speed_mode = QComboBox()
        self.speed_mode.addItem(tr("speed_mode_keep"), None)
        for m in (1, 2, 3):
            self.speed_mode.addItem(tr("speed_%d" % m), m)
        grid.addWidget(label(tr("speed_mode")), r, 0)
        grid.addWidget(self.speed_mode, r, 1)
        r += 1
        if self.ctx.settings.get("advanced_overrides"):
            self.speed_pct, self.flow_pct = QSpinBox(), QSpinBox()
            self.speed_pct.setRange(*jobs.SPEED_RANGE)
            self.flow_pct.setRange(*jobs.FLOW_RANGE)
            for sp in (self.speed_pct, self.flow_pct):
                sp.setValue(100)
                sp.setSuffix(" %")
                sp.valueChanged.connect(lambda *_: self._timer.start())
            grid.addWidget(label(tr("speed_pct")), r, 0)
            grid.addWidget(self.speed_pct, r, 1)
            r += 1
            grid.addWidget(label(tr("flow_pct")), r, 0)
            grid.addWidget(self.flow_pct, r, 1)
            grid.addWidget(label(tr("flow_experimental"), "muted", wrap=True), r, 2)
            r += 1
        self.fan_controls = {}
        for key, text in (("part", tr("part_fan")), ("aux", tr("aux_fan")), ("chamber", tr("chamber_fan"))):
            mode = QComboBox()
            for m in ("asis", "scale", "fixed", "off"):
                mode.addItem(tr("fan_" + m), m)
            val = QSpinBox()
            val.setRange(0, 200)
            val.setValue(100)
            val.setSuffix(" %")
            val.setEnabled(False)
            mode.currentIndexChanged.connect(lambda _i, m_=mode, v_=val: (v_.setEnabled(m_.currentData() in ("scale", "fixed")),
                                                                         v_.setMaximum(200 if m_.currentData() == "scale" else 100),
                                                                         self._timer.start()))
            grid.addWidget(label(text), r, 0)
            grid.addWidget(mode, r, 1)
            grid.addWidget(val, r, 2)
            self.fan_controls[key] = (mode, val)
            r += 1
        grid.setColumnStretch(3, 1)
        lay.addLayout(grid)
        lay.addWidget(label(tr("completion"), "h2"))
        self.c_notify = QCheckBox(tr("completion_notify"))
        self.c_light = QCheckBox(tr("completion_light"))
        comp = self.ctx.settings.get("completion") or {}
        self.c_notify.setChecked(bool(comp.get("notify", True)))
        self.c_light.setChecked(bool(comp.get("light_off", False)))
        lay.addWidget(self.c_notify)
        lay.addWidget(self.c_light)
        lay.addWidget(label(tr("completion_note"), "muted", wrap=True))
        lay.addWidget(label("ⓘ " + tr("needs_reslice"), "muted", wrap=True))

    def _restore_more(self):
        last = self.last or {}
        sm = last.get("speed_mode")
        self.speed_mode.setCurrentIndex(max(0, self.speed_mode.findData(sm)))
        for key, (mode, val) in self.fan_controls.items():
            saved = (last.get("fans") or {}).get(key)
            if saved:
                mode.setCurrentIndex(max(0, mode.findData(saved[0])))
                val.setValue(int(saved[1]))

    # -- checks -------------------------------------------------------------------------------------------------
    def build_request(self):
        ranges, bed_range, mvs = {}, None, []
        if self.temps_enabled:
            for fi in self.temp_rows:
                n, b, v = self._range_for(fi)
                if n:
                    ranges[fi] = n
                if b and bed_range is None:
                    bed_range = b
                if v:
                    mvs.append(v)
        return jobs.SendRequest(info=self.info, printer_id=self.printer_id or "", model=self.model(),
                                mapping=self.mapping(), options=self.options(), mods=self.modifications(),
                                speed_mode=self.speed_mode.currentData(), ranges=ranges, bed_range=bed_range,
                                max_volumetric=min(mvs) if mvs else None)

    def _issue_text(self, i):
        fil = tr("filament_n", n=(i.filament or 0) + 1) if i.filament is not None else ""
        slot = i.slot or ""
        if slot and ":" in slot:
            b, s = slot.split(":")
            slot = ("ACE %d · %d" % (int(b) + 1, int(s) + 1)) if int(b) >= 0 else slot
        key = "iss_" + i.code
        return tr(key, fil=fil, slot=slot, detail=i.detail) if key in T else "%s %s" % (i.code, i.detail)

    def recheck(self):
        if self.info is None or self._busy:
            return
        st = self.status_snapshot()
        req = self.build_request()
        issues = jobs.check(req, st, st.ace_units if st else {})
        if not self.printer_id:
            issues.insert(0, ace.Issue("error", "printer_offline"))
        self.issues.set_items([(i.level, self._issue_text(i)) for i in issues])
        self.can_send = not ace.has_errors(issues)
        self.b_send.setEnabled(self.can_send)
        self.status.setText("" if self.can_send else tr("cannot_send"))
        if self.temps_enabled:
            for fi, row in self.temp_rows.items():
                rng = req.ranges.get(fi)
                row["range"].setText("%d–%d °C" % rng if rng else "")
                bad = any(check_temperature(row[k].value(), rng) != "ok" for k in ("first", "other")) if rng else False
                over = any(row[k].value() > self.model().nozzle_max for k in ("first", "other")) if self.model().model_id else False
                colour = "#E5484D" if over else ("#E8A317" if bad else "")
                for k in ("first", "other"):
                    row[k].setStyleSheet("QSpinBox { color: %s; }" % colour if colour else "")
            if req.bed_range:
                self.bed_range.setText("%d–%d °C" % tuple(req.bed_range))

    # -- actions ------------------------------------------------------------------------------------------------
    def save_copy(self):
        req = self.build_request()
        dest, _ = QFileDialog.getSaveFileName(self, tr("save_copy"), str(self.path.with_name(self.path.stem + "_bridge.gcode")),
                                              "G-code (*.gcode)")
        if not dest:
            return
        if Path(dest).resolve() == self.path.resolve():
            QMessageBox.warning(self, tr("error"), "refusing to overwrite the original G-code")
            return

        def work():
            res = modify.write_copy(self.info, req.mods, dest)
            problems = modify.verify_copy(dest, {"nozzle_max": req.model.nozzle_max or 300,
                                                 "bed_max": req.model.bed_max or 110,
                                                 "chamber_max": req.model.chamber_max})
            if problems:
                Path(dest).unlink(missing_ok=True)
                raise LanError("copy_failed_verification", "; ".join("%s line %d: %s" % p for p in problems[:5]))
            return res
        run_async(work, on_done=lambda r: self.status.setText(tr("copy_saved", path=dest)),
                  on_fail=lambda e: QMessageBox.warning(self, tr("error"), self._lan_text(e)))

    def _lan_text(self, e):
        code = getattr(e, "code", "")
        key = "lan_" + str(code)
        if key in T:
            return tr(key, detail=getattr(e, "detail", ""))
        return str(e)

    def send(self):
        self.recheck()
        if not self.can_send:
            return
        req = self.build_request()
        c = self.conn()
        fil = ", ".join("%s %s" % (f.type, ("%.1f g" % f.used_g) if f.used_g else "") for f in self.info.used_filaments)
        q = tr("confirm_print", printer=c.cfg.name, name=self.info.model_name, time=duration(self.info.estimated_time_s), fil=fil)
        if QMessageBox.question(self, tr("send_print"), q, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._busy = True
        for w in (self.b_send, self.b_copy, self.right.parentWidget()):
            w.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status.setText(tr("preparing_copy"))

        def work(progress):
            res = jobs.prepare_copy(req)
            progress(("upload", 0, 1))
            return jobs.send(c, req, res, progress=lambda s, t: progress(("bytes", s, t)),
                             log=lambda step: progress((step, 0, 0)))

        def on_progress(args):
            kind, a, b = args[0]
            if kind == "bytes":
                self.progress.setRange(0, 100)
                pct = int(a * 100 / max(1, b))
                self.progress.setValue(pct)
                self.status.setText(tr("uploading", pct=pct))
            elif kind == "start":
                self.progress.setRange(0, 0)
                self.status.setText(tr("starting"))

        run_async(work, on_done=lambda r: self._sent(req), on_fail=self._failed, on_progress=on_progress)

    def _sent(self, req):
        self._remember(req)
        self.sent.emit(self.printer_id, self.info.model_name)
        comp = {"notify": self.c_notify.isChecked(), "light_off": self.c_light.isChecked()}
        self.ctx.settings.set("completion", comp)
        if hasattr(self.ctx, "watch_completion"):
            self.ctx.watch_completion(self.printer_id, self.info.model_name, comp)
        QMessageBox.information(self, tr("send_print"), tr("started", printer=self.conn().cfg.name))
        self.accept()

    def _failed(self, e):
        self._busy = False
        self.progress.setVisible(False)
        for w in (self.b_send, self.b_copy, self.right.parentWidget()):
            w.setEnabled(True)
        msg = self._lan_text(e)
        self.status.setText(tr("send_failed", msg=msg))
        QMessageBox.warning(self, tr("send_print"), tr("send_failed", msg=msg))
        self.recheck()

    def _remember(self, req):
        choices = {"options": req.options, "speed_mode": req.speed_mode,
                   "mapping": {str(k): v for k, v in req.mapping.items()},
                   "fans": {k: (m.currentData(), v.value()) for k, (m, v) in self.fan_controls.items()}}
        self.ctx.settings.remember(self.printer_id, choices)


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
