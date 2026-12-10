"""Read a sliced G-code file (OrcaSlicer, Anycubic Slicer Next, Bambu-family) without changing it.

The file is opened read-only. One streaming pass reads the header, the thumbnail blocks, every tool change,
temperature command and layer change, the peak volumetric flow, and the slicer's config block at the end.
Values are taken from the file itself; nothing is guessed when a field is missing (it stays None/empty).
"""

import base64
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

BED_KEYS = {  # OrcaSlicer curr_bed_type -> filament config keys (first layer, other layers)
    "cool plate": ("cool_plate_temp_initial_layer", "cool_plate_temp"),
    "engineering plate": ("eng_plate_temp_initial_layer", "eng_plate_temp"),
    "high temp plate": ("hot_plate_temp_initial_layer", "hot_plate_temp"),
    "textured pei plate": ("textured_plate_temp_initial_layer", "textured_plate_temp"),
    "textured cool plate": ("textured_cool_plate_temp_initial_layer", "textured_cool_plate_temp"),
    "supertack plate": ("supertack_plate_temp_initial_layer", "supertack_plate_temp"),
}

_PARAM = re.compile(rb"([A-Za-z])(-?(?:\d+\.?\d*|\.\d+))")
_G9111 = re.compile(rb"(bedTemp|extruderTemp)=(-?\d+(?:\.\d+)?)", re.I)
_CFG = re.compile(r"^;\s*([A-Za-z0-9_\[\] ()]+?)\s*[=:]\s*(.*)$")
_TIME = re.compile(r"(?:(\d+)d\s*)?(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?")


@dataclass
class Filament:
    index: int                     # 0-based, the T number in the G-code (OrcaSlicer: filament N = T(N-1))
    type: str = ""
    colour: str = "#FFFFFF"
    name: str = ""
    used_mm: float = 0.0
    used_g: float = 0.0
    nozzle_first: int | None = None
    nozzle_other: int | None = None
    bed_first: int | None = None
    bed_other: int | None = None
    range_low: int | None = None
    range_high: int | None = None
    max_volumetric: float | None = None
    chamber: int | None = None
    used: bool = False

    @property
    def rgb(self):
        return hex_to_rgb(self.colour)


@dataclass
class Thumbnail:
    width: int
    height: int
    png: bytes


@dataclass
class TempCommand:
    line: int
    code: str          # M104, M109, M140, M190, M141, M191, G9111
    value: float
    tool: int | None   # explicit T param, else the active tool
    layer: int


@dataclass
class GcodeInfo:
    path: Path
    size: int = 0
    generator: str = ""
    printer_model: str = ""
    printer_preset: str = ""
    print_preset: str = ""
    nozzle_diameter: float | None = None
    layer_height: float | None = None
    first_layer_height: float | None = None
    bed_type: str = ""
    total_layers: int = 0
    estimated_time_s: int | None = None
    filament_changes: int = 0
    tool_sequence: list = field(default_factory=list)   # T numbers in print order (consecutive repeats removed)
    initial_tool: int | None = None
    filaments: list = field(default_factory=list)       # [Filament]
    thumbnails: list = field(default_factory=list)      # [Thumbnail]
    objects: list = field(default_factory=list)         # EXCLUDE_OBJECT_DEFINE names
    temp_commands: list = field(default_factory=list)   # [TempCommand]
    start_macro: dict = field(default_factory=dict)     # {"bedTemp": 55, "extruderTemp": 220} from G9111
    m220_count: int = 0
    m221_count: int = 0
    fan_commands: int = 0
    peak_volumetric: float = 0.0                       # mm3/s over moves >= 1 mm, from the G-code itself
    has_paint_info: bool = False
    has_config_block: bool = False
    relative_e: bool = True
    config: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    @property
    def used_filaments(self):
        return [f for f in self.filaments if f.used]

    @property
    def best_thumbnail(self):
        return max(self.thumbnails, key=lambda t: t.width * t.height, default=None)

    @property
    def model_name(self):
        stem = self.path.name
        for suffix in (".gcode.3mf", ".gcode", ".gco", ".g"):
            if stem.lower().endswith(suffix):
                return stem[: -len(suffix)]
        return self.path.stem

    @property
    def total_used_g(self):
        return round(sum(f.used_g for f in self.filaments), 2)

    @property
    def is_multicolour(self):
        return len(self.used_filaments) > 1


def hex_to_rgb(text):
    h = str(text or "").strip().lstrip("#")
    if len(h) >= 6:
        try:
            return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
        except ValueError:
            pass
    return [255, 255, 255]


def parse_duration(text):
    """'1h 10m 45s' / '2d 3h' -> seconds, None when unreadable."""
    text = (text or "").strip()
    m = _TIME.fullmatch(text)
    if not text or not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def _split_list(value):
    value = value.strip()
    if ";" in value:
        parts = value.split(";")
    else:
        parts = value.split(",")
    return [p.strip().strip('"') for p in parts]


def _num(text, kind=float):
    try:
        v = float(str(text).strip().rstrip("%"))
        return int(round(v)) if kind is int else v
    except (TypeError, ValueError):
        return None


def _list_num(cfg, key, kind=float):
    if key not in cfg:
        return []
    return [_num(x, kind) for x in _split_list(cfg[key])]


def _params(line):
    """{letter: float} from a G-code line (comment stripped)."""
    parts = line.split(b";", 1)[0].split(None, 1)
    rest = parts[1] if len(parts) > 1 else b""
    return {m.group(1).upper().decode(): float(m.group(2)) for m in _PARAM.finditer(rest)}


def read(path) -> GcodeInfo:
    path = Path(path)
    info = GcodeInfo(path=path, size=path.stat().st_size)
    cfg = {}
    thumb_lines, in_thumb, thumb_size = [], False, None
    in_config = False
    layer = 0
    tool = None
    tools_seen = []
    absolute_xy = True
    relative_e = True
    x = y = 0.0
    feed = 0.0
    area = math.pi * (1.75 / 2) ** 2
    peak = 0.0
    with path.open("rb") as f:
        for n, raw in enumerate(f, 1):
            line = raw.strip()
            if not line:
                continue
            c0 = line[:1]
            if c0 == b";":
                if in_thumb:
                    if line.startswith(b"; thumbnail end") or line.startswith(b"; thumbnail_PNG end"):
                        in_thumb = False
                        try:
                            png = base64.b64decode(b"".join(thumb_lines))
                            if png[:8] == b"\x89PNG\r\n\x1a\n":
                                info.thumbnails.append(Thumbnail(thumb_size[0], thumb_size[1], png))
                        except (ValueError, TypeError):
                            pass
                    else:
                        thumb_lines.append(line[1:].strip())
                    continue
                if line.startswith(b"; thumbnail begin") or line.startswith(b"; thumbnail_PNG begin"):
                    m = re.search(rb"(\d+)x(\d+)", line)
                    thumb_size = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
                    thumb_lines, in_thumb = [], True
                    continue
                if line.startswith(b";LAYER_CHANGE"):
                    layer += 1
                    continue
                if line.startswith(b"; CONFIG_BLOCK_START") or line.startswith(b"; AnycubicSlicer_config = begin"):
                    in_config = True
                    info.has_config_block = True
                    continue
                if line.startswith(b"; CONFIG_BLOCK_END"):
                    in_config = False
                    continue
                if b"paint_info" in line[:20]:
                    info.has_paint_info = True
                if n < 400 or in_config or line.startswith(b"; filament used") or line.startswith(b"; total ") \
                        or line.startswith(b"; estimated printing time") or line.startswith(b"; generated by"):
                    text = line.decode("utf-8", "replace")
                    if text.startswith("; generated by"):
                        info.generator = text[len("; generated by"):].split(" on ")[0].strip()
                        continue
                    m = _CFG.match(text)
                    if m:
                        cfg.setdefault(m.group(1).strip(), m.group(2).strip())
                continue
            # commands
            if c0 == b"T" and len(line) > 1 and line[1:2].isdigit():
                t = int(re.match(rb"T(\d+)", line).group(1))
                if t < 64:  # T255/T1000 style specials are not filament changes
                    tool = t
                    if info.initial_tool is None:
                        info.initial_tool = t
                    if not tools_seen or tools_seen[-1] != t:
                        tools_seen.append(t)
                continue
            if c0 == b"G":
                if line.startswith(b"G1 ") or line.startswith(b"G0 ") or line.startswith(b"G1\t"):
                    p = _params(line)
                    if "F" in p:
                        feed = p["F"]
                    nx = p.get("X", x if absolute_xy else 0.0)
                    ny = p.get("Y", y if absolute_xy else 0.0)
                    if not absolute_xy:
                        nx, ny = x + p.get("X", 0.0), y + p.get("Y", 0.0)
                    e = p.get("E")
                    if e and e > 0 and relative_e and feed > 0 and line[1:2] == b"1":
                        dist = math.hypot(nx - x, ny - y)
                        if dist >= 1.0:
                            vol = e / dist * area * feed / 60.0
                            if vol > peak:
                                peak = vol
                    x, y = nx, ny
                    continue
                word = line.split(b";", 1)[0].split(None, 1)[0] if line.split(b";", 1)[0].strip() else b""
                if word == b"G90":
                    absolute_xy = True
                elif word == b"G91":
                    absolute_xy = False
                elif word == b"G9111":
                    for m in _G9111.finditer(line):
                        info.start_macro[m.group(1).decode()] = float(m.group(2))
                    if "extruderTemp" in info.start_macro:
                        info.temp_commands.append(TempCommand(n, "G9111", info.start_macro["extruderTemp"], None, layer))
                continue
            if c0 == b"M":
                head = line.split(b" ", 1)[0].split(b";", 1)[0]
                if head in (b"M104", b"M109", b"M140", b"M190", b"M141", b"M191"):
                    p = _params(line)
                    if "S" in p or "R" in p:
                        t = int(p["T"]) if "T" in p else tool
                        info.temp_commands.append(TempCommand(n, head.decode(), p.get("S", p.get("R")), t, layer))
                elif head == b"M83":
                    relative_e = True
                elif head == b"M82":
                    relative_e = False
                elif head == b"M220":
                    info.m220_count += 1
                elif head == b"M221":
                    info.m221_count += 1
                elif head in (b"M106", b"M107"):
                    info.fan_commands += 1
                continue
            if line.startswith(b"EXCLUDE_OBJECT_DEFINE"):
                m = re.search(rb"NAME=(\S+)", line)
                if m:
                    info.objects.append(m.group(1).decode("utf-8", "replace"))

    info.config = cfg
    info.relative_e = relative_e
    info.peak_volumetric = round(peak, 2)
    info.tool_sequence = tools_seen
    _fill(info, cfg, layer)
    return info


def _first(cfg, *keys):
    for k in keys:
        if k in cfg and cfg[k] != "":
            return cfg[k]
    return None


def _fill(info, cfg, layers):
    info.printer_model = (_first(cfg, "printer_model") or "").strip('"')
    info.printer_preset = (_first(cfg, "printer_settings_id") or "").strip('"')
    info.print_preset = (_first(cfg, "print_settings_id") or "").strip('"')
    nd = _first(cfg, "nozzle_diameter")
    info.nozzle_diameter = _num(_split_list(nd)[0]) if nd else None
    info.layer_height = _num(_first(cfg, "layer_height"))
    info.first_layer_height = _num(_first(cfg, "initial_layer_print_height", "first_layer_height"))
    info.bed_type = (_first(cfg, "curr_bed_type") or "").strip('"')
    info.total_layers = _num(_first(cfg, "total layers count", "total layer number"), int) or layers
    est = _first(cfg, "estimated printing time (normal mode)", "model printing time", "print_time")
    info.estimated_time_s = parse_duration(est) if est else None
    changes = _first(cfg, "total filament change")
    info.filament_changes = _num(changes, int) if changes is not None else max(0, len(info.tool_sequence) - 1)

    types = _split_list(cfg["filament_type"]) if "filament_type" in cfg else []
    colours = _split_list(cfg["filament_colour"]) if "filament_colour" in cfg else []
    names = _split_list(cfg["filament_settings_id"]) if "filament_settings_id" in cfg else []
    used_mm = _list_num(cfg, "filament used [mm]")
    used_g = _list_num(cfg, "filament used [g]")
    n_first = _list_num(cfg, "nozzle_temperature_initial_layer", int)
    n_other = _list_num(cfg, "nozzle_temperature", int)
    lo = _list_num(cfg, "nozzle_temperature_range_low", int)
    hi = _list_num(cfg, "nozzle_temperature_range_high", int)
    mvs = _list_num(cfg, "filament_max_volumetric_speed")
    chamber = _list_num(cfg, "chamber_temperature", int) or _list_num(cfg, "chamber_temperatures", int)
    bed_keys = BED_KEYS.get(info.bed_type.lower())
    b_first = _list_num(cfg, bed_keys[0], int) if bed_keys else []
    b_other = _list_num(cfg, bed_keys[1], int) if bed_keys else []
    count = max(len(types), len(colours), len(used_mm), len(n_other), (max(info.tool_sequence) + 1) if info.tool_sequence else 0)

    def at(lst, i):
        return lst[i] if i < len(lst) else None

    used_tools = set(info.tool_sequence)
    for i in range(count):
        f = Filament(index=i, type=at(types, i) or "", colour=at(colours, i) or "#FFFFFF", name=at(names, i) or "",
                     used_mm=at(used_mm, i) or 0.0, used_g=at(used_g, i) or 0.0, nozzle_first=at(n_first, i),
                     nozzle_other=at(n_other, i), bed_first=at(b_first, i), bed_other=at(b_other, i),
                     range_low=at(lo, i), range_high=at(hi, i), max_volumetric=at(mvs, i), chamber=at(chamber, i))
        f.used = (f.used_mm or 0) > 0 or (not used_mm and i in used_tools)
        info.filaments.append(f)
    if not info.filaments and info.start_macro:
        info.filaments.append(Filament(index=0, used=True, nozzle_first=int(info.start_macro.get("extruderTemp", 0))))
    if info.filaments and not any(f.used for f in info.filaments):
        (info.filaments[info.initial_tool or 0] if (info.initial_tool or 0) < len(info.filaments) else info.filaments[0]).used = True
    # The bed temperature actually written (G9111 / first M140) wins over the per-filament config for the first layer.
    if "bedTemp" in info.start_macro:
        for f in info.filaments:
            if f.used and f.bed_first is None:
                f.bed_first = int(info.start_macro["bedTemp"])
    if not info.has_config_block:
        info.warnings.append("no_config_block")
    if not info.thumbnails:
        info.warnings.append("no_thumbnail")
    if not info.start_macro:
        info.warnings.append("no_start_macro")
    if not info.relative_e:
        info.warnings.append("absolute_e")


def original_bed(info):
    """(first layer, other layers) bed temperatures as written in the G-code."""
    first = info.start_macro.get("bedTemp")
    other = None
    for c in info.temp_commands:
        if c.code in ("M140", "M190") and c.value > 0:
            if c.layer <= 1 and first is None:
                first = c.value
            elif c.layer >= 2 and other is None:
                other = c.value
    if other is None:
        used = [f for f in info.filaments if f.used and f.bed_other]
        other = max((f.bed_other for f in used), default=first)
    return (int(first) if first is not None else None, int(other) if other is not None else None)
