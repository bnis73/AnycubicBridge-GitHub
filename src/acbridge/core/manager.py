"""Keeps one connection per saved printer, reconnects, polls, and exposes commands. No Qt here: the UI wraps
the callbacks in signals."""

import copy
import logging
import threading
import time

from . import printers
from .lan import identity
from .lan.client import LanClient, LanError
from .lan.handshake import HandshakeError
from .lan.state import PrinterStatus, apply

log = logging.getLogger(__name__)
INFO_POLL_S = 15
ACE_POLL_S = 10   # fallback: the printer also pushes multiColorBox/autoUpdateInfo on changes


class PrinterConn:
    def __init__(self, cfg, on_change, identity_files=None):
        self.cfg = cfg
        self.on_change = on_change
        self.status = PrinterStatus()
        self.error = ""
        self.error_code = ""
        self.client = None
        self._identity = identity_files
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.RLock()
        self.enabled = cfg.auto_connect
        self._thread = threading.Thread(target=self._run, daemon=True, name="printer-" + cfg.id)
        self._thread.start()

    @property
    def model(self):
        return printers.get(self.cfg.model_id)

    def snapshot(self):
        with self._lock:
            return copy.deepcopy(self.status)

    def _changed(self):
        try:
            self.on_change(self.cfg.id)
        except Exception:  # noqa: BLE001
            log.exception("change callback")

    def _on_report(self, kind, payload):
        with self._lock:
            apply(self.status, kind, payload)
        self._changed()

    def _on_connection(self, up, reason):
        with self._lock:
            self.status.online = up
            if not up:
                self.status.state = "offline"
        if not up:
            self._wake.set()
        self._changed()

    def connect_now(self):
        self.enabled = True
        self._wake.set()

    def disconnect(self):
        self.enabled = False
        c = self.client
        if c:
            c.close()
        with self._lock:
            self.status.online = False
            self.status.state = "offline"
        self._changed()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self.client:
            self.client.close()

    def _run(self):
        backoff = 3
        last_info = last_ace = 0
        while not self._stop.is_set():
            if not self.enabled:
                self._wake.wait(1)
                self._wake.clear()
                continue
            c = self.client
            if c is None or not c.connected:
                try:
                    ident = None
                    if self.cfg.use_tls and not self.cfg.simulator:
                        ident = self._identity if self._identity is not None else identity.ensure()
                    c = LanClient(self.cfg.host, self.cfg.info_port, self.cfg.mqtt_port, identity=ident,
                                  use_tls=self.cfg.use_tls, on_report=self._on_report, on_connection=self._on_connection)
                    creds = c.connect()
                    self.client = c
                    self.error = self.error_code = ""
                    if creds.mode_id and creds.mode_id != self.cfg.model_id:
                        self.cfg.model_id = creds.mode_id
                    backoff = 3
                    last_info = last_ace = 0
                except (HandshakeError, LanError, OSError) as e:
                    self.error_code = getattr(e, "code", "error")
                    self.error = getattr(e, "detail", "") or str(e)
                    with self._lock:
                        self.status.online = False
                        self.status.state = "offline"
                    self._changed()
                    self._wake.wait(backoff)
                    self._wake.clear()
                    backoff = min(60, backoff * 2)
                    continue
            now = time.time()
            if now - last_info > INFO_POLL_S:
                last_info = now
                c.query_info()
            if now - last_ace > ACE_POLL_S:
                last_ace = now
                c.query_ace()
            self._wake.wait(1)
            self._wake.clear()

    # commands, run from worker threads by the UI -------------------------------------------------------------
    def _require(self):
        c = self.client
        if not c or not c.connected:
            raise LanError("not_connected")
        return c

    def pause(self):
        return self._require().pause()

    def resume(self):
        return self._require().resume()

    def stop_print(self):
        return self._require().stop()

    def refresh(self):
        c = self._require()
        c.query_info()
        c.query_ace()
        return True

    def refresh_ace(self):
        """Ask the ACE units for their complete state now (read-only)."""
        reply = self._require().query_ace()
        if reply is None:
            raise LanError("no_answer")
        return True

    def set_speed_mode(self, mode):
        return self._require().set_speed_mode(mode)

    def set_light(self, on):
        return self._require().set_light(on, self.model.light_type)


class PrinterManager:
    def __init__(self, settings, on_change=None):
        self.settings = settings
        self.on_change = on_change or (lambda pid: None)
        self.conns = {}

    def start(self):
        for cfg in self.settings.printers():
            self._add(cfg)

    def _add(self, cfg):
        if cfg.id in self.conns:
            return self.conns[cfg.id]
        conn = PrinterConn(cfg, self._changed)
        self.conns[cfg.id] = conn
        return conn

    def _changed(self, pid):
        conn = self.conns.get(pid)
        if conn and conn.cfg.model_id:
            saved = self.settings.printer(pid)
            if saved and saved.model_id != conn.cfg.model_id:
                saved.model_id = conn.cfg.model_id
                self.settings.upsert_printer(saved)
        self.on_change(pid)

    def add_printer(self, cfg):
        self.settings.upsert_printer(cfg)
        return self._add(cfg)

    def update_printer(self, cfg):
        self.settings.upsert_printer(cfg)
        old = self.conns.pop(cfg.id, None)
        if old:
            old.stop()
        return self._add(cfg)

    def remove_printer(self, pid):
        conn = self.conns.pop(pid, None)
        if conn:
            conn.stop()
        self.settings.remove_printer(pid)

    def get(self, pid):
        return self.conns.get(pid)

    def shutdown(self):
        for c in self.conns.values():
            c.stop()
