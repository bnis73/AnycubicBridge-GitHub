from acbridge.core import ace
from acbridge.core.gcode.metadata import Filament


def units(*boxes):
    data = {"multi_color_box": [{"id": i, "model_id": 40002, "slots": [
        {"index": j, "type": t, "color": c, "status": st, "consumables_percent": 80} for j, (t, c, st) in enumerate(b)]}
        for i, b in enumerate(boxes)]}
    return ace.merge_report({}, data)


RED, GREEN, WHITE = [255, 0, 0], [0, 255, 0], [255, 255, 255]


def fil(i, t, colour):
    return Filament(index=i, type=t, colour=colour, used=True)


def test_merge_partial_reports_keep_known_values():
    u = units([("PLA", RED, 5), ("PETG", GREEN, 5)])
    u = ace.merge_report(u, {"multi_color_box": [{"id": 0, "slots": [{"index": 1, "type": "PLA", "color": WHITE, "status": 5}]}]})
    slots = ace.all_slots(u)
    assert [s.type for s in slots] == ["PLA", "PLA"]
    assert slots[0].color == RED


def test_suggest_prefers_material_then_colour():
    u = units([("PETG", RED, 5), ("PLA", GREEN, 5), ("PLA", RED, 5), ("PLA", WHITE, 5)])
    fs = [fil(0, "PLA", "#FF0000"), fil(1, "PLA", "#00FF00")]
    assert ace.suggest(fs, u) == {0: "0:2", 1: "0:1"}


def test_validate_errors_block_the_print():
    u = units([("PETG", RED, 5), ("", WHITE, 0), ("PLA", GREEN, 1)])
    fs = [fil(0, "PLA", "#FF0000"), fil(1, "PLA", "#FFFFFF"), fil(2, "PLA", "#00FF00"), fil(3, "PLA", "#000000")]
    issues = ace.validate(fs, {0: "0:0", 1: "0:1", 2: "0:2"}, u)
    codes = {(i.code, i.filament) for i in issues if i.level == "error"}
    assert ("material_mismatch", 0) in codes
    assert ("slot_empty", 1) in codes
    assert ("slot_not_ready", 2) in codes
    assert ("unmapped", 3) in codes
    assert ace.has_errors(issues)


def test_external_spool_rules():
    one = [fil(0, "PLA", "#FFFFFF")]
    assert not ace.has_errors(ace.validate(one, {0: ace.EXTERNAL}, {}))
    two = one + [fil(1, "PLA", "#000000")]
    assert any(i.code == "external_multicolour" for i in ace.validate(two, {0: ace.EXTERNAL, 1: ace.EXTERNAL}, {}))
    assert ace.ams_settings(one, {0: ace.EXTERNAL}, {}) == {"use_ams": False, "ams_box_mapping": []}


def test_ams_settings_indices_and_gaps():
    u = units([("PLA", RED, 5), ("PLA", GREEN, 5), ("PLA", WHITE, 5), ("PLA", WHITE, 5)],
              [("PLA", RED, 5), ("PLA", GREEN, 5), ("PLA", WHITE, 5), ("PLA", WHITE, 5)])
    fs = [fil(0, "PLA", "#FF0000"), fil(2, "PLA", "#00FF00")]        # filament 2 (index 1) unused
    ams = ace.ams_settings(fs, {0: "1:0", 2: "0:1"}, u)
    m = ams["ams_box_mapping"]
    assert ams["use_ams"] and [e["paint_index"] for e in m] == [0, 1, 2]
    assert m[0]["ams_index"] == 4 and m[2]["ams_index"] == 1
    assert m[1]["ams_index"] == m[0]["ams_index"]                     # gap points at a real, loaded slot


def test_material_families():
    assert ace.family("PLA Matte") == ace.family("PLA")
    assert ace.family("PETG") != ace.family("PLA")
