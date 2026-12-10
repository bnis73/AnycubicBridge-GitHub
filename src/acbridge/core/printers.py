"""Printer model registry. One JSON file per model in data/printers; adding a new Anycubic printer is adding a
file there (see docs/Teknisk_dokumentation.md, "Ny printermodel")."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..paths import resource_dir, config_dir

# Print options the bridge knows how to send in print/start task_settings, with the printer feature flag
# (info/report data.features) that must be true before the option is offered, and the verification state.
# Field names verified in Anycubic Slicer Next 2.0.0.7 (mach_mqtt.dll strings on this machine, 2026-12-09).
PRINT_OPTIONS = {
    "auto_leveling": {"feature": "auto_leveling_support", "default": True, "status": "protocol"},
    "flow_calibration": {"feature": "flow_calibration_support", "default": False, "status": "field"},
    "vibration_compensation": {"feature": "vibration_compensation_support", "default": False, "status": "field"},
    "timelapse": {"feature": "camera_timelapse_support", "default": False, "status": "field"},
}

# Options people ask for that are NOT offered, with the technical reason (shown in the UI and docs).
UNSUPPORTED_OPTIONS = {
    "whole_bed_mesh": "unsupported_whole_bed_mesh",
    "standby_temp": "unsupported_standby",
    "auto_power_off": "unsupported_power_off",
}


@dataclass
class PrinterModel:
    model_id: str
    name: str
    match_names: list
    bed_mm: list
    limits: dict
    chamber_heater: bool
    fans: dict
    ace: dict
    print_options: list
    speed_modes: list = field(default_factory=lambda: [1, 2, 3])
    light_type: int = 2
    notes: str = ""

    @property
    def nozzle_max(self):
        return int(self.limits.get("nozzle_max", 260))

    @property
    def bed_max(self):
        return int(self.limits.get("bed_max", 100))

    @property
    def chamber_max(self):
        return int(self.limits.get("chamber_max", 0)) if self.chamber_heater else 0

    @property
    def nozzle_min_extrude(self):
        return int(self.limits.get("nozzle_min_extrude", 170))


UNKNOWN = PrinterModel("", "Ukendt Anycubic-printer", [], [0, 0, 0],
                       {"nozzle_max": 0, "bed_max": 0, "chamber_max": 0}, False,
                       {"part": False, "aux": False, "chamber": False}, {"max_units": 0, "slots_per_unit": 4},
                       [], [], 2, "Unknown model: read-only, nothing is heated or printed.")

_cache = None


def _load_dir(folder: Path, out: dict):
    if not folder.is_dir():
        return
    for f in sorted(folder.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out[str(d["model_id"])] = PrinterModel(**{k: d[k] for k in PrinterModel.__dataclass_fields__ if k in d})
        except (OSError, ValueError, KeyError, TypeError):
            continue


def models():
    """{model_id: PrinterModel}: the bundled definitions, then the user's own in <config>/printer_models."""
    global _cache
    if _cache is None:
        out = {}
        _load_dir(resource_dir() / "printers", out)
        _load_dir(config_dir() / "printer_models", out)
        _cache = out
    return _cache


def reload():
    global _cache
    _cache = None
    return models()


def get(model_id) -> PrinterModel:
    return models().get(str(model_id or ""), UNKNOWN)


def is_known(model_id) -> bool:
    return str(model_id or "") in models()


def _key(name):
    t = " ".join(str(name or "").replace("_", " ").replace("-", " ").split()).lower()
    t = re.sub(r"^anycubic\s*", "", t)
    t = re.sub(r"\s*(\(.*\)|\d+(\.\d+)?\s*nozzle|combo)\s*$", "", t)
    return t


def by_name(name):
    """The model whose name matches a slicer printer_model / preset name ('Anycubic Kobra S1 0.4 nozzle')."""
    k = _key(name)
    best = None
    for m in models().values():
        for n in m.match_names + [m.name]:
            if k == _key(n):
                return m
            if k.startswith(_key(n)) and (best is None or len(_key(n)) > len(_key(best[1]))):
                best = (m, n)
    return best[0] if best else None
