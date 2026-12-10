"""Create, edit and delete material profiles, with optional overrides per printer model."""

from copy import deepcopy

from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLineEdit,
                               QListWidget, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget, QCheckBox)

from ..core import printers
from ..core.materials import Material
from ..i18n import tr
from .widgets import label

TYPES = ["PLA", "PETG", "ABS", "ASA", "TPU", "PA", "PC", "PVA", "HIPS"]


def _spin(lo, hi, val, suffix=" °C"):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(int(val))
    s.setSuffix(suffix)
    return s


class MaterialsDialog(QDialog):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle(tr("materials_title"))
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.show_item)
        left.addWidget(self.list)
        for text, fn in ((tr("new_profile"), self.new), (tr("duplicate"), self.duplicate), (tr("delete"), self.delete),
                         (tr("reset_defaults"), self.reset)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            left.addWidget(b)
        root.addLayout(left, 1)

        right = QVBoxLayout()
        form = QFormLayout()
        self.name = QLineEdit()
        self.type = QComboBox()
        self.type.setEditable(True)
        self.type.addItems(TYPES)
        self.n1, self.n2 = _spin(150, 300, 210), _spin(150, 300, 210)
        self.b1, self.b2 = _spin(0, 120, 60), _spin(0, 120, 60)
        self.nlo, self.nhi = _spin(150, 300, 190), _spin(150, 300, 230)
        self.blo, self.bhi = _spin(0, 120, 40), _spin(0, 120, 70)
        self.ch = _spin(0, 65, 0)
        self.mvs = QDoubleSpinBox()
        self.mvs.setRange(1, 60)
        self.mvs.setSuffix(" mm³/s")
        self.fan = _spin(0, 100, 100, " %")
        nr, br = QWidget(), QWidget()
        for w, a, b in ((nr, self.nlo, self.nhi), (br, self.blo, self.bhi)):
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(a)
            h.addWidget(label("–"))
            h.addWidget(b)
        form.addRow(tr("mat_name"), self.name)
        form.addRow(tr("mat_type"), self.type)
        form.addRow(tr("nozzle_first"), self.n1)
        form.addRow(tr("nozzle_other"), self.n2)
        form.addRow(tr("bed_first"), self.b1)
        form.addRow(tr("bed_other"), self.b2)
        form.addRow(tr("nozzle_range"), nr)
        form.addRow(tr("bed_range"), br)
        form.addRow(tr("chamber_temp"), self.ch)
        form.addRow(tr("max_volumetric"), self.mvs)
        form.addRow(tr("part_fan_pct"), self.fan)
        right.addLayout(form)

        pg = QGroupBox(tr("per_printer"))
        pf = QFormLayout(pg)
        self.pmodel = QComboBox()
        for m in printers.models().values():
            self.pmodel.addItem(m.name, m.model_id)
        self.pmodel.currentIndexChanged.connect(self.show_override)
        self.p_on = QCheckBox(tr("per_printer"))
        self.pn1, self.pn2 = _spin(150, 300, 210), _spin(150, 300, 210)
        self.pb1, self.pb2 = _spin(0, 120, 60), _spin(0, 120, 60)
        pf.addRow(tr("printer_model"), self.pmodel)
        pf.addRow(self.p_on)
        pf.addRow(tr("nozzle_first"), self.pn1)
        pf.addRow(tr("nozzle_other"), self.pn2)
        pf.addRow(tr("bed_first"), self.pb1)
        pf.addRow(tr("bed_other"), self.pb2)
        right.addWidget(pg)
        row = QHBoxLayout()
        row.addStretch(1)
        b_save = QPushButton(tr("save"))
        b_save.setObjectName("primary")
        b_save.clicked.connect(self.save_current)
        b_close = QPushButton(tr("close"))
        b_close.clicked.connect(self.accept)
        row.addWidget(b_save)
        row.addWidget(b_close)
        right.addLayout(row)
        root.addLayout(right, 2)
        self.current = None
        self._overrides = {}
        self.reload()
        self.resize(760, 560)

    def reload(self, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        for m in self.store.items:
            self.list.addItem("%s  (%s)" % (m.name, m.type))
        self.list.blockSignals(False)
        idx = next((i for i, m in enumerate(self.store.items) if m.id == select), 0)
        if self.store.items:
            self.list.setCurrentRow(idx)
            self.show_item(idx)

    def show_item(self, row):
        if not 0 <= row < len(self.store.items):
            return
        m = self.store.items[row]
        self.current = deepcopy(m)
        self._overrides = deepcopy(m.per_printer)
        self.name.setText(m.name)
        self.type.setCurrentText(m.type)
        self.n1.setValue(m.nozzle_first)
        self.n2.setValue(m.nozzle_other)
        self.b1.setValue(m.bed_first)
        self.b2.setValue(m.bed_other)
        self.nlo.setValue(m.nozzle_range[0])
        self.nhi.setValue(m.nozzle_range[1])
        self.blo.setValue(m.bed_range[0])
        self.bhi.setValue(m.bed_range[1])
        self.ch.setValue(m.chamber)
        self.mvs.setValue(float(m.max_volumetric))
        self.fan.setValue(m.part_fan_pct)
        self._shown_model = None
        self.show_override()

    def _store_override(self):
        if self.current is None:
            return
        mid = self._shown_model
        if self.p_on.isChecked():
            self._overrides[mid] = {"nozzle_first": self.pn1.value(), "nozzle_other": self.pn2.value(),
                                    "bed_first": self.pb1.value(), "bed_other": self.pb2.value()}
        else:
            self._overrides.pop(mid, None)

    def show_override(self):
        if getattr(self, "_shown_model", None) is not None and self.current is not None:
            self._store_override()
        mid = self.pmodel.currentData()
        self._shown_model = mid
        o = self._overrides.get(mid) or {}
        self.p_on.setChecked(bool(o))
        self.pn1.setValue(o.get("nozzle_first", self.n1.value()))
        self.pn2.setValue(o.get("nozzle_other", self.n2.value()))
        self.pb1.setValue(o.get("bed_first", self.b1.value()))
        self.pb2.setValue(o.get("bed_other", self.b2.value()))

    def save_current(self):
        if self.current is None:
            return
        self._store_override()
        m = self.current
        m.name = self.name.text().strip() or m.type
        m.type = self.type.currentText().strip().upper() or "PLA"
        m.nozzle_first, m.nozzle_other = self.n1.value(), self.n2.value()
        m.bed_first, m.bed_other = self.b1.value(), self.b2.value()
        m.nozzle_range = [min(self.nlo.value(), self.nhi.value()), max(self.nlo.value(), self.nhi.value())]
        m.bed_range = [min(self.blo.value(), self.bhi.value()), max(self.blo.value(), self.bhi.value())]
        m.chamber, m.max_volumetric, m.part_fan_pct = self.ch.value(), self.mvs.value(), self.fan.value()
        m.per_printer = deepcopy(self._overrides)
        self.store.upsert(m)
        self.reload(m.id)

    def new(self):
        m = Material(name=tr("new_profile"), type="PLA")
        self.store.upsert(m)
        self.reload(m.id)

    def duplicate(self):
        if self.current is None:
            return
        m = deepcopy(self.current)
        m.id = Material().id
        m.name += " (2)"
        self.store.upsert(m)
        self.reload(m.id)

    def delete(self):
        if self.current is None:
            return
        self.store.remove(self.current.id)
        self.current = None
        self.reload()

    def reset(self):
        if QMessageBox.question(self, tr("materials_title"), tr("confirm_reset_materials")) == QMessageBox.Yes:
            self.store.reset()
            self.reload()
