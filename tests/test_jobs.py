from acbridge.core import ace, jobs, printers
from acbridge.core.gcode import metadata, modify
from acbridge.core.lan.state import PrinterStatus

S1 = printers.get("20025")
S1MAX = printers.get("20029")


def ready_status(units=None):
    st = PrinterStatus(online=True, state="idle", ace_reported=True)
    st.ace_units = units or {}
    return st


def units_for(n=4):
    colours = [[255, 0, 0], [0, 255, 0], [255, 255, 255], [0, 0, 0]]
    return ace.merge_report({}, {"multi_color_box": [{"id": 0, "slots": [
        {"index": i, "type": "PLA", "color": colours[i], "status": 5} for i in range(n)]}]})


def request(info, model=S1, mapping=None, **mods):
    return jobs.SendRequest(info=info, printer_id="p", model=model, mapping={0: "0:0", 1: "0:1"} if mapping is None else mapping,
                            options={"auto_leveling": True}, mods=modify.Modifications(**mods))


def codes(issues, level="error"):
    return {i.code for i in issues if i.level == level}


def test_good_job_has_no_errors(gcode):
    info = metadata.read(gcode)
    u = units_for()
    assert not codes(jobs.check(request(info), ready_status(u), u))


def test_offline_and_busy_block(gcode):
    info = metadata.read(gcode)
    assert "printer_offline" in codes(jobs.check(request(info), None, {}))
    busy = ready_status(units_for())
    busy.state = "printing"
    assert "printer_busy" in codes(jobs.check(request(info), busy, busy.ace_units))


def test_wrong_model_blocks(gcode):
    info = metadata.read(gcode)
    u = units_for()
    assert "wrong_printer_model" in codes(jobs.check(request(info, model=S1MAX), ready_status(u), u))


def test_temperature_limits(gcode):
    info = metadata.read(gcode)
    u = units_for()
    hot = jobs.check(request(info, nozzle_first={0: 320}), ready_status(u), u)
    assert "nozzle_over_printer" in codes(hot)
    cold = jobs.check(request(info, nozzle_other={1: 150}), ready_status(u), u)
    assert "nozzle_too_cold" in codes(cold)
    outside = jobs.check(request(info, nozzle_first={0: 240}), ready_status(u), u)
    assert "nozzle_outside_range" in codes(outside, "warning") and not codes(outside)
    assert "bed_over_printer" in codes(jobs.check(request(info, bed_first=130), ready_status(u), u))


def test_chamber_only_on_printers_with_heater(gcode):
    info = metadata.read(gcode)
    u = units_for()
    assert "chamber_unsupported" in codes(jobs.check(request(info, chamber=50), ready_status(u), u))


def test_speed_flow_and_volumetric(gcode):
    info = metadata.read(gcode)
    u = units_for()
    assert "speed_out_of_range" in codes(jobs.check(request(info, speed_pct=200), ready_status(u), u))
    assert "flow_out_of_range" in codes(jobs.check(request(info, flow_pct=120), ready_status(u), u))
    info.peak_volumetric = 20.5
    assert "volumetric_exceeded" in codes(jobs.check(request(info, speed_pct=150), ready_status(u), u))


def test_multicolour_without_ace_blocks(gcode):
    info = metadata.read(gcode)
    issues = jobs.check(request(info, mapping={}), ready_status({}), {})
    assert {"no_ace_detected", "unmapped"} <= codes(issues)


def test_remote_name_is_safe(gcode):
    info = metadata.read(gcode)
    info.config["model_name"] = "a/b:c*?"
    name = jobs.remote_name(info)
    assert name.endswith(".gcode") and "/" not in name and ":" not in name
