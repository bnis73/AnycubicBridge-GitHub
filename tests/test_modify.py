import hashlib

import pytest

from acbridge.core.gcode import metadata, modify

LIMITS = {"nozzle_max": 300, "bed_max": 110, "chamber_max": 0}


def md5(p):
    return hashlib.md5(p.read_bytes()).hexdigest()


def lines(p):
    return p.read_text(encoding="utf-8").splitlines()


def test_no_changes_keeps_every_command(gcode, tmp_path):
    info = metadata.read(gcode)
    out = tmp_path / "copy.gcode"
    modify.write_copy(info, modify.Modifications(), out)
    a = [l for l in lines(gcode) if l and not l.startswith(";")]
    b = [l for l in lines(out) if l and not l.startswith(";")]
    assert a == b


def test_original_is_never_written(gcode):
    info = metadata.read(gcode)
    before = md5(gcode)
    with pytest.raises(Exception):
        modify.write_copy(info, modify.Modifications(nozzle_first={0: 230}), gcode)
    assert md5(gcode) == before


def test_nozzle_first_and_other_per_tool(gcode, tmp_path):
    info = metadata.read(gcode)
    before = md5(gcode)
    out = tmp_path / "copy.gcode"
    mods = modify.Modifications(nozzle_first={0: 228, 1: 225}, nozzle_other={0: 212, 1: 218})
    res = modify.write_copy(info, mods, out)
    assert md5(gcode) == before
    assert res.changed_lines > 0
    text = lines(out)
    assert any(l.startswith("G9111") and "extruderTemp=228" in l for l in text)
    # after each T1 on layer 2+ the tool's other-layer temperature is used
    after_t1 = [text[i + 1] for i, l in enumerate(text) if l == "T1"]
    assert any("S218" in l for l in after_t1)
    assert not any(l.startswith("M104 S210") for l in text)
    assert not modify.verify_copy(out, LIMITS)


def test_shutdown_and_zero_are_kept(gcode, tmp_path):
    info = metadata.read(gcode)
    out = tmp_path / "copy.gcode"
    modify.write_copy(info, modify.Modifications(nozzle_first={0: 230, 1: 230}, nozzle_other={0: 220, 1: 220},
                                                 bed_first=70, bed_other=62), out)
    text = lines(out)
    assert "M104 S0" in text and "M140 S0" in text
    assert any(l.startswith("M140 S70") for l in text)
    assert any(l.startswith("M140 S62") for l in text)


def test_layer_two_insert_when_first_equals_other(gcode_factory, tmp_path):
    g = gcode_factory(colours=("#FFFFFF",), types=("PLA",), first=(210,), other=(210,), with_tool_changes=False)
    info = metadata.read(g)
    out = tmp_path / "copy.gcode"
    modify.write_copy(info, modify.Modifications(nozzle_first={0: 220}, nozzle_other={0: 205}), out)
    text = lines(out)
    z2 = text.index(";Z:0.4")
    assert any(l.startswith("M104 S205") for l in text[z2:z2 + 6])
    assert any(l.startswith("G9111") and "extruderTemp=220" in l for l in text)


def test_speed_and_flow(gcode, tmp_path):
    info = metadata.read(gcode)
    out = tmp_path / "copy.gcode"
    modify.write_copy(info, modify.Modifications(speed_pct=90, flow_pct=95), out)
    text = lines(out)
    assert not any(l.strip() == "M220 S100" for l in text)
    assert any(l.startswith("M220 S90") for l in text)
    assert any(l.startswith("M221 S95") for l in text)


def test_fan_scale_never_turns_a_fan_on(gcode, tmp_path):
    info = metadata.read(gcode)
    out = tmp_path / "copy.gcode"
    modify.write_copy(info, modify.Modifications(part_fan=modify.FanOverride("scale", 50)), out)
    text = lines(out)
    assert any(l.startswith("M106 S128") for l in text)
    assert any(l.startswith("M106 S100") for l in text)
    assert "M107" in text


def test_verify_finds_values_over_the_limit(tmp_path):
    p = tmp_path / "bad.gcode"
    p.write_text("M104 S320\nM140 S60\nM109 S150\n", encoding="utf-8")
    problems = modify.verify_copy(p, LIMITS, 170)
    assert any(pr[1] == 1 for pr in problems)
