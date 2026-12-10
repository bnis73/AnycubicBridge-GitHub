import json

from acbridge.core import orca
from acbridge.core.materials import MaterialStore, check_temperature
from acbridge.core.settings import PrinterConfig, Settings


def test_settings_round_trip(tmp_path):
    s = Settings(tmp_path / "s.json")
    cfg = PrinterConfig(name="S1", host="192.168.1.20", model_id="20025")
    s.upsert_printer(cfg)
    s.remember(cfg.id, {"options": {"auto_leveling": False}})
    s2 = Settings(tmp_path / "s.json")
    assert s2.printer(cfg.id).host == "192.168.1.20"
    assert s2.last_for(cfg.id)["options"] == {"auto_leveling": False}
    assert "password" not in (tmp_path / "s.json").read_text()


def test_materials_defaults_and_per_printer(tmp_path):
    store = MaterialStore(tmp_path / "m.json")
    names = {m.type for m in store.items}
    assert {"PLA", "PETG", "ABS", "ASA", "TPU"} <= names
    m = store.best_for("PETG")
    assert m and m.type == "PETG"
    m.per_printer = {"20029": {"nozzle_first": 250}}
    assert m.for_printer("20029").nozzle_first == 250 and m.for_printer("20025").nozzle_first == m.nozzle_first
    assert check_temperature(500, (190, 230)) != "ok" and check_temperature(210, (190, 230)) == "ok"


def _orca_home(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    d = tmp_path / "OrcaSlicer" / "user" / "default" / "process"
    d.mkdir(parents=True)
    (d / "Kobra.json").write_text(json.dumps({"name": "0.20mm Kobra S1", "inherits": "0.20mm Standard @Anycubic Kobra S1",
                                              "post_process": ["python other.py"]}), encoding="utf-8")
    (d / "Other.json").write_text(json.dumps({"name": "Voron", "inherits": "0.2 @Voron"}), encoding="utf-8")
    return d


def test_orca_install_and_uninstall(tmp_path, monkeypatch):
    d = _orca_home(tmp_path, monkeypatch)
    r = orca.install(command=r'"C:\Program Files\AnycubicBridge\AnycubicBridge.exe" --orca-hook')
    assert len(r["patched"]) == 1
    kobra = json.loads((d / "Kobra.json").read_text(encoding="utf-8"))
    assert kobra["post_process"][0] == "python other.py" and orca.is_hook_line(kobra["post_process"][1])
    assert "post_process" not in json.loads((d / "Other.json").read_text(encoding="utf-8"))
    assert orca.install(command=kobra["post_process"][1])["patched"] == []      # idempotent
    orca.uninstall()
    kobra = json.loads((d / "Kobra.json").read_text(encoding="utf-8"))
    assert kobra["post_process"] == ["python other.py"]


def test_take_job_copies_and_leaves_source(tmp_path, monkeypatch, gcode):
    monkeypatch.setenv("SLIC3R_PP_OUTPUT_NAME", str(tmp_path / "Benchy_PLA.gcode"))
    before = gcode.read_bytes()
    job = orca.take_job(gcode, tmp_path / "jobs")
    assert job.exists() and job.read_bytes() == before and gcode.read_bytes() == before
    assert "Benchy_PLA" in job.name
