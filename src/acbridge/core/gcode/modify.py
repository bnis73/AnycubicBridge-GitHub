"""Write a modified COPY of a sliced G-code file. The original is only ever opened for reading.

Rules (docs/Technical_documentation.md, "Temperature rules"):

* Layer context: everything before the second `;LAYER_CHANGE` is the first layer.
* `G9111 bedTemp=.. extruderTemp=..` (the Kobra start macro) gets the new first-layer bed temperature and the
  new first-layer nozzle temperature of the first tool.
* `M104/M109 S..` is changed only when its value is one of the two values the slicer used for that filament
  (first layer / other layers). Any other value (0 = off, purge or cool-down values inside a firmware
  sequence, a value the user typed in a custom G-code) is kept as it is. The tool is the `T` parameter, else
  the active tool.
* `M140/M190 S..` likewise with the bed's original first/other values; 0 is kept.
* `M141/M191 S..` (chamber, S1 Max) likewise with the original chamber value; 0 is kept.
* After the second `;LAYER_CHANGE` header an explicit `M104 S<other>` / `M140 S<other>` is inserted when the
  user's first and other values differ (the slicer writes nothing there when its own values were equal).
* After every `T<n>` an explicit `M104 S<value for n>` is inserted when per-filament temperatures differ, so the
  new filament prints at its own temperature (Anycubic Slicer Next itself sets M104 right after T).
* Speed (`M220`) and flow (`M221`) overrides: every existing `M220 S100` / `M221 S100` (written by Anycubic's
  tool-change code) gets the override, and an explicit command is inserted at the start of layer 1 and after
  every tool change.
* Fans: part fan `M106 S..` (no P or P0) is scaled; aux `M106 P2` and chamber `M106 P3` can be kept, set to
  a fixed value when on, or switched off. `S0` (off) is never turned on.

Every line that is not changed is written byte for byte as it was. A summary comment block is added after the
header block so the copy says what was changed.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

_S = re.compile(rb"(\bS)(-?(?:\d+\.?\d*|\.\d+))")
_T = re.compile(rb"\bT(\d+)")
_P = re.compile(rb"\bP(\d+)")
_G9111_BED = re.compile(rb"(bedTemp=)(-?\d+(?:\.\d+)?)", re.I)
_G9111_EXT = re.compile(rb"(extruderTemp=)(-?\d+(?:\.\d+)?)", re.I)
TAG = b" ; AnycubicBridge"


@dataclass
class FanOverride:
    mode: str = "asis"      # asis | off | fixed | scale
    value: int = 100        # percent (fixed: 0-100 of full speed; scale: 0-200 % of the sliced value)


@dataclass
class Modifications:
    # temperatures: None = keep as sliced
    nozzle_first: dict = field(default_factory=dict)   # {tool: celsius}
    nozzle_other: dict = field(default_factory=dict)
    bed_first: int | None = None
    bed_other: int | None = None
    chamber: int | None = None
    speed_pct: int = 100
    flow_pct: int = 100
    part_fan: FanOverride = field(default_factory=FanOverride)
    aux_fan: FanOverride = field(default_factory=FanOverride)
    chamber_fan: FanOverride = field(default_factory=FanOverride)
    add_paint_info: bool = True

    def is_empty(self):
        return not (self.nozzle_first or self.nozzle_other or self.bed_first is not None or self.bed_other is not None
                    or self.chamber is not None or self.speed_pct != 100 or self.flow_pct != 100
                    or self.part_fan.mode != "asis" or self.aux_fan.mode != "asis" or self.chamber_fan.mode != "asis")


@dataclass
class Result:
    path: Path
    changed_lines: int = 0
    inserted_lines: int = 0
    md5: str = ""
    size: int = 0
    summary: list = field(default_factory=list)


def _fmt(v):
    v = float(v)
    return (b"%d" % int(round(v))) if abs(v - round(v)) < 1e-6 else (b"%.1f" % v)


def _sub_s(line, new):
    code, sep, comment = line.partition(b";")
    code = _S.sub(lambda m: m.group(1) + _fmt(new), code, count=1)
    return code + sep + comment


def _s_value(line):
    m = _S.search(line.split(b";", 1)[0])
    return float(m.group(2)) if m else None


def _eol(raw):
    return b"\r\n" if raw.endswith(b"\r\n") else b"\n"


def _fan_value(original, ov: FanOverride):
    if ov.mode == "asis":
        return original
    if original <= 0:
        return original                      # never switch a fan on that the slicer had off
    if ov.mode == "off":
        return 0
    if ov.mode == "fixed":
        return max(1, min(255, round(255 * max(0, min(100, ov.value)) / 100)))
    if ov.mode == "scale":
        return max(1, min(255, round(original * max(0, min(200, ov.value)) / 100)))
    return original


def paint_info(info):
    out = []
    for f in info.filaments:
        if f.used:
            out.append({"material_type": f.type or "PLA", "paint_color": f.rgb, "paint_index": f.index})
    return json.dumps(out, separators=(",", ":"))


def write_copy(info, mods: Modifications, dest, original_temps=None) -> Result:
    """Write `info.path` with `mods` applied to `dest` (never the same file). original_temps: optional
    {"nozzle_first": {t: v}, "nozzle_other": {t: v}, "bed": (first, other), "chamber": v}; read from `info`
    when not given."""
    src = Path(info.path)
    dest = Path(dest)
    if dest.resolve() == src.resolve():
        raise ValueError("refusing to overwrite the original G-code")
    o_nf = {f.index: f.nozzle_first for f in info.filaments if f.nozzle_first is not None}
    o_no = {f.index: f.nozzle_other for f in info.filaments if f.nozzle_other is not None}
    from .metadata import original_bed
    o_bed = original_bed(info)
    o_ch = {f.chamber for f in info.filaments if f.used and f.chamber}
    if original_temps:
        o_nf.update(original_temps.get("nozzle_first", {}))
        o_no.update(original_temps.get("nozzle_other", {}))
        o_bed = original_temps.get("bed", o_bed)
        if original_temps.get("chamber"):
            o_ch = {original_temps["chamber"]}
    used = [f.index for f in info.used_filaments]
    # Files without any T command (one filament) print with the only used filament from the first line.
    start_tool = info.initial_tool if info.initial_tool is not None else (used[0] if used else 0)
    if "extruderTemp" in info.start_macro:
        o_nf.setdefault(start_tool, int(info.start_macro["extruderTemp"]))

    def eff(tool, layer):
        """The nozzle temperature `tool` prints at on this layer after the user's changes."""
        if layer <= 1:
            return mods.nozzle_first.get(tool, o_nf.get(tool))
        return mods.nozzle_other.get(tool, o_no.get(tool))

    def eff_bed(layer):
        if layer <= 1:
            return mods.bed_first if mods.bed_first is not None else o_bed[0]
        return mods.bed_other if mods.bed_other is not None else o_bed[1]

    def orig_nozzle_values(tool):
        vals = {o_nf.get(tool), o_no.get(tool)}
        vals.discard(None)
        return vals

    per_tool_differs = len({eff(t, 2) for t in used}) > 1 or len({eff(t, 1) for t in used}) > 1
    nozzle_changed = bool(mods.nozzle_first or mods.nozzle_other)
    res = Result(path=dest)
    md5 = hashlib.md5()
    layer = 0
    tool = start_tool
    after_header = False
    pending_layer2 = False
    chamber_inserted = False
    tmp = dest.with_suffix(dest.suffix + ".part")

    def emit(out, data):
        out.write(data)
        md5.update(data)
        res.size += len(data)

    with src.open("rb") as fin, tmp.open("wb") as out:
        for raw in fin:
            eol = _eol(raw)
            line = raw.rstrip(b"\r\n")
            stripped = line.lstrip()
            new = line
            inserts_after = []

            if stripped.startswith(b"; HEADER_BLOCK_END") and not after_header:
                after_header = True
                if mods.add_paint_info and not info.has_paint_info and info.used_filaments:
                    emit(out, b"; paint_info = " + paint_info(info).encode() + eol)
                    res.inserted_lines += 1
                emit(out, line + eol)
                block = [b"; AnycubicBridge: modified copy of " + src.name.encode("utf-8", "replace")]
                for s in _summary(mods):
                    block.append(b"; AnycubicBridge: " + s.encode("utf-8", "replace"))
                for b_ in block:
                    emit(out, b_ + eol)
                    res.inserted_lines += 1
                res.summary = _summary(mods)
                continue
            if stripped.startswith(b";LAYER_CHANGE"):
                layer += 1
                if layer == 1 and (mods.speed_pct != 100 or mods.flow_pct != 100):
                    inserts_after += _speed_flow(mods)
                if layer == 2:
                    pending_layer2 = True
            elif pending_layer2 and stripped.startswith(b";Z:"):
                pending_layer2 = False
                if nozzle_changed and eff(tool, 2) is not None and eff(tool, 2) != eff(tool, 1):
                    inserts_after.append(b"M104 S" + _fmt(eff(tool, 2)) + TAG)
                bed_changed = mods.bed_first is not None or mods.bed_other is not None
                if bed_changed and eff_bed(2) is not None and eff_bed(2) != eff_bed(1) and eff_bed(2) > 0:
                    inserts_after.append(b"M140 S" + _fmt(eff_bed(2)) + TAG)
            elif stripped[:1] == b"T" and stripped[1:2].isdigit():
                m = re.match(rb"T(\d+)", stripped)
                t = int(m.group(1))
                if t < 64:
                    tool = t
                    if nozzle_changed and per_tool_differs:
                        v = eff(t, layer)
                        if v is not None and v > 0:
                            inserts_after.append(b"M104 S" + _fmt(v) + TAG)
                    if layer >= 1 and (mods.speed_pct != 100 or mods.flow_pct != 100):
                        inserts_after += _speed_flow(mods)
            elif stripped[:1] in (b"M", b"G"):
                word = stripped.split(b";", 1)[0].split(None, 1)
                word = word[0] if word else b""
                if word == b"G9111":
                    if mods.bed_first is not None:
                        new = _G9111_BED.sub(lambda m: m.group(1) + _fmt(mods.bed_first), new)
                    t0 = start_tool
                    if t0 in mods.nozzle_first:
                        new = _G9111_EXT.sub(lambda m: m.group(1) + _fmt(mods.nozzle_first[t0]), new)
                    if mods.chamber and not chamber_inserted and not any(c.code in ("M141", "M191") and c.value > 0
                                                                       for c in info.temp_commands):
                        inserts_after.append(b"M141 S" + _fmt(mods.chamber) + TAG)
                        chamber_inserted = True
                elif word in (b"M104", b"M109") and nozzle_changed:
                    v = _s_value(new)
                    tm = _T.search(new.split(b";", 1)[0])
                    t = int(tm.group(1)) if tm else tool
                    if v is not None and v > 0 and v in orig_nozzle_values(t):
                        target = eff(t, layer)
                        if target is not None and target > 0 and target != v:
                            new = _sub_s(new, target)
                elif word in (b"M140", b"M190") and (mods.bed_first is not None or mods.bed_other is not None):
                    v = _s_value(new)
                    if v is not None and v > 0 and v in {o_bed[0], o_bed[1]}:
                        target = eff_bed(layer)
                        if target is not None and target > 0 and target != v:
                            new = _sub_s(new, target)
                elif word in (b"M141", b"M191") and mods.chamber is not None:
                    v = _s_value(new)
                    if v is not None and v > 0 and (not o_ch or v in o_ch) and v != mods.chamber:
                        new = _sub_s(new, mods.chamber)
                elif word == b"M220" and mods.speed_pct != 100:
                    if _s_value(new) == 100:
                        new = _sub_s(new, mods.speed_pct)
                elif word == b"M221" and mods.flow_pct != 100:
                    if _s_value(new) == 100:
                        new = _sub_s(new, mods.flow_pct)
                elif word == b"M106":
                    code = new.split(b";", 1)[0]
                    pm = _P.search(code)
                    p = int(pm.group(1)) if pm else 0
                    ov = {0: mods.part_fan, 1: mods.part_fan, 2: mods.aux_fan, 3: mods.chamber_fan}.get(p)
                    v = _s_value(new)
                    if ov and v is not None and ov.mode != "asis":
                        nv = _fan_value(v, ov)
                        if nv != v:
                            new = _sub_s(new, nv)
            if new != line:
                res.changed_lines += 1
                if not new.endswith(TAG) and b";" not in new:
                    new += TAG
            emit(out, new + eol)
            for ins in inserts_after:
                emit(out, ins + eol)
                res.inserted_lines += 1
    res.md5 = md5.hexdigest()
    tmp.replace(dest)
    return res


def _speed_flow(mods):
    out = []
    if mods.speed_pct != 100:
        out.append(b"M220 S%d" % mods.speed_pct + TAG)
    if mods.flow_pct != 100:
        out.append(b"M221 S%d" % mods.flow_pct + TAG)
    return out


def _summary(mods):
    s = []
    if mods.nozzle_first:
        s.append("nozzle first layer " + ", ".join("T%d=%d" % kv for kv in sorted(mods.nozzle_first.items())))
    if mods.nozzle_other:
        s.append("nozzle other layers " + ", ".join("T%d=%d" % kv for kv in sorted(mods.nozzle_other.items())))
    if mods.bed_first is not None:
        s.append("bed first layer %d" % mods.bed_first)
    if mods.bed_other is not None:
        s.append("bed other layers %d" % mods.bed_other)
    if mods.chamber is not None:
        s.append("chamber %d" % mods.chamber)
    if mods.speed_pct != 100:
        s.append("speed %d%%" % mods.speed_pct)
    if mods.flow_pct != 100:
        s.append("flow %d%%" % mods.flow_pct)
    for name, ov in (("part fan", mods.part_fan), ("aux fan", mods.aux_fan), ("chamber fan", mods.chamber_fan)):
        if ov.mode != "asis":
            s.append("%s %s %s" % (name, ov.mode, ov.value if ov.mode in ("fixed", "scale") else ""))
    if not s:
        s.append("no changes")
    return s


def verify_copy(path, limits, min_extrude=170):
    """Scan a written copy: every temperature command must be inside the printer's limits. Returns a list of
    problems (empty = fine). This is the last safety net before upload."""
    problems = []
    with Path(path).open("rb") as f:
        for n, raw in enumerate(f, 1):
            line = raw.strip()
            if line[:1] not in (b"M", b"G"):
                continue
            code = line.split(b";", 1)[0]
            word = code.split(None, 1)[0] if code.strip() else b""
            if word in (b"M104", b"M109"):
                v = _s_value(code)
                if v is not None and v > limits.get("nozzle_max", 300):
                    problems.append(("nozzle_over", n, v))
            elif word in (b"M140", b"M190"):
                v = _s_value(code)
                if v is not None and v > limits.get("bed_max", 110):
                    problems.append(("bed_over", n, v))
            elif word in (b"M141", b"M191"):
                v = _s_value(code)
                if v is not None and v > max(0, limits.get("chamber_max", 0)) and v > 0:
                    problems.append(("chamber_over", n, v))
            elif word == b"G9111":
                for rx, key in ((_G9111_BED, "bed_max"), (_G9111_EXT, "nozzle_max")):
                    m = rx.search(code)
                    if m and float(m.group(2)) > limits.get(key, 300):
                        problems.append((key + "_macro", n, float(m.group(2))))
                m = _G9111_EXT.search(code)
                if m and 0 < float(m.group(2)) < min_extrude:
                    problems.append(("nozzle_cold_macro", n, float(m.group(2))))
    return problems
