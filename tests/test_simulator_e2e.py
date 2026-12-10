"""Full path against the local simulator: handshake, TLS MQTT, status, ACE, upload, start, pause/resume/stop.
This proves the program's own logic end to end. It says nothing about a physical printer."""
import time

import pytest

from acbridge.core import ace, jobs, printers
from acbridge.core.gcode import metadata, modify
from acbridge.core.manager import PrinterManager
from acbridge.core.settings import PrinterConfig, Settings
from acbridge.simulator.printer import SimPrinter


def wait(cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def sim_conn(tmp_path):
    sim = SimPrinter("20025", ace_units=1, speed=400)
    settings = Settings(tmp_path / "s.json")
    mgr = PrinterManager(settings)
    cfg = PrinterConfig(name=sim.name, host="127.0.0.1", info_port=sim.http_port, mqtt_port=sim.mqtt_port,
                        use_tls=True, model_id="20025", serial=sim.serial, simulator=True)
    conn = mgr.add_printer(cfg)
    assert wait(lambda: conn.status.online and conn.status.state == "idle" and conn.status.ace_units), conn.error
    yield sim, conn
    mgr.shutdown()
    sim.close()


def test_send_print_and_control(sim_conn, gcode_factory):
    sim, conn = sim_conn
    st = conn.snapshot()
    assert st.firmware and st.features.get("auto_leveling_support")
    g = gcode_factory(printer="Anycubic Kobra S1")
    original = g.read_bytes()
    info = metadata.read(g)
    mapping = ace.suggest(info.used_filaments, st.ace_units)
    req = jobs.SendRequest(info=info, printer_id=conn.cfg.id, model=printers.get("20025"), mapping=mapping,
                           options={"auto_leveling": False, "timelapse": False},
                           mods=modify.Modifications(nozzle_first={0: 222, 1: 225}, nozzle_other={0: 210, 1: 215}))
    assert not ace.has_errors(jobs.check(req, st, st.ace_units))
    res = jobs.prepare_copy(req)
    jobs.send(conn, req, res)
    assert g.read_bytes() == original
    assert sim.last_start["ams_settings"]["use_ams"] is True
    assert sim.last_start["task_settings"]["auto_leveling"] in (0, False)
    uploaded = sim.files[sim.last_start["filename"]]
    assert b"extruderTemp=222" in open(uploaded, "rb").read()
    assert wait(lambda: conn.status.state == "printing" and conn.status.raw_state == "printing")
    conn.pause()
    assert wait(lambda: conn.status.state == "paused")
    conn.resume()
    assert wait(lambda: conn.status.state == "printing")
    conn.stop_print()
    assert wait(lambda: conn.status.state == "cancelled")


def test_printer_refuses_external_spool_for_ams_less_mapping(sim_conn, gcode_factory):
    """A missing slot must be caught before sending, never left to the printer."""
    sim, conn = sim_conn
    info = metadata.read(gcode_factory())
    st = conn.snapshot()
    req = jobs.SendRequest(info=info, printer_id=conn.cfg.id, model=printers.get("20025"), mapping={0: "0:0"},
                           options={}, mods=modify.Modifications())
    assert "unmapped" in {i.code for i in jobs.check(req, st, st.ace_units) if i.level == "error"}


def test_busy_printer_is_refused(sim_conn, gcode_factory):
    sim, conn = sim_conn
    info = metadata.read(gcode_factory())
    st = conn.snapshot()
    st.state = "printing"
    req = jobs.SendRequest(info=info, printer_id=conn.cfg.id, model=printers.get("20025"),
                           mapping=ace.suggest(info.used_filaments, st.ace_units), options={}, mods=modify.Modifications())
    assert "printer_busy" in {i.code for i in jobs.check(req, st, st.ace_units)}
