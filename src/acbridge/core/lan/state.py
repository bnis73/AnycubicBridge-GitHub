"""Fold the printer's MQTT reports into one status object.

Report types (topic suffix `<type>/report`): info, tempature (sic), fan, light, multiColorBox, print, status, file,
video. info is pushed slowly (about every 30 s to minutes); tempature and print are pushed on change, so every
type is consumed. `print` carries three shapes on one topic: an ack (taskid only), a settings snapshot and the
progress shape; only payloads with `progress` update progress.
"""

import time
from dataclasses import dataclass, field

from .. import ace

PRE_PRINT = {"preheating", "auto_leveling", "checking", "updated", "init", "hotbed_heating", "nozzle_heating",
             "nozzle_cooling", "nozzle_cooling_off", "hotbed_cooling_off", "nozzle_purging", "nozzle_wiping",
             "frequency_sweeping", "z_offset_calibrating", "extfilbox_filament_feeding", "ace_filament_feeding",
             "ace_filament_unfeeding", "vibrating", "flow_calibrating"}
PRINTING = PRE_PRINT | {"printing", "resuming", "resumed", "stopping"}
PAUSED = {"pausing", "paused", "pause"}
CANCEL_CODES = (None, 0, 200, 10601)


def normalise(raw):
    if raw in ("", "free", None):
        return "idle"
    if raw in PAUSED:
        return "paused"
    if raw == "finished":
        return "finished"
    if raw in ("stoped", "canceled", "cancelled"):
        return "cancelled"
    if raw == "failed":
        return "error"
    return "printing" if raw in PRINTING else "busy"


def _num(v, default=None):
    if isinstance(v, bool):
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


@dataclass
class PrinterStatus:
    online: bool = False
    raw_state: str = ""
    state: str = "offline"
    phase: str = ""
    preparing: bool = False
    printer_name: str = ""
    model_name: str = ""
    firmware: str = ""
    filename: str = ""
    progress: float = 0.0
    layer: int = 0
    total_layers: int = 0
    remaining_s: int | None = None
    nozzle_temp: float | None = None
    nozzle_target: float | None = None
    bed_temp: float | None = None
    bed_target: float | None = None
    chamber_temp: float | None = None
    chamber_target: float | None = None
    fan_pct: float | None = None
    aux_fan_pct: float | None = None
    box_fan_level: float | None = None
    speed_mode: int | None = None
    light_on: bool | None = None
    features: dict = field(default_factory=dict)
    ace_units: dict = field(default_factory=dict)
    ace_reported: bool = False       # True once the printer has answered about its ACE units at least once
    ace_updated_at: float = 0.0
    ace_error: str = ""              # the printer's answer when it could not report its ACE units
    peripherals: dict = field(default_factory=dict)
    camera_url: str = ""
    last_error: str = ""
    last_code: int | None = None
    updated_at: float = 0.0

    @property
    def busy(self):
        return self.state in ("printing", "paused", "busy")

    @property
    def can_start(self):
        return self.online and self.state in ("idle", "finished", "cancelled", "error")


def _temps(st, t):
    if not isinstance(t, dict):
        return
    for src, dst in (("curr_nozzle_temp", "nozzle_temp"), ("target_nozzle_temp", "nozzle_target"),
                     ("curr_hotbed_temp", "bed_temp"), ("target_hotbed_temp", "bed_target"),
                     ("curr_chamber_temp", "chamber_temp"), ("target_chamber_temp", "chamber_target")):
        v = _num(t.get(src))
        if v is not None:
            setattr(st, dst, v)


def _fans(st, d):
    for src, dst in (("fan_speed_pct", "fan_pct"), ("aux_fan_speed_pct", "aux_fan_pct"), ("box_fan_level", "box_fan_level")):
        v = _num(d.get(src))
        if v is not None:
            setattr(st, dst, v)
    v = _num(d.get("print_speed_mode"))
    if v is not None:
        st.speed_mode = int(v)


def _project(st, p):
    if not isinstance(p, dict):
        return
    if p.get("filename"):
        st.filename = str(p["filename"])
    raw = p.get("state")
    if isinstance(raw, str) and raw:
        _set_state(st, raw)
    pause = _num(p.get("pause"))
    if pause in (1.0, 2.0):
        st.state = "paused"
    _progress(st, p)


def _progress(st, p):
    if st.preparing:
        return  # the printer reports 0 during preparation phases; keep the last values
    v = _num(p.get("progress"))
    if v is not None:
        st.progress = max(0.0, min(100.0, v))
    for src, dst in (("curr_layer", "layer"), ("total_layers", "total_layers")):
        v = _num(p.get(src))
        if v is not None:
            setattr(st, dst, int(v))
    v = _num(p.get("remain_time"))
    if v is not None:
        st.remaining_s = int(v * 60)  # minutes on the wire (kobracontrol, anycubic_ha_local)


def _set_state(st, raw):
    st.raw_state = raw
    st.preparing = raw in PRE_PRINT
    st.phase = raw
    st.state = normalise(raw)


def apply(st: PrinterStatus, kind: str, payload: dict):
    """Update `st` with one report. kind: the report type ("info", "print", ...)."""
    if not isinstance(payload, dict):
        return st
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    st.updated_at = time.time()
    st.online = True
    if payload.get("state") == "failed" or (isinstance(payload.get("code"), int) and payload["code"] not in (0, 200)):
        st.last_error = str(payload.get("msg") or payload.get("state") or "")
        st.last_code = payload.get("code") if isinstance(payload.get("code"), int) else None
    if kind == "info":
        st.printer_name = str(data.get("printerName") or st.printer_name)
        st.model_name = str(data.get("model") or data.get("modelName") or st.model_name)
        st.firmware = str(data.get("version") or st.firmware)
        top = data.get("state")
        _temps(st, data.get("temp"))
        _fans(st, data)
        if isinstance(data.get("features"), dict):
            st.features = {k: bool(v) for k, v in data["features"].items()}
        urls = data.get("urls")
        if isinstance(urls, dict) and urls.get("rtspUrl"):
            st.camera_url = str(urls["rtspUrl"])
        project = data.get("project")
        if isinstance(project, dict) and project:
            _project(st, project)
        elif top == "free":
            if st.state in ("printing", "paused", "busy"):
                st.state = "idle"
            elif st.state == "offline":
                st.state = "idle"
            st.preparing = False
            st.raw_state = "free"
        elif top == "busy" and st.state in ("offline", "idle"):
            st.state = "busy"
    elif kind == "tempature":
        _temps(st, data)
    elif kind == "fan":
        _fans(st, data)
    elif kind == "status":
        top = payload.get("state")
        if top == "free" and st.state in ("offline", "busy"):
            st.state = "idle"
        elif top == "busy" and st.state in ("offline", "idle"):
            st.state = "busy"
    elif kind == "print":
        action = payload.get("action")
        raw = payload.get("state")
        if action not in ("getSliceParam", "update") and isinstance(raw, str) and raw \
                and raw not in ("done", "success", "failed"):
            _set_state(st, raw)
            if raw == "stoped":
                code = payload.get("code")
                st.state = "cancelled" if code in CANCEL_CODES else "error"
        if "progress" in data:
            if data.get("filename"):
                st.filename = str(data["filename"])
            _progress(st, data)
        _temps(st, data)
    elif kind == "multiColorBox":
        action = payload.get("action")
        if action == "getInfo" and payload.get("state") not in (None, "success", "done"):
            st.ace_error = str(payload.get("msg") or payload.get("code") or payload.get("state"))
            return st                                  # a failed query says nothing about the slots
        # getInfo answers with the complete set; autoUpdateInfo (pushed by the printer when a spool, colour or
        # material changes – the action Anycubic Slicer Next's mach_mqtt handles) may carry only what changed.
        if isinstance(data.get("multi_color_box"), list):
            st.ace_units = ace.merge_report(st.ace_units, data, full=(action == "getInfo"))
            st.ace_reported = True
            st.ace_error = ""
            st.ace_updated_at = time.time()
    elif kind == "light":
        lights = data.get("lights")
        obj = lights[0] if isinstance(lights, list) and lights and isinstance(lights[0], dict) else data
        if isinstance(obj, dict) and "status" in obj:
            st.light_on = bool(obj.get("status"))
    elif kind == "peripherie":
        st.peripherals = {k: bool(v) for k, v in data.items() if isinstance(v, (int, bool))}
    return st
