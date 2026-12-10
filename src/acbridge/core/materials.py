"""The user's material profiles: temperatures and limits per material, with optional overrides per printer model."""

import json
import os
import uuid
from copy import deepcopy
from dataclasses import dataclass, field, asdict

from ..paths import config_dir, resource_dir
from . import ace

FIELDS = ("nozzle_first", "nozzle_other", "bed_first", "bed_other", "chamber", "max_volumetric", "part_fan_pct")


@dataclass
class Material:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    name: str = ""
    type: str = "PLA"
    nozzle_first: int = 210
    nozzle_other: int = 210
    bed_first: int = 60
    bed_other: int = 60
    nozzle_range: list = field(default_factory=lambda: [190, 230])
    bed_range: list = field(default_factory=lambda: [40, 70])
    chamber: int = 0
    max_volumetric: float = 12.0
    part_fan_pct: int = 100
    per_printer: dict = field(default_factory=dict)   # {model_id: {field: value}}

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def to_dict(self):
        return asdict(self)

    def for_printer(self, model_id):
        """A copy with the overrides for `model_id` applied."""
        m = deepcopy(self)
        for k, v in (self.per_printer.get(str(model_id)) or {}).items():
            if k in FIELDS or k in ("nozzle_range", "bed_range"):
                setattr(m, k, v)
        m.per_printer = {}
        return m


class MaterialStore:
    def __init__(self, path=None):
        self.path = path or (config_dir() / "materials.json")
        self.items = []
        self.load()

    def defaults(self):
        try:
            d = json.loads((resource_dir() / "materials_default.json").read_text(encoding="utf-8"))
            return [Material.from_dict(p) for p in d.get("profiles", [])]
        except (OSError, ValueError):
            return []

    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [Material.from_dict(p) for p in d.get("profiles", [])]
        except (OSError, ValueError):
            self.items = self.defaults()

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"profiles": [m.to_dict() for m in self.items]}, indent=2, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, self.path)

    def reset(self):
        self.items = self.defaults()
        self.save()

    def get(self, mid):
        return next((m for m in self.items if m.id == mid), None)

    def upsert(self, m: Material):
        for i, old in enumerate(self.items):
            if old.id == m.id:
                self.items[i] = m
                break
        else:
            self.items.append(m)
        self.save()

    def remove(self, mid):
        self.items = [m for m in self.items if m.id != mid]
        self.save()

    def best_for(self, filament_type, filament_name=""):
        """The profile that fits a sliced filament: exact name, then exact type, then same family."""
        name = (filament_name or "").lower()
        for m in self.items:
            if m.name.lower() in name and len(m.name) > 3 and ace.normalize(m.type) == ace.normalize(filament_type):
                return m
        for m in self.items:
            if ace.normalize(m.name) == ace.normalize(filament_type):
                return m
        for m in self.items:
            if ace.family(m.type) == ace.family(filament_type):
                return m
        return None


def check_temperature(value, rng, kind="nozzle"):
    """'ok' | 'low' | 'high' against a [lo, hi] range (None range -> 'ok')."""
    if value is None or not rng or len(rng) != 2:
        return "ok"
    lo, hi = rng
    if lo is not None and value < lo:
        return "low"
    if hi is not None and value > hi:
        return "high"
    return "ok"
