"""ACE parsing against real multiColorBox/getInfo answers from the owner's printers (tests/fixtures/ace_real_captures.json,
captured read-only 2026-12-10) and against partial/edge reports."""
import copy
import json
from pathlib import Path

from acbridge.core import ace
from acbridge.core.gcode.metadata import Filament
from acbridge.core.lan import state

CAP = json.loads((Path(__file__).parent / "fixtures" / "ace_real_captures.json").read_text(encoding="utf-8"))


def parsed(name):
    st = state.PrinterStatus(online=True, state="idle")
    state.apply(st, "multiColorBox", copy.deepcopy(CAP[name]))
    return st


def test_s1_max_ace2pro_exact_values():
    st = parsed("kobra_s1_max_ace2pro")
    assert st.ace_reported and list(st.ace_units) == [0]
    u = st.ace_units[0]
    assert u.name == "ACE 2 Pro #1" and u.humidity == 21 and u.temp == 19
    s = u.slots
    assert [x.hex for x in s] == ["#FFFFFF", "#7C4D3A", "#212721", "#EF60A3"]
    assert [x.type for x in s] == ["PLA"] * 4
    assert [x.source for x in s] == ["manual", "rfid", "manual", "manual"]
    assert s[1].sku == "AHPLBZ-106" and s[1].percent == 63
    assert s[0].percent is None                       # 0 from a hand-set roll means unknown
    assert all(x.ready for x in s)


def test_s1_ace_pro_humidity_zero_is_unknown():
    for name in ("kobra_s1_acepro_petg", "kobra_s1_acepro_pla"):
        u = parsed(name).ace_units[0]
        assert u.name == "ACE Pro #1" and u.humidity is None


def test_rfid_slot_with_zero_percent():
    s = parsed("kobra_s1_acepro_pla").ace_units[0].slots[0]
    assert s.rfid and s.sku == "AHPLSL-106" and s.percent is None and s.hex == "#8A8D8F"


def test_auto_mapping_uses_real_colours():
    st = parsed("kobra_s1_max_ace2pro")
    fs = [Filament(index=0, type="PLA", colour="#EF60A3", used=True),
          Filament(index=1, type="PLA", colour="#7C4D3A", used=True),
          Filament(index=2, type="PLA", colour="#FFFFFF", used=True)]
    assert ace.suggest(fs, st.ace_units) == {0: "0:3", 1: "0:1", 2: "0:0"}
    assert not [i for i in ace.validate(fs, {0: "0:3", 1: "0:1", 2: "0:0"}, st.ace_units) if i.level != "info"]


def test_petg_slots_refuse_pla():
    st = parsed("kobra_s1_acepro_petg")
    fs = [Filament(index=0, type="PLA", colour="#AFAFAF", used=True)]
    assert ace.suggest(fs, st.ace_units) == {}
    assert "material_mismatch" in {i.code for i in ace.validate(fs, {0: "0:0"}, st.ace_units)}


def test_push_changes_only_what_it_carries():
    st = parsed("kobra_s1_max_ace2pro")
    push = {"type": "multiColorBox", "action": "autoUpdateInfo", "state": "done",
            "data": {"multi_color_box": [{"id": 0, "slots": [{"index": 2, "type": "PETG", "color": [0, 128, 255],
                                                              "status": 5, "edit_status": 1}]}]}}
    state.apply(st, "multiColorBox", push)
    s = st.ace_units[0].slots
    assert s[2].type == "PETG" and s[2].hex == "#0080FF"
    assert s[1].hex == "#7C4D3A" and s[1].sku == "AHPLBZ-106"          # untouched
    assert st.ace_units[0].humidity == 21


def test_complete_report_removes_and_empties():
    st = parsed("kobra_s1_max_ace2pro")
    two = {"type": "multiColorBox", "action": "getInfo", "state": "success",
           "data": {"multi_color_box": [{"id": 1, "model_id": 40001, "slots": [
               {"index": 0, "type": "PLA", "color": [1, 2, 3], "status": 5, "edit_status": 1}]}]}}
    state.apply(st, "multiColorBox", two)
    assert list(st.ace_units) == [1]                          # unit 0 is gone
    s = st.ace_units[1].slots
    assert len(s) == 4 and s[0].ready and all(x.empty and not x.reported for x in s[1:])


def test_failed_query_changes_nothing():
    st = parsed("kobra_s1_max_ace2pro")
    state.apply(st, "multiColorBox", {"type": "multiColorBox", "action": "getInfo", "state": "failed", "code": 500,
                                      "data": {"multi_color_box": []}})
    assert list(st.ace_units) == [0]


def test_missing_colour_is_unknown_not_white():
    st = state.PrinterStatus(online=True)
    state.apply(st, "multiColorBox", {"action": "getInfo", "state": "success", "data": {"multi_color_box": [
        {"id": 0, "slots": [{"index": 0, "type": "PLA", "status": 5}]}]}})
    s = st.ace_units[0].slots[0]
    assert s.color is None and s.hex == ""
    f = [Filament(index=0, type="PLA", colour="#FFFFFF", used=True)]
    assert ace.suggest(f, st.ace_units) == {0: "0:0"}         # still mappable by material
    assert "colour_unknown" in {i.code for i in ace.validate(f, {0: "0:0"}, st.ace_units)}
    ams = ace.ams_settings(f, {0: "0:0"}, st.ace_units)
    assert ams["ams_box_mapping"][0]["ams_color"] == [255, 255, 255, 255]   # the sliced colour, not a guess


def test_empty_and_reading_slots():
    st = state.PrinterStatus(online=True)
    state.apply(st, "multiColorBox", {"action": "getInfo", "state": "success", "data": {"multi_color_box": [
        {"id": 0, "slots": [{"index": 0, "type": "", "color": [0, 0, 0], "status": 0, "edit_status": 2},
                            {"index": 1, "type": "", "status": 8},
                            {"index": 2, "type": "PLA", "color": [9, 9, 9], "status": 3, "edit_status": 1}]}]}})
    s = st.ace_units[0].slots
    assert s[0].empty and not s[0].ready and s[0].source == "unknown"
    assert s[1].reading and not s[1].empty and not s[1].ready
    assert not s[2].ready and not s[2].empty
    f = [Filament(index=0, type="PLA", colour="#090909", used=True)]
    codes = {i.code for i in ace.validate(f, {0: "0:2"}, st.ace_units)}
    assert "slot_not_ready" in codes


def test_eight_slots_two_units_and_multicolour():
    st = state.PrinterStatus(online=True)
    boxes = []
    for b in (0, 1):
        boxes.append({"id": b, "model_id": 40001 + b, "slots": [
            {"index": i, "type": "PLA", "color": [b * 100, i * 50, 10], "status": 5, "edit_status": 1} for i in range(4)]})
    boxes[1]["slots"][3]["color_group"] = [[255, 0, 0, 255], [0, 0, 255, 255]]
    state.apply(st, "multiColorBox", {"action": "getInfo", "state": "success", "data": {"multi_color_box": boxes}})
    slots = ace.all_slots(st.ace_units)
    assert len(slots) == 8
    assert [ace.ams_index(s, st.ace_units) for s in slots] == list(range(8))
    mc = slots[7]
    assert mc.multicolour and ace.slot_distance([0, 0, 255], mc) < 1
