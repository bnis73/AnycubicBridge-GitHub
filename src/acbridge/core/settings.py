"""User settings, saved printers and the last choices, as one JSON file in the user's profile.

No passwords or printer credentials are stored: the printer hands out its MQTT login on every connection (LAN
handshake), so only the address, ports and the user's own preferences are kept.
"""

import json
import os
import threading
import uuid
from copy import deepcopy
from dataclasses import dataclass, field, asdict

from ..paths import config_dir

DEFAULTS = {
    "version": 1,
    "language": "en",
    "theme": "system",           # system | dark | light
    "open_on_export": True,      # show Set & Send when OrcaSlicer exports through the hook
    "remember_last": True,
    "printers": [],
    "last": {"printer_id": "", "per_printer": {}},
    "completion": {"notify": True, "light_off": False},
    "advanced_overrides": False,  # show the experimental speed/flow overrides
    "identity_search_dirs": [],
    "orca_sync": True,           # local service OrcaSlicer fetches the ACE filaments from (core/orca_sync.py)
    "orca_preload": True,        # write ACE colours into OrcaSlicer's remembered colours while it is closed
}


@dataclass
class PrinterConfig:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = ""
    host: str = ""
    info_port: int = 18910
    mqtt_port: int = 9883
    use_tls: bool = True
    model_id: str = ""
    serial: str = ""
    simulator: bool = False
    auto_connect: bool = True
    defaults: dict = field(default_factory=dict)   # print options, speed mode, completion behaviour per printer

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def to_dict(self):
        return asdict(self)


class Settings:
    def __init__(self, path=None):
        self.path = path or (config_dir() / "settings.json")
        self._lock = threading.RLock()
        self.data = deepcopy(DEFAULTS)
        self.load()

    def load(self):
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for k, v in loaded.items():
                    self.data[k] = v
        except (OSError, ValueError):
            pass

    def save(self):
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)

    def get(self, key, default=None):
        return self.data.get(key, default if default is not None else DEFAULTS.get(key))

    def set(self, key, value, save=True):
        with self._lock:
            self.data[key] = value
            if save:
                self.save()

    # printers -----------------------------------------------------------------------------------------------
    def printers(self):
        return [PrinterConfig.from_dict(p) for p in self.data.get("printers", [])]

    def printer(self, pid):
        return next((p for p in self.printers() if p.id == pid), None)

    def upsert_printer(self, cfg: PrinterConfig):
        with self._lock:
            lst = [p for p in self.data.get("printers", []) if p.get("id") != cfg.id]
            existing = next((i for i, p in enumerate(self.data.get("printers", [])) if p.get("id") == cfg.id), None)
            if existing is None:
                lst.append(cfg.to_dict())
            else:
                lst.insert(existing, cfg.to_dict())
            self.data["printers"] = lst
            self.save()

    def remove_printer(self, pid):
        with self._lock:
            self.data["printers"] = [p for p in self.data.get("printers", []) if p.get("id") != pid]
            self.data.get("last", {}).get("per_printer", {}).pop(pid, None)
            self.save()

    def find_by_host(self, host, port=18910):
        return next((p for p in self.printers() if p.host == host and int(p.info_port) == int(port)), None)

    # last choices ------------------------------------------------------------------------------------------
    def last_for(self, pid):
        return deepcopy(self.data.get("last", {}).get("per_printer", {}).get(pid, {}))

    def remember(self, pid, choices: dict):
        if not self.get("remember_last"):
            return
        with self._lock:
            last = self.data.setdefault("last", {"printer_id": "", "per_printer": {}})
            last["printer_id"] = pid
            last.setdefault("per_printer", {})[pid] = choices
            self.save()
