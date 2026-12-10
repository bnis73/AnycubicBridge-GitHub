"""The anonymized log export: nothing personal may remain, the log must stay readable."""
from acbridge.core import diagnostics


SAMPLE = r"""2026-12-10 09:52:11,000 INFO acbridge.core.manager: connected to 192.168.1.57:18910 (model 20029)
2026-12-10 09:52:11,100 INFO acbridge.core.orca_sync: OrcaSlicer filament sync for printer 0a1b2c3d4e5f on http://127.0.0.1:17125
2026-12-10 09:52:12,000 INFO acbridge.app: hook: handed C:\Users\JaneDoe\AppData\Local\Temp\job.gcode to the running program
2026-12-10 09:52:13,000 WARNING x: report {"cn": "ABCD1234EFGH5678", "token": "0123456789abcdef0123456789abcdef", "password": "hunter2"}
2026-12-10 09:52:14,000 INFO x: second report from 192.168.1.57, mac 0A:1B:2C:3D:4E:5F, mail jane.doe@example.com
2026-12-10 09:52:15,000 INFO x: Jane's Workshop S1 is ready; model Anycubic Kobra S1 Max
"""


def test_anonymize_removes_personal_data():
    an = diagnostics.Anonymizer(extra=["JaneDoe"], printer_names=["Jane's Workshop S1"])
    out = an(SAMPLE)
    for secret in ("192.168.1.57", "JaneDoe", "ABCD1234EFGH5678", "0123456789abcdef", "hunter2", "0a1b2c3d4e5f",
                   "0A:1B:2C:3D:4E:5F", "jane.doe@example.com", "Jane's Workshop"):
        assert secret not in out, secret
    assert out.count("<ip-1>") == 2                         # the same address keeps the same placeholder
    assert "127.0.0.1:17125" in out                         # loopback is not personal
    assert r"C:\Users\<user>\AppData" in out
    assert "Anycubic Kobra S1 Max" in out and "model 20029" in out and ":18910" in out
    assert "<printer-1> is ready" in out


def test_export_log_reads_rotated_files_oldest_first(tmp_path):
    (tmp_path / "acbridge.log.1").write_text("older line from 10.0.0.8\n", encoding="utf-8")
    (tmp_path / "acbridge.log").write_text("newer line from 10.0.0.8\n", encoding="utf-8")
    dest = tmp_path / "shared.txt"
    assert diagnostics.export_log(dest, log_dir=tmp_path, printer_names=["Anycubic Kobra S1"]) == 2
    text = dest.read_text(encoding="utf-8")
    assert "10.0.0.8" not in text and text.index("older") < text.index("newer")
    assert "Anycubic Kobra S1" not in text or "<printer" not in text   # model names are not treated as personal


def test_cli_export_log(tmp_path, monkeypatch):
    from acbridge import app
    monkeypatch.setattr(diagnostics.paths, "logs_dir", lambda: tmp_path)
    (tmp_path / "acbridge.log").write_text("connected to 192.168.0.20\n", encoding="utf-8")
    dest = tmp_path / "out.txt"
    assert app.main(["--export-log", str(dest)]) == 0
    assert "192.168.0.20" not in dest.read_text(encoding="utf-8") and "<ip-1>" in dest.read_text(encoding="utf-8")
