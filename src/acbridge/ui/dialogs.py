"""Add/edit printer, network search, settings and about."""

import ipaddress
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QSpinBox, QVBoxLayout)

from .. import __version__
from ..core import orca
from ..core.lan import discovery, handshake, identity
from ..core.settings import PrinterConfig
from ..i18n import tr
from ..paths import config_dir, data_dir
from .widgets import label, run_async


class PrinterDialog(QDialog):
    def __init__(self, cfg: PrinterConfig = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("edit") if cfg else tr("add_printer"))
        self.cfg = cfg or PrinterConfig()
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(self.cfg.name)
        self.host = QLineEdit(self.cfg.host)
        self.host.setPlaceholderText("192.168.1.50")
        form.addRow(tr("printer_name"), self.name)
        form.addRow(tr("ip_address"), self.host)
        lay.addLayout(form)
        adv = QGroupBox(tr("advanced"))
        af = QFormLayout(adv)
        self.info_port = QSpinBox()
        self.info_port.setRange(1, 65535)
        self.info_port.setValue(self.cfg.info_port)
        self.mqtt_port = QSpinBox()
        self.mqtt_port.setRange(1, 65535)
        self.mqtt_port.setValue(self.cfg.mqtt_port)
        self.tls = QCheckBox(tr("use_tls"))
        self.tls.setChecked(self.cfg.use_tls)
        self.auto = QCheckBox(tr("auto_connect"))
        self.auto.setChecked(self.cfg.auto_connect)
        af.addRow(tr("info_port"), self.info_port)
        af.addRow(tr("mqtt_port"), self.mqtt_port)
        af.addRow(self.tls)
        af.addRow(self.auto)
        lay.addWidget(adv)
        row = QHBoxLayout()
        self.test_btn = QPushButton(tr("test_connection"))
        self.test_btn.clicked.connect(self.test)
        row.addWidget(self.test_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.result = label("", wrap=True)
        lay.addWidget(self.result)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept_if_valid)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(440, 0)

    def _valid_host(self):
        h = self.host.text().strip()
        try:
            ipaddress.ip_address(h)
            return h
        except ValueError:
            return h if h and all(c.isalnum() or c in ".-" for c in h) else None

    def test(self):
        host = self._valid_host()
        if not host:
            self.result.setText(tr("ip_invalid"))
            return
        self.test_btn.setEnabled(False)
        self.result.setText(tr("connecting"))

        def done(info):
            self.test_btn.setEnabled(True)
            lan = str(info.get("ctrlType", "")).lower() == "lan"
            self.result.setText(tr("test_ok", model=info.get("modelName", "?"), mode=info.get("modelId", "?"),
                                   lan=tr("yes") if lan else tr("no") + " – " + tr("cloud_mode")))
            self.cfg.model_id = str(info.get("modelId") or self.cfg.model_id)
            self.cfg.serial = str(info.get("cn") or "")
            if self.cfg.serial.startswith("SIM-"):
                self.cfg.simulator = True
            if not self.name.text().strip():
                self.name.setText(str(info.get("deviceName") or info.get("modelName") or host))

        def fail(e):
            self.test_btn.setEnabled(True)
            self.result.setText(tr("test_fail", msg=getattr(e, "detail", "") or str(e)))
        run_async(handshake.get_info, host, self.info_port.value(), 4, on_done=done, on_fail=fail)

    def accept_if_valid(self):
        host = self._valid_host()
        if not host:
            self.result.setText(tr("ip_invalid"))
            return
        self.cfg.name = self.name.text().strip() or host
        self.cfg.host = host
        self.cfg.info_port = self.info_port.value()
        self.cfg.mqtt_port = self.mqtt_port.value()
        self.cfg.use_tls = self.tls.isChecked()
        self.cfg.auto_connect = self.auto.isChecked()
        self.accept()


class DiscoverDialog(QDialog):
    def __init__(self, settings, extra=(), parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(tr("discover"))
        lay = QVBoxLayout(self)
        self.status = label(tr("searching"), wrap=True)
        lay.addWidget(self.status)
        self.list = QListWidget()
        lay.addWidget(self.list)
        row = QHBoxLayout()
        b_orca = QPushButton(tr("import_orca"))
        b_orca.clicked.connect(self.import_orca)
        row.addWidget(b_orca)
        row.addStretch(1)
        self.b_add = QPushButton(tr("add_selected"))
        self.b_add.setObjectName("primary")
        self.b_add.clicked.connect(self.accept)
        row.addWidget(self.b_add)
        b_close = QPushButton(tr("close"))
        b_close.clicked.connect(self.reject)
        row.addWidget(b_close)
        lay.addLayout(row)
        self.resize(520, 360)
        self.found = []
        run_async(discovery.discover, list(extra), on_done=self.show_found, on_fail=lambda e: self.show_found([]))

    def show_found(self, found):
        self.found = found
        self.list.clear()
        self.status.setText(tr("found_n", n=len(found)) if found else tr("found_none"))
        for f in found:
            exists = self.settings.find_by_host(f.ip, f.port)
            text = "%s  –  %s  (%s:%d)" % (f.name, f.model_name, f.ip, f.port)
            if not f.lan_mode:
                text += "  ⚠ " + tr("cloud_mode")
            if exists:
                text += "  · " + tr("already_added")
            it = QListWidgetItem(text)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if exists or not f.lan_mode else Qt.Checked)
            it.setData(Qt.UserRole, f)
            self.list.addItem(it)

    def import_orca(self):
        items = orca.import_printers()
        if not items:
            QMessageBox.information(self, tr("import_orca"), tr("import_orca_none"))
            return
        extra = [(host, 18910) for _, host, _ in items]
        self.status.setText(tr("searching"))
        run_async(lambda: [discovery.probe(h, p) for h, p in extra], on_done=lambda r: self.show_found(
            self.found + [x for x in r if x and all(x.ip != f.ip for f in self.found)]))

    def selected(self):
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.checkState() == Qt.Checked:
                f = it.data(Qt.UserRole)
                out.append(PrinterConfig(name=f.name, host=f.ip, info_port=f.port, model_id=f.model_id,
                                         serial=f.serial, simulator=f.serial.startswith("SIM-"),
                                         use_tls=True))
        return out


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(tr("settings"))
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.theme = QComboBox()
        for k in ("system", "dark", "light"):
            self.theme.addItem(tr("theme_" + k), k)
        self.theme.setCurrentIndex(["system", "dark", "light"].index(settings.get("theme") or "system"))
        form.addRow(tr("theme"), self.theme)
        self.open_on_export = QCheckBox(tr("open_on_export"))
        self.open_on_export.setChecked(bool(settings.get("open_on_export")))
        self.remember = QCheckBox(tr("remember_last"))
        self.remember.setChecked(bool(settings.get("remember_last")))
        self.adv = QCheckBox(tr("advanced_overrides"))
        self.adv.setChecked(bool(settings.get("advanced_overrides")))
        form.addRow(self.open_on_export)
        form.addRow(self.remember)
        form.addRow(self.adv)
        from ..core import autostart
        self.autostart = QCheckBox(tr("autostart"))
        self.autostart.setChecked(autostart.enabled())
        self.autostart.setEnabled(autostart.available() or autostart.enabled())
        self.autostart.setToolTip(tr("autostart_tip"))
        form.addRow(self.autostart)
        lay.addLayout(form)

        og = QGroupBox(tr("orca_integration"))
        ol = QVBoxLayout(og)
        self.orca_status = label("", wrap=True)
        ol.addWidget(self.orca_status)
        r = QHBoxLayout()
        b_inst = QPushButton(tr("orca_install"))
        b_inst.clicked.connect(self.orca_install)
        b_un = QPushButton(tr("orca_uninstall"))
        b_un.clicked.connect(self.orca_uninstall)
        b_copy = QPushButton(tr("orca_copy"))
        b_copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(orca.hook_command()))
        for b in (b_inst, b_un, b_copy):
            r.addWidget(b)
        r.addStretch(1)
        ol.addLayout(r)
        ol.addWidget(label(tr("orca_manual"), "muted", wrap=True))
        lay.addWidget(og)

        ig = QGroupBox(tr("identity"))
        il = QVBoxLayout(ig)
        self.id_status = label("", wrap=True)
        il.addWidget(self.id_status)
        r2 = QHBoxLayout()
        b_s = QPushButton(tr("identity_search"))
        b_s.clicked.connect(self.id_search)
        b_c = QPushButton(tr("identity_choose"))
        b_c.clicked.connect(self.id_choose)
        b_f = QPushButton(tr("identity_forget"))
        b_f.clicked.connect(self.id_forget)
        for b in (b_s, b_c, b_f):
            r2.addWidget(b)
        r2.addStretch(1)
        il.addLayout(r2)
        lay.addWidget(ig)

        lay.addWidget(label(tr("privacy"), "muted", wrap=True))
        r3 = QHBoxLayout()
        b_data = QPushButton(tr("data_folder"))
        b_data.clicked.connect(lambda: open_folder(data_dir()))
        r3.addWidget(b_data)
        b_log = QPushButton(tr("export_log"))
        b_log.setToolTip(tr("export_log_tip"))
        b_log.clicked.connect(self.export_log)
        r3.addWidget(b_log)
        b_about = QPushButton(tr("about"))
        b_about.clicked.connect(lambda: QMessageBox.about(self, tr("about"), tr("about_text", v=__version__)))
        r3.addWidget(b_about)
        r3.addStretch(1)
        lay.addLayout(r3)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(560, 0)
        self.refresh()

    def refresh(self):
        n = sum(1 for x in orca.scan() if x["installed"])
        self.orca_status.setText(tr("orca_status", n=n))
        self.id_status.setText(tr("identity_found") if identity.stored() else tr("identity_not_found"))

    def orca_install(self):
        if orca.orca_running():
            QMessageBox.warning(self, tr("orca_integration"), tr("orca_running"))
            return
        create = []
        if not any(x["anycubic"] for x in orca.scan()):
            if QMessageBox.question(self, tr("orca_integration"), tr("orca_create_q")) == QMessageBox.Yes:
                create = [n for n, _ in orca.system_process_presets() if n.startswith("0.20mm Standard") and "0.4 nozzle" in n]
        r = orca.install(create_for=create)
        QMessageBox.information(self, tr("orca_integration"), tr("orca_done", p=len(r["patched"]), c=len(r["created"]),
                                                                b=r["backup"] or "–"))
        self.refresh()

    def orca_uninstall(self):
        if orca.orca_running():
            QMessageBox.warning(self, tr("orca_integration"), tr("orca_running"))
            return
        r = orca.uninstall()
        QMessageBox.information(self, tr("orca_integration"), tr("orca_removed", n=len(r["removed"]) + len(r["deleted"])))
        self.refresh()

    def id_search(self):
        identity.ensure(self.settings.get("identity_search_dirs") or ())
        self.refresh()

    def id_choose(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("identity_choose"), "", "cloud_mqtt (*.dll *.dylib *.so);;*")
        if path:
            found = identity.extract_from_file(path)
            if found:
                identity.save(*found)
            else:
                QMessageBox.warning(self, tr("identity"), tr("identity_not_found"))
        self.refresh()

    def id_forget(self):
        identity.forget()
        self.refresh()

    def export_log(self):
        from ..core import diagnostics
        path, _ = QFileDialog.getSaveFileName(self, tr("export_log"), str(Path.home() / "AnycubicBridge-log-anonymized.txt"),
                                              "Text (*.txt)")
        if not path:
            return
        try:
            diagnostics.export_log(path, printer_names=[p.name for p in self.settings.printers()])
        except OSError as e:
            QMessageBox.warning(self, tr("export_log"), str(e))
            return
        QMessageBox.information(self, tr("export_log"), tr("export_log_done", path=path))

    def save(self):
        self.settings.set("theme", self.theme.currentData(), save=False)
        self.settings.set("open_on_export", self.open_on_export.isChecked(), save=False)
        self.settings.set("remember_last", self.remember.isChecked(), save=False)
        self.settings.set("advanced_overrides", self.adv.isChecked(), save=True)
        from ..core import autostart
        if self.autostart.isEnabled() and self.autostart.isChecked() != autostart.enabled():
            autostart.set_enabled(self.autostart.isChecked())
        self.accept()


def open_folder(path):
    path = str(path)
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606 - the user's own folder
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
