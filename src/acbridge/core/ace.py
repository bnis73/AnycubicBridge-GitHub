"""ACE filament slots, mapping between sliced filaments and physical slots, validation, and the
`ams_settings` block of print/start.

Protocol facts (sources in docs/Verified_features.md):
* `multiColorBox/report` -> data.multi_color_box: list of boxes {id, model_id, loaded_slot, auto_feed, temp,
  humidity, drying_status, feed_status, slots: [{index, type, color [r,g,b], color_group [[r,g,b,a],..], status,
  sku, edit_status, icon_type, consumables_percent}]}. Checked against the owner's Kobra S1 Max (ACE 2 Pro, 40002)
  and two Kobra S1 (ACE Pro, 40001) on 2026-12-10, see tests/fixtures/ace_real_captures.json:
  - consumables_percent is 0 for every hand-set roll (and for some RFID rolls) = unknown, not empty;
  - the ACE Pro reports humidity 0 = no reading;
  - getInfo answers with the complete set; the printer pushes action autoUpdateInfo on changes (the action
    Anycubic Slicer Next's mach_mqtt.dll handles), which may be partial.
  Box id 0..3 = ACE units. Box id -1 = the toolhead's own feeder (Kobra X family), not reported by Kobra S1/S1 Max.
* Slot status 5 = filament loaded and usable (kobracontrol READY_STATUS, verified on a real printer).
* print/start ams_index for ACE-only printers = box_id * 4 + slot index; with a head feeder (box -1) present
  the ACE slots are 4 + box_id * 4 + index and the head slots 0..2.
* Mapping entry: {paint_index, ams_index, paint_color [r,g,b,a], ams_color [r,g,b,a], material_type}.
* External spool (no ACE in use): use_ams false and no mapping entries (a mapping without a hub is refused
  with code 11503 on an S1 Max without ACE, kobracontrol issue #89).
"""

import math
from dataclasses import dataclass, field

READY = 5
EXTERNAL = "external"

ACE_MODELS = {  # model_id -> display name; other ids show the raw id
    "40001": "ACE Pro",       # kobracontrol cloud.py; reported by the owner's two Kobra S1 with ACE Pro (2026-12-10)
    "40002": "ACE 2 Pro",     # kobracontrol cloud.py, anycubic_ha_local fixture; the owner's S1 Max with ACE 2 Pro
}

# Material families: a filament may only be printed from a slot of the same family.
_FAMILIES = [
    ("TPU", ("TPU", "TPE", "FLEX")),
    ("PETG", ("PETG", "PET-G", "PCTG", "PET")),
    ("ABS", ("ABS",)),
    ("ASA", ("ASA",)),
    ("PLA", ("PLA",)),
    ("PA", ("PA", "NYLON", "PAHT", "PA6", "PA12")),
    ("PC", ("PC",)),
    ("PVA", ("PVA", "BVOH")),
    ("HIPS", ("HIPS",)),
]


def normalize(material):
    return " ".join(str(material or "").upper().replace("_", " ").replace("-", " ").split())


def family(material):
    m = normalize(material).replace(" ", "")
    if not m:
        return ""
    for fam, keys in _FAMILIES:
        for k in keys:
            if m.startswith(k.replace("-", "")):
                return fam
    return m


# Slot status (multiColorBox slot `status`): 5 loaded and usable (kobracontrol, verified on the owner's printers
# 2026-12-10); 8 reading the RFID tag (Kobralink). Every other value is shown as "not ready" with its number.
READING_RFID = 8
# edit_status: 0 recognised by RFID, 1 set by hand on the printer, 2 unknown (Kobralink; Anycubic Slicer Next's
# device page uses the same three values). Missing = unknown.
EDIT_SOURCES = {0: "rfid", 1: "manual", 2: "unknown"}
SLOTS_PER_UNIT = 4      # ACE Pro and ACE 2 Pro both have 4 slots; a report may list more and is then trusted


@dataclass
class Slot:
    """One ACE slot exactly as the printer reported it. Nothing is filled in: a value the printer did not send
    stays None ("unknown") – never a default colour or percentage."""
    box_id: int
    index: int
    type: str = ""                  # material as the printer names it, e.g. "PLA", "PLA Matte", "PETG"
    color: list | None = None       # [r, g, b] or None when not reported
    colors: list = field(default_factory=list)   # color_group: every colour of a multi-colour filament, [[r,g,b],..]
    status: int | None = None
    sku: str = ""
    edit_status: int | None = None
    percent: int | None = None      # spool remaining; only when the printer knows it (> 0)
    brand: str = ""
    reported: bool = True           # False: the slot was missing from a complete report (empty/no data)

    @property
    def key(self):
        return "%d:%d" % (self.box_id, self.index)

    @property
    def ready(self):
        return self.reported and self.status == READY and bool(self.type)

    @property
    def empty(self):
        return not self.reported or (not self.type and self.status != READING_RFID)

    @property
    def reading(self):
        return self.status == READING_RFID

    @property
    def source(self):
        """"rfid", "manual" or "unknown"."""
        if self.edit_status in EDIT_SOURCES:
            return EDIT_SOURCES[self.edit_status]
        return "unknown"

    @property
    def rfid(self):
        return self.source == "rfid"

    @property
    def hex(self):
        return rgb_hex(self.color)

    @property
    def multicolour(self):
        return len(self.colors) > 1

    @property
    def label(self):
        if self.box_id < 0:
            return "Hoved %d" % (self.index + 1)
        return "ACE %d · %d" % (self.box_id + 1, self.index + 1)


@dataclass
class AceUnit:
    box_id: int
    model_id: str = ""
    loaded_slot: int = -1
    temp: float | None = None
    humidity: float | None = None
    drying: dict = field(default_factory=dict)
    auto_feed: bool = False
    slots: list = field(default_factory=list)

    @property
    def name(self):
        if self.box_id < 0:
            return "Printhoved"
        base = ACE_MODELS.get(str(self.model_id), "ACE" + (" (model %s)" % self.model_id if self.model_id else ""))
        return "%s #%d" % (base, self.box_id + 1)


def rgb_hex(rgb):
    if not rgb or len(rgb) < 3:
        return ""
    return "#%02X%02X%02X" % tuple(int(v) for v in rgb[:3])


def _int(v, default=0):
    if isinstance(v, bool):
        return default
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _rgb(c):
    if isinstance(c, (list, tuple)) and len(c) >= 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                          for v in c[:3]):
        return [max(0, min(255, int(v))) for v in c[:3]]
    return None


def merge_report(units: dict, report_data, full=False) -> dict:
    """Fold a multiColorBox report into {box_id: AceUnit}.

    full=True (the answer to getInfo): the report is the complete truth – units it does not list are gone, and
    slot positions it does not list are shown as empty with no data. full=False (autoUpdateInfo and other pushes):
    only what is in the report changes; a known value is never replaced by a missing one."""
    boxes = report_data.get("multi_color_box") if isinstance(report_data, dict) else None
    if not isinstance(boxes, list):
        return units
    out = {} if full else dict(units)
    for b in boxes:
        if not isinstance(b, dict) or "id" not in b:
            continue
        bid = _int(b.get("id"), -99)
        if bid < -1 or bid > 15:
            continue
        old = units.get(bid) or AceUnit(box_id=bid)
        hum = _humidity(b, old.humidity if not full else None)
        unit = AceUnit(box_id=bid, model_id=str(b.get("model_id", old.model_id) or old.model_id),
                       loaded_slot=_int(b.get("loaded_slot"), old.loaded_slot),
                       temp=b.get("temp") if b.get("temp") is not None else old.temp,
                       humidity=hum, drying=b.get("drying_status") or old.drying,
                       auto_feed=bool(b.get("auto_feed", old.auto_feed)), slots=[] if full else list(old.slots))
        by_index = {s.index: s for s in unit.slots}
        for raw in b.get("slots") or []:
            if not isinstance(raw, dict):
                continue
            idx = _int(raw.get("index"), -1)
            if not 0 <= idx < 8:
                continue
            prev = by_index.get(idx) if not full else None
            by_index[idx] = _slot(bid, idx, raw, prev)
        if full:
            n = max([SLOTS_PER_UNIT] + [i + 1 for i in by_index]) if bid >= 0 else max([0] + [i + 1 for i in by_index])
            for i in range(n):
                by_index.setdefault(i, Slot(box_id=bid, index=i, reported=False))
        unit.slots = [by_index[i] for i in sorted(by_index)]
        out[bid] = unit
    return out


def _slot(bid, idx, raw, prev):
    """A slot from its report; with prev (a partial push) the fields the push leaves out keep their last value."""
    def pick(key, conv, default):
        if key in raw:
            return conv(raw[key])
        return getattr(prev, default[0]) if prev is not None else default[1]
    colour = _rgb(raw["color"]) if "color" in raw else (prev.color if prev else None)
    if "color_group" in raw:
        group = [c for c in (_rgb(x) for x in (raw.get("color_group") or [])) if c]
    else:
        group = list(prev.colors) if prev else []
    if colour is None and group:
        colour = group[0]
    if not group and colour:
        group = [colour]
    pct = raw.get("consumables_percent") if "consumables_percent" in raw else (prev.percent if prev else None)
    pct = _int(pct, 0) if pct is not None else None
    edit = raw.get("edit_status") if "edit_status" in raw else (prev.edit_status if prev else None)
    return Slot(box_id=bid, index=idx,
                type=pick("type", lambda v: str(v or "").strip(), ("type", "")),
                color=colour, colors=group,
                status=pick("status", lambda v: _int(v, -1), ("status", None)),
                sku=pick("sku", lambda v: str(v or "").strip(), ("sku", "")),
                edit_status=None if edit is None or isinstance(edit, bool) else _int(edit, 2),
                # 0 is what the printer sends for every hand-set roll (and some RFID rolls): unknown, not empty
                percent=pct if pct and 0 < pct <= 100 else None,
                brand=pick("brand_name", lambda v: str(v or "").strip(), ("brand", "")),
                reported=True)


def _humidity(box, old):
    h = box.get("humidity")
    if h is None and isinstance(box.get("drying_status"), dict):
        h = box["drying_status"].get("humidity")
    if h is None:
        return old
    h = _int(h, 0)
    # The ACE Pro (40001) reports humidity 0 on the owner's printers; 0 % relative humidity is not physical, so it
    # means "no reading", not dry air.
    return h if h > 0 else None


def all_slots(units: dict):
    return [s for bid in sorted(units) for s in units[bid].slots]


def has_head_feeder(units):
    return -1 in units


def ams_index(slot: Slot, units: dict) -> int:
    if has_head_feeder(units):
        return slot.index if slot.box_id < 0 else 4 + slot.box_id * 4 + slot.index
    return slot.box_id * 4 + slot.index


# --- colour distance (CIE76 in Lab) -------------------------------------------------------------------------

def _lab(rgb):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb[:3])
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def slot_distance(rgb, slot):
    """Distance from a sliced colour to the slot's nearest colour (all colours of a multi-colour filament count);
    None when the slot's colour is unknown."""
    cands = [c for c in (slot.colors or ([slot.color] if slot.color else [])) if c]
    ds = [colour_distance(rgb, c) for c in cands]
    ds = [d for d in ds if d is not None]
    return min(ds) if ds else None


def colour_distance(a, b):
    """CIE76 distance, or None when either colour is unknown."""
    if not a or not b:
        return None
    la, lb = _lab(a), _lab(b)
    return math.dist(la, lb)


# --- mapping ---------------------------------------------------------------------------------------------------

@dataclass
class Issue:
    level: str      # "error" blocks the print, "warning" needs no action, "info"
    code: str
    filament: int | None = None
    slot: str | None = None
    detail: str = ""


def suggest(filaments, units: dict) -> dict:
    """{filament index: slot key} for every used filament: same material first, then the nearest colour, each slot
    used once while there are enough slots. Filaments without a usable slot are left out."""
    ready = [s for s in all_slots(units) if s.ready]
    taken = set()
    result = {}
    pairs = []
    for f in filaments:
        for s in ready:
            same_type = normalize(f.type) == normalize(s.type)
            same_fam = family(f.type) == family(s.type)
            if not same_fam and f.type and s.type:
                continue
            d = slot_distance(f.rgb, s)
            # unknown slot colour: still a candidate by material, but after every slot whose colour is known
            score = (100.0 if d is None else d) - (30 if same_type else 0)
            pairs.append((score, f.index, s.key))
    for score, fi, key in sorted(pairs):
        if fi in result or key in taken:
            continue
        result[fi] = key
        taken.add(key)
    for f in filaments:  # more filaments than slots: share the nearest slot of the same family
        if f.index in result:
            continue
        cands = [p for p in sorted(pairs) if p[1] == f.index]
        if cands:
            result[f.index] = cands[0][2]
    return result


def validate(filaments, mapping: dict, units: dict, external_ok=True):
    """Issues for a mapping {filament index: slot key | "external"}. Any "error" means the print must not start."""
    issues = []
    slots = {s.key: s for s in all_slots(units)}
    used = list(filaments)
    if not used:
        issues.append(Issue("error", "no_filament"))
        return issues
    ext = [f for f in used if mapping.get(f.index) == EXTERNAL]
    if ext and len(used) > 1:
        issues.append(Issue("error", "external_multicolour"))
    if ext and not external_ok:
        issues.append(Issue("error", "external_not_available"))
    if ext and len(used) == 1:
        issues.append(Issue("info", "external_spool", used[0].index))
    seen = {}
    for f in used:
        key = mapping.get(f.index)
        if key == EXTERNAL:
            continue
        if not key:
            issues.append(Issue("error", "unmapped", f.index))
            continue
        s = slots.get(key)
        if s is None:
            issues.append(Issue("error", "slot_missing", f.index, key))
            continue
        if s.empty:
            issues.append(Issue("error", "slot_empty", f.index, key))
            continue
        if s.status != READY:
            issues.append(Issue("error", "slot_not_ready", f.index, key, str(s.status)))
        if f.type and s.type:
            if family(f.type) != family(s.type):
                issues.append(Issue("error", "material_mismatch", f.index, key, "%s / %s" % (f.type, s.type)))
            elif normalize(f.type) != normalize(s.type):
                issues.append(Issue("warning", "material_variant", f.index, key, "%s / %s" % (f.type, s.type)))
        elif not s.type:
            issues.append(Issue("warning", "material_unknown", f.index, key))
        d = slot_distance(f.rgb, s)
        if d is None:
            issues.append(Issue("info", "colour_unknown", f.index, key))
        elif d > 35:
            issues.append(Issue("info", "colour_differs", f.index, key))
        if s.percent is not None and _int(s.percent, 100) <= 5:
            issues.append(Issue("warning", "spool_low", f.index, key, str(s.percent)))
        if key in seen:
            issues.append(Issue("warning", "slot_shared", f.index, key, str(seen[key])))
        seen.setdefault(key, f.index)
    return issues


def has_errors(issues):
    return any(i.level == "error" for i in issues)


def ams_settings(filaments, mapping: dict, units: dict):
    """The print/start `ams_settings` block. External spool -> use_ams False, no entries. Otherwise one entry per
    paint index 0..highest used; an unused index points at the first used filament's slot (never an empty slot:
    the printer refuses those, KX-Bridge test_auto_ams_box_mapping_empty_slot)."""
    used = list(filaments)
    if not used or any(mapping.get(f.index) == EXTERNAL for f in used):
        return {"use_ams": False, "ams_box_mapping": []}
    slots = {s.key: s for s in all_slots(units)}
    by_index = {f.index: f for f in used}
    first = slots[mapping[used[0].index]]
    entries = []
    for i in range(max(by_index) + 1):
        f = by_index.get(i)
        s = slots[mapping[i]] if f is not None else first
        paint = list((f.rgb if f is not None else (s.color or used[0].rgb))[:3]) + [255]
        entries.append({
            "paint_index": i,
            "ams_index": ams_index(s, units),
            "paint_color": paint[:4],
            "ams_color": list((s.color or paint)[:3]) + [255],   # unknown slot colour: the sliced colour
            "material_type": (s.type or (f.type if f is not None else "") or "PLA"),
        })
    return {"use_ams": True, "ams_box_mapping": entries}
