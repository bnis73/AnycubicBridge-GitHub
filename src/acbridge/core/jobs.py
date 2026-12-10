"""Set & Send: check a job, write the modified copy, upload it and start it. The UI only calls this after the user
pressed Print in the Set & Send window; nothing here starts a print on its own."""

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import ace, printers
from .ace import Issue
from .gcode import modify
from .lan.client import LanError, file_md5, print_start_payload
from ..paths import jobs_dir

SPEED_RANGE = (50, 150)
FLOW_RANGE = (90, 110)
KNOWN_CODES = {10111: "code_10111", 11503: "code_11503", 10010: "code_busy", 11504: "code_slot"}


@dataclass
class SendRequest:
    info: object                     # GcodeInfo
    printer_id: str
    model: object                    # PrinterModel
    mapping: dict                    # {filament index: slot key | "external"}
    options: dict                    # {"auto_leveling": bool, ...} only options the printer supports
    mods: modify.Modifications
    speed_mode: int | None = None    # 1 silent, 2 standard, 3 sport; None = leave
    ranges: dict = field(default_factory=dict)       # {filament index: (lo, hi)} nozzle range for warnings
    bed_range: tuple | None = None
    max_volumetric: float | None = None              # lowest max volumetric flow of the used filaments


def effective_nozzle(req, f, first):
    table = req.mods.nozzle_first if first else req.mods.nozzle_other
    return table.get(f.index, f.nozzle_first if first else f.nozzle_other)


def check(req: SendRequest, status, units=None) -> list:
    """Every reason not to print (level "error") plus warnings. Pure: no I/O."""
    issues = []
    info, model = req.info, req.model
    if status is None or not status.online:
        issues.append(Issue("error", "printer_offline"))
    elif not status.can_start:
        issues.append(Issue("error", "printer_busy", detail=status.state))
    if not printers.is_known(model.model_id):
        issues.append(Issue("error", "model_unknown"))
    if info.printer_model:
        sliced = printers.by_name(info.printer_model)
        if sliced is not None and sliced.model_id != model.model_id:
            issues.append(Issue("error", "wrong_printer_model", detail="%s / %s" % (info.printer_model, model.name)))
        elif sliced is None:
            issues.append(Issue("warning", "unknown_sliced_model", detail=info.printer_model))
    else:
        issues.append(Issue("warning", "no_printer_model"))
    if not info.used_filaments:
        issues.append(Issue("error", "no_filament"))
    if "no_config_block" in info.warnings:
        issues.append(Issue("warning", "no_config_block"))
    if "no_thumbnail" in info.warnings:
        issues.append(Issue("info", "no_thumbnail"))
    if "absolute_e" in info.warnings:
        issues.append(Issue("warning", "absolute_e"))

    # temperatures
    for f in info.used_filaments:
        for first in (True, False):
            v = effective_nozzle(req, f, first)
            if v is None:
                continue
            if v > model.nozzle_max:
                issues.append(Issue("error", "nozzle_over_printer", f.index, detail="%d > %d" % (v, model.nozzle_max)))
            elif v < model.nozzle_min_extrude:
                issues.append(Issue("error", "nozzle_too_cold", f.index, detail="%d < %d" % (v, model.nozzle_min_extrude)))
            rng = req.ranges.get(f.index) or (f.range_low, f.range_high)
            if rng and rng[0] is not None and rng[1] is not None and not rng[0] <= v <= rng[1]:
                issues.append(Issue("warning", "nozzle_outside_range", f.index, detail="%d (%d-%d)" % (v, rng[0], rng[1])))
    for v in (req.mods.bed_first, req.mods.bed_other):
        if v is None:
            continue
        if v > model.bed_max:
            issues.append(Issue("error", "bed_over_printer", detail="%d > %d" % (v, model.bed_max)))
        elif v < 0:
            issues.append(Issue("error", "bed_negative"))
        if req.bed_range and not req.bed_range[0] <= v <= req.bed_range[1]:
            issues.append(Issue("warning", "bed_outside_range", detail="%d (%d-%d)" % (v, *req.bed_range)))
    if req.mods.chamber:
        if not model.chamber_heater:
            issues.append(Issue("error", "chamber_unsupported"))
        elif req.mods.chamber > model.chamber_max:
            issues.append(Issue("error", "chamber_over_printer", detail="%d > %d" % (req.mods.chamber, model.chamber_max)))

    # overrides
    sp, fl = req.mods.speed_pct, req.mods.flow_pct
    if not SPEED_RANGE[0] <= sp <= SPEED_RANGE[1]:
        issues.append(Issue("error", "speed_out_of_range", detail=str(sp)))
    if not FLOW_RANGE[0] <= fl <= FLOW_RANGE[1]:
        issues.append(Issue("error", "flow_out_of_range", detail=str(fl)))
    limit = req.max_volumetric
    if limit is None:
        limit = min((f.max_volumetric for f in info.used_filaments if f.max_volumetric), default=None)
    if limit and info.peak_volumetric:
        peak = info.peak_volumetric * sp / 100 * fl / 100
        if (sp > 100 or fl > 100) and peak > limit * 1.02:
            issues.append(Issue("error", "volumetric_exceeded", detail="%.1f > %.1f mm3/s" % (peak, limit)))
        elif info.peak_volumetric > limit * 1.05:
            issues.append(Issue("warning", "volumetric_sliced_high", detail="%.1f > %.1f mm3/s" % (info.peak_volumetric, limit)))

    # filament mapping
    if units is not None and status is not None and status.online and not getattr(status, "ace_reported", True)             and any(req.mapping.get(f.index) != ace.EXTERNAL for f in info.used_filaments):
        issues.append(Issue("error", "ace_not_reported"))
        units = None                                   # nothing known about the slots yet: no further slot checks
    if units is not None:
        issues += ace.validate(info.used_filaments, req.mapping, units)
        if not units and any(req.mapping.get(f.index) != ace.EXTERNAL for f in info.used_filaments):
            issues.append(Issue("error", "no_ace_detected"))
        n_units = len([u for u in units if u >= 0])
        if model.ace.get("max_units") and n_units > model.ace["max_units"]:
            issues.append(Issue("warning", "more_ace_than_supported", detail=str(n_units)))
    return issues


def remote_name(info):
    base = re.sub(r"[^A-Za-z0-9 ._()+\-]", "_", info.model_name).strip(" ._") or "print"
    return base[:80] + ".gcode"


def prepare_copy(req: SendRequest):
    """Write the modified copy into the jobs folder and verify it. Returns modify.Result."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = jobs_dir() / ("%s_%s.gcode" % (stamp, remote_name(req.info)[:-6]))
    res = modify.write_copy(req.info, req.mods, dest)
    problems = modify.verify_copy(dest, {"nozzle_max": req.model.nozzle_max, "bed_max": req.model.bed_max,
                                         "chamber_max": req.model.chamber_max}, req.model.nozzle_min_extrude)
    if problems:
        raise LanError("copy_failed_verification", "; ".join("%s line %d: %s" % p for p in problems[:5]))
    return res


def describe_code(code):
    return KNOWN_CODES.get(code, "")


def send(conn, req: SendRequest, copy_result, progress=None, cancelled=None, log=None):
    """Upload the verified copy and start it. conn: manager.PrinterConn. Raises LanError on any failure.
    Returns the start report."""
    say = log or (lambda *_: None)
    client = conn.client
    if client is None or not client.connected:
        raise LanError("not_connected")
    status = conn.snapshot()
    if not status.can_start:
        raise LanError("printer_busy", status.state)
    path = Path(copy_result.path)
    size = path.stat().st_size
    md5 = copy_result.md5 or file_md5(path)
    say("upload")
    stored = client.upload(path, remote_name(req.info), progress=progress, cancelled=cancelled)
    status = conn.snapshot()
    if not status.can_start:
        raise LanError("printer_busy", status.state)
    units = status.ace_units
    ams = ace.ams_settings(req.info.used_filaments, req.mapping, units)
    payload = print_start_payload(stored, size, md5, ams, req.options)
    say("start")
    reply = client.start_print(payload)
    if reply is None:
        raise LanError("no_answer")
    if reply.get("ack"):
        raise LanError("no_result")
    code = reply.get("code")
    if reply.get("state") in ("failed", "stoped") or (isinstance(code, int) and code not in (0, 200)):
        raise LanError("printer_refused", "%s %s" % (code, reply.get("msg") or ""))
    # A start report alone is no proof: a wrong file ends the task within a second (code 10111). Watch briefly.
    end = time.time() + 6
    while time.time() < end:
        time.sleep(0.5)
        s = conn.snapshot()
        if s.state == "error" or (s.raw_state == "stoped" and s.last_code not in (None, 0, 200)):
            raise LanError("printer_ended", "%s %s" % (s.last_code, s.last_error))
        if s.raw_state and s.raw_state not in ("checking", "free", "") and s.state == "printing":
            break
    if req.speed_mode in (1, 3):
        client.set_speed_mode(req.speed_mode)
    say("started")
    return reply
