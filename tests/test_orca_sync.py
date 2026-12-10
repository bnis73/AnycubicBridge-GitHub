"""OrcaSlicer filament sync: lane_data from real ACE answers, the local HTTP service as OrcaSlicer's Moonraker agent
uses it, linking printer presets (with restore) and preloading colours into OrcaSlicer.conf."""
import copy
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from acbridge.core import orca, orca_sync
from acbridge.core.lan import state
from acbridge.core.settings import PrinterConfig, Settings

CAP = json.loads((Path(__file__).parent / "fixtures" / "ace_real_captures.json").read_text(encoding="utf-8"))


def status_from(name, online=True):
    st = state.PrinterStatus(online=True, state="idle")
    state.apply(st, "multiColorBox", copy.deepcopy(CAP[name]))
    st.online = online                       # as after a lost connection: the last ACE data must not be served
    return st


def test_lane_data_from_real_s1_max():
    lanes = orca_sync.lane_data(status_from("kobra_s1_max_ace2pro"))
    assert [lanes["lane%d" % i]["color"] for i in range(1, 5)] == ["#FFFFFF", "#7C4D3A", "#212721", "#EF60A3"]
    assert [lanes["lane%d" % i]["lane"] for i in range(1, 5)] == ["0", "1", "2", "3"]
    assert lanes["lane2"]["sku"] == "AHPLBZ-106" and lanes["lane1"]["source"] == "manual"
    trays, units = orca_sync.orca_view(lanes)
    assert units == 1
    assert trays == [(0, True, "PLA", "FFFFFFFF"), (1, True, "PLA", "7C4D3AFF"), (2, True, "PLA", "212721FF"),
                     (3, True, "PLA", "EF60A3FF")]


def test_lane_data_petg_printer():
    trays, _ = orca_sync.orca_view(orca_sync.lane_data(status_from("kobra_s1_acepro_petg")))
    assert [t[2] for t in trays] == ["PETG"] * 4 and trays[1][3] == "FF6A14FF"


def test_unknown_state_is_refused_not_defaulted():
    with pytest.raises(orca_sync.NotAvailable):
        orca_sync.lane_data(status_from("kobra_s1_max_ace2pro", online=False))
    with pytest.raises(orca_sync.NotAvailable):
        orca_sync.lane_data(state.PrinterStatus(online=True))          # ACE never reported
    with pytest.raises(orca_sync.NotAvailable):
        orca_sync.lane_data(None)


def test_empty_unknown_colour_and_eight_slots():
    st = state.PrinterStatus(online=True)
    boxes = [{"id": b, "slots": [{"index": i, "type": "PLA", "color": [b * 100, i * 40, 0], "status": 5,
                                  "edit_status": 1} for i in range(4)]} for b in (0, 1)]
    boxes[0]["slots"][1] = {"index": 1, "type": "", "status": 0}                  # empty
    boxes[1]["slots"][2] = {"index": 2, "type": "PETG", "status": 5}              # colour not reported
    state.apply(st, "multiColorBox", {"action": "getInfo", "state": "success", "data": {"multi_color_box": boxes}})
    trays, units = orca_sync.orca_view(orca_sync.lane_data(st))
    assert units == 2 and [t[0] for t in trays] == list(range(8))
    assert trays[1] == (1, False, "", "00000000")
    assert trays[6] == (6, True, "PETG", "00000000")                              # no invented colour
    assert trays[7][3] == "6478" + "00FF"


# -- the HTTP service ---------------------------------------------------------------------------------------------

class FakeConn:
    def __init__(self, st):
        self.st = st

    def snapshot(self):
        return self.st


class FakeManager:
    def __init__(self, conns):
        self.conns = conns

    def get(self, pid):
        return self.conns.get(pid)


@pytest.fixture
def service(tmp_path, monkeypatch):
    settings = Settings(path=tmp_path / "settings.json")
    a = PrinterConfig(name="S1 Max", host="192.168.1.50", model_id="20029")
    b = PrinterConfig(name="S1#2", host="192.168.1.52", model_id="20025")
    settings.upsert_printer(a)
    settings.upsert_printer(b)
    conns = {a.id: FakeConn(status_from("kobra_s1_max_ace2pro")), b.id: FakeConn(status_from("kobra_s1_acepro_pla"))}
    uploads = []
    monkeypatch.setattr(orca_sync, "BASE_PORT", 27125)
    srv = orca_sync.SyncServer(settings, FakeManager(conns), on_upload=lambda p, pid: uploads.append((p, pid)),
                               conf_path=tmp_path / "none.conf")
    ports = srv.start()
    yield srv, settings, a, b, ports, conns, uploads
    srv.stop()


def get(port, path):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def post(port, path, body=b"", ctype="application/json"):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=body, method="POST",
                                 headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, json.loads(r.read())


def test_service_answers_like_moonraker(service):
    srv, settings, a, b, ports, conns, _ = service
    code, info = get(ports[a.id], "/server/info")
    assert code == 200 and info["result"]["klippy_state"] == "ready" and info["result"]["machine_name"] == "S1 Max"
    code, data = get(ports[a.id], "/server/database/item?namespace=lane_data")
    assert code == 200 and data["result"]["namespace"] == "lane_data"
    assert data["result"]["value"]["lane2"]["color"] == "#7C4D3A"
    code, data = get(ports[b.id], "/server/database/item?namespace=lane_data")
    assert data["result"]["value"]["lane1"]["color"] == "#8A8D8F"                 # each port its own printer
    assert get(ports[a.id], "/printer/objects/query?mmu")[1]["result"]["status"] == {}


def test_device_tab_page_shows_ace(service):
    srv, settings, a, b, ports, conns, _ = service
    with urllib.request.urlopen("http://127.0.0.1:%d/" % ports[b.id], timeout=5) as r:
        html = r.read().decode("utf-8")
    assert "#8A8D8F" in html and "#F40031" in html and "AHPLSL-106" in html
    conns[b.id].st = state.PrinterStatus(online=True)
    with urllib.request.urlopen("http://127.0.0.1:%d/" % ports[b.id], timeout=5) as r:
        html = r.read().decode("utf-8")
    assert "unknown" in html and "#8A8D8F" not in html


def test_service_refuses_unknown_ace(service):
    srv, settings, a, b, ports, conns, _ = service
    conns[a.id].st = state.PrinterStatus(online=True)
    code, data = get(ports[a.id], "/server/database/item?namespace=lane_data")
    assert code == 503 and "error" in data
    conns[a.id].st = status_from("kobra_s1_max_ace2pro", online=False)
    assert get(ports[a.id], "/server/database/item?namespace=lane_data")[0] == 503
    assert get(ports[a.id], "/server/info")[1]["result"]["klippy_state"] == "disconnected"


def test_upload_opens_set_and_send_and_start_does_nothing(service):
    srv, settings, a, b, ports, conns, uploads = service
    boundary = "XyZ"
    body = ("--{b}\r\nContent-Disposition: form-data; name=\"root\"\r\n\r\ngcodes\r\n"
            "--{b}\r\nContent-Disposition: form-data; name=\"print\"\r\n\r\ntrue\r\n"
            "--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"..\\\\evil/Cube.gcode\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\nG28\nG1 X1\n\r\n--{b}--\r\n").format(b=boundary).encode()
    code, res = post(ports[b.id], "/server/files/upload", body, "multipart/form-data; boundary=" + boundary)
    assert code == 201 and res["result"]["print_started"] is False and res["result"]["item"]["path"] == "Cube.gcode"
    (path, pid), = uploads
    assert pid == b.id and Path(path).read_bytes() == b"G28\nG1 X1\n" and Path(path).name == "Cube.gcode"
    code, res = post(ports[b.id], "/printer/print/start?filename=Cube.gcode")
    assert code == 200 and len(uploads) == 1                                       # nothing else happened


def test_selected_orca_preset_decides(service, tmp_path):
    """OrcaSlicer 2.4.2 keeps using the first port when switching between Moonraker presets."""
    srv, settings, a, b, ports, conns, _ = service
    man = orca_sync.manifest()
    man["links"] = {"x.json": {"name": "Kobra S1#2 profile", "printer_id": b.id, "port": ports[b.id], "original": {}}}
    orca_sync._save_manifest(man)
    conf = tmp_path / "none.conf"
    orca_sync.write_conf({"presets": {"machine": "Kobra S1#2 profile"}}, conf)
    code, data = get(ports[a.id], "/server/database/item?namespace=lane_data")    # asked on the S1 Max port
    assert data["result"]["value"]["lane1"]["color"] == "#8A8D8F"                 # but S1#2 is selected in Orca
    req = urllib.request.Request("http://127.0.0.1:%d/server/database/item?namespace=lane_data" % ports[a.id],
                                 headers={"User-Agent": "OrcaSlicer/2.5.3"})
    with urllib.request.urlopen(req, timeout=5) as r:                               # 2.5+ switches ports itself
        assert json.loads(r.read())["result"]["value"]["lane1"]["color"] == "#FFFFFF"
    assert orca_sync.old_orca("OrcaSlicer/2.4.2") and not orca_sync.old_orca("OrcaSlicer/2.10.0")
    orca_sync.write_conf({"presets": {"machine": "something else"}}, conf)
    assert get(ports[a.id], "/server/database/item?namespace=lane_data")[1]["result"]["value"]["lane1"]["color"] == "#FFFFFF"
    orca_sync._save_manifest({"ports": man["ports"], "links": {}})


# -- linking OrcaSlicer printer presets ------------------------------------------------------------------------------

@pytest.fixture
def orca_home(tmp_path, monkeypatch):
    root = tmp_path / "OrcaSlicer"
    m = root / "user" / "default" / "machine"
    m.mkdir(parents=True)
    (m / "Kobra s1#2.json").write_text(json.dumps({
        "from": "User", "inherits": "Anycubic Kobra S1 0.4 nozzle", "name": "Kobra s1#2", "print_host": "192.168.1.52",
        "nozzle_type": ["hardened_steel"], "printer_settings_id": "Kobra s1#2", "version": "2.4.0.2"}), encoding="utf-8")
    (m / "Other.json").write_text(json.dumps({"from": "User", "inherits": "Voron", "name": "Other",
                                               "print_host": "10.0.0.9", "host_type": "octoprint"}), encoding="utf-8")
    monkeypatch.setattr(orca, "orca_config_dirs", lambda: [root])
    monkeypatch.setattr(orca, "orca_running", lambda: False)
    orca_sync._save_manifest({"ports": {}, "links": {}})
    settings = Settings(path=tmp_path / "s.json")
    cfg = PrinterConfig(name="S1#2", host="192.168.1.52", model_id="20025")
    settings.upsert_printer(cfg)
    return root, m, settings, cfg


def test_auto_link_and_restore(orca_home):
    root, m, settings, cfg = orca_home
    before = (m / "Kobra s1#2.json").read_text(encoding="utf-8")
    other_before = (m / "Other.json").read_text(encoding="utf-8")
    assert orca_sync.auto_link(settings) == ["Kobra s1#2"]
    data = json.loads((m / "Kobra s1#2.json").read_text(encoding="utf-8"))
    port = orca_sync.port_for(cfg.id)
    assert data["print_host"] == "127.0.0.1:%d" % port and data["printer_agent"] == "moonraker"
    assert data["host_type"] == "moonraker" and data["nozzle_type"] == ["hardened_steel"]   # the rest is untouched
    assert (m / "Other.json").read_text(encoding="utf-8") == other_before                   # not ours
    row = [r for r in orca_sync.link_status(settings) if r["name"] == "Kobra s1#2"][0]
    assert row["linked"] and row["printer_id"] == cfg.id
    assert orca_sync.auto_link(settings) == []                                              # idempotent
    backup = Path(orca_sync.manifest()["links"][str(m / "Kobra s1#2.json")]["backup"])
    assert (backup / "Kobra s1#2.json").read_text(encoding="utf-8") == before
    assert orca_sync.unlink() == ["Kobra s1#2"]
    restored = json.loads((m / "Kobra s1#2.json").read_text(encoding="utf-8"))
    assert restored == json.loads(before)                                                   # keys we added are gone


def test_link_refused_while_orca_runs(orca_home, monkeypatch):
    root, m, settings, cfg = orca_home
    monkeypatch.setattr(orca, "orca_running", lambda: True)
    with pytest.raises(RuntimeError):
        orca_sync.auto_link(settings)


# -- preloading OrcaSlicer.conf --------------------------------------------------------------------------------------

def test_preload_changes_only_colours_of_linked_printer(orca_home):
    root, m, settings, cfg = orca_home
    orca_sync.auto_link(settings)
    conf = root / "OrcaSlicer.conf"
    original = {"presets": {"machine": "Kobra s1#2"}, "orca_presets": [
        {"machine": "Kobra s1#2", "filament": "My PLA", "filament_01": "My PLA", "filament_02": "My PETG",
         "filament_colors": "#111111,#222222,#333333", "filament_multi_colors": "#111111,#222222,#333333"},
        {"machine": "Other", "filament": "X", "filament_colors": "#ABCDEF"}]}
    orca_sync.write_conf(original, conf)
    st = status_from("kobra_s1_acepro_pla")
    names = orca_sync.preload_colours(lambda pid: st if pid == cfg.id else None, conf)
    assert names == ["Kobra s1#2"]
    data, ok = orca_sync.read_conf(conf)
    assert ok
    e = data["orca_presets"][0]
    assert e["filament_colors"] == "#8A8D8F,#F40031,#FFFFFF"            # three filaments stay three
    assert e["filament"] == "My PLA" and e["filament_02"] == "My PETG"      # profiles kept
    assert data["orca_presets"][1] == original["orca_presets"][1]
    assert orca_sync.preload_colours(lambda pid: st, conf) == []            # already current


def test_preload_leaves_a_modified_conf_alone(orca_home):
    root, m, settings, cfg = orca_home
    orca_sync.auto_link(settings)
    conf = root / "OrcaSlicer.conf"
    conf.write_text('{"orca_presets": [{"machine": "Kobra s1#2", "filament_colors": "#111111"}]}\n# MD5 checksum 00\n',
                    encoding="utf-8")
    before = conf.read_bytes()
    assert orca_sync.preload_colours(lambda pid: status_from("kobra_s1_acepro_pla"), conf) == []
    assert conf.read_bytes() == before


def test_change_watcher(orca_home, monkeypatch):
    root, m, settings, cfg = orca_home
    orca_sync.auto_link(settings)
    conns = {cfg.id: FakeConn(status_from("kobra_s1_acepro_pla"))}
    srv = orca_sync.SyncServer(settings, FakeManager(conns), conf_path=root / "OrcaSlicer.conf")
    seen = []
    monkeypatch.setattr(orca, "orca_running", lambda: True)
    assert srv.check_changes(seen.append)[0] == [cfg.id] and seen == []          # first report: no notice
    assert srv.check_changes(seen.append)[0] == []
    state.apply(conns[cfg.id].st, "multiColorBox", {"action": "autoUpdateInfo", "data": {"multi_color_box": [
        {"id": 0, "slots": [{"index": 0, "type": "PETG", "color": [1, 2, 3], "status": 5, "edit_status": 1}]}]}})
    assert srv.check_changes(seen.append)[0] == [cfg.id] and seen == [[cfg.id]]
    calls = []
    monkeypatch.setattr(orca_sync, "preload_colours", lambda *a, **k: calls.append(1) or ["p"])
    monkeypatch.setattr(orca, "orca_running", lambda: False)                       # OrcaSlicer closed after it
    assert srv.check_changes(seen.append) == ([], ["p"]) and calls == [1]          # -> preloaded for next start
    assert srv.check_changes(seen.append) == ([], []) and calls == [1]


def test_autostart_command_and_tray_flag():
    from acbridge.core import autostart
    from acbridge.app import parse
    assert autostart.command(r"C:\Prog\AnycubicBridge.exe") == r'"C:\Prog\AnycubicBridge.exe" --tray'
    assert parse(["--tray"]).tray and not parse([]).tray
    assert not autostart.available()                       # tests run from Python, never registered from here
