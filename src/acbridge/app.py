"""Entry point: command-line modes, single instance, and the GUI context."""

import argparse
import json
import logging
import logging.handlers
import os
import subprocess
import sys
from pathlib import Path

from . import APP_ID, APP_NAME, __version__, paths
from .core import orca

log = logging.getLogger("acbridge")
SERVER_NAME = APP_ID + "-" + (os.environ.get("USERNAME") or os.environ.get("USER") or "user")


def setup_logging(verbose=False):
    d = paths.logs_dir()
    d.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(d / "acbridge.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    if verbose:
        root.addHandler(logging.StreamHandler())


def parse(argv):
    p = argparse.ArgumentParser(prog="AnycubicBridge", description="%s %s" % (APP_NAME, __version__))
    p.add_argument("gcode", nargs="?", help="G-code file to open in Set & Send")
    p.add_argument(orca.HOOK_FLAG, dest="hook", action="store_true",
                   help="OrcaSlicer post-processing mode: the G-code path follows")
    p.add_argument("--open-job", dest="open_job", help="open this G-code in Set & Send (internal)")
    p.add_argument("--simulator", action="store_true", help="start three local printer simulators (for trying the app)")
    p.add_argument("--orca-install", action="store_true", help="add the post-processing hook to OrcaSlicer and exit")
    p.add_argument("--orca-uninstall", action="store_true", help="remove the post-processing hook and exit")
    p.add_argument("--export-log", dest="export_log", metavar="FILE",
                   help="write an anonymized copy of the log to FILE (for bug reports) and exit")
    p.add_argument("--selftest", action="store_true", help="check the installation without a printer and exit")
    p.add_argument("--tray", action="store_true", help="start in the system tray without showing the window")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    args, rest = p.parse_known_args(argv)
    if args.hook and not args.gcode and rest:
        args.gcode = rest[-1]
    return args


# -- OrcaSlicer hook --------------------------------------------------------------------------------------------

def run_hook(gcode):
    """Called by OrcaSlicer after slicing. Must return quickly and never change Orca's file.
    Copies the job and hands it to the running GUI, or starts the GUI with it."""
    if not gcode or not Path(gcode).is_file():
        print("AnycubicBridge: no G-code file given", file=sys.stderr)
        return 0                           # never make the export fail
    from .core.settings import Settings
    try:
        if not Settings().get("open_on_export", True):
            return 0
        job = orca.take_job(gcode, paths.jobs_dir())
    except Exception as e:  # noqa: BLE001 - Orca must finish its export whatever happens here
        log.exception("hook")
        print("AnycubicBridge: %s" % e, file=sys.stderr)
        return 0
    if send_to_running(["open", str(job)]):
        log.info("hook: handed %s to the running program", job)
        return 0
    log.info("hook: starting the program with %s", job)
    spawn_gui(["--open-job", str(job)])
    return 0


def send_to_running(message, timeout_ms=1500):
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtNetwork import QLocalSocket
    _app = QCoreApplication.instance() or QCoreApplication([])
    s = QLocalSocket()
    s.connectToServer(SERVER_NAME)
    if not s.waitForConnected(timeout_ms):
        return False
    s.write(json.dumps(message).encode("utf-8") + b"\n")
    s.flush()
    s.waitForBytesWritten(timeout_ms)
    s.disconnectFromServer()
    return True


def spawn_gui(extra):
    if getattr(sys, "frozen", False):
        cmd = [sys.executable] + extra
    else:
        py = Path(sys.executable)
        pyw = py.with_name("pythonw.exe")
        cmd = [str(pyw if pyw.exists() else py), "-m", "acbridge"] + extra
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    env = dict(os.environ)
    if not getattr(sys, "frozen", False):
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1]) + os.pathsep + env.get("PYTHONPATH", "")
    subprocess.Popen(cmd, creationflags=flags, close_fds=True, env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# -- non-GUI modes ----------------------------------------------------------------------------------------------

def cli_orca(install):
    if install:
        if orca.orca_running():
            print("OrcaSlicer is running: its presets will be updated, but restart OrcaSlicer to load them.")
        r = orca.install()
        print("patched %d process presets" % len(r["patched"]))
        from .core import orca_sync
        from .core.settings import Settings
        try:
            linked = orca_sync.auto_link(Settings())
            print("filament sync linked for: %s" % (", ".join(linked) or "no new printer profiles"))
        except RuntimeError:
            print("OrcaSlicer is running: printer profiles not linked for filament sync (use Anycubic Bridge > OrcaSlicer).")
        if not orca.scan():
            print("No OrcaSlicer user process presets found. Open the app's settings to create one, "
                  "or add this line under Others > Post-processing scripts:\n  " + orca.hook_command())
    else:
        r = orca.uninstall()
        print("removed the hook from %d presets, deleted %d files" % (len(r["removed"]), len(r["deleted"])))
        from .core import orca_sync
        try:
            print("filament sync removed from: %s" % (", ".join(orca_sync.unlink()) or "none"))
        except RuntimeError:
            print("OrcaSlicer is running: close it and run this again to restore the printer profiles.")
            return 1
    return 0


def selftest():
    """Checks that need no printer: data files, G-code reading and the modify/verify round trip, crypto, Qt."""
    import tempfile
    from .core import printers, materials
    from .core.gcode import metadata, modify
    from .core.lan import handshake
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("OK   " if cond else "FAIL ") + name)
        ok = ok and bool(cond)
    check("printer models", set(printers.models()) >= {"20025", "20029"})
    check("material defaults", len(materials.MaterialStore(path=Path(tempfile.mkdtemp()) / "m.json").items) >= 7)
    tok = "0123456789abcdef0123456789abcdef"
    enc = handshake.encrypt(tok, "iv0123456789abcd", json.dumps({"a": 1}).encode())
    check("AES round trip", json.loads(handshake.decrypt(tok, "iv0123456789abcd", enc))["a"] == 1)
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "t.gcode"
        src.write_text("; HEADER_BLOCK_START\n; HEADER_BLOCK_END\nM140 S60\nM104 S210\nG9111 bedTemp=60 extruderTemp=210\n"
                       ";LAYER_CHANGE\n;Z:0.2\nM104 S210\nG1 X10 E1\n;LAYER_CHANGE\n;Z:0.4\nG1 X20 E1\n"
                       "; filament_type = PLA\n; nozzle_temperature = 210\n; nozzle_temperature_initial_layer = 210\n"
                       "; hot_plate_temp = 60\n; hot_plate_temp_initial_layer = 60\n; curr_bed_type = High Temp Plate\n",
                       encoding="utf-8")
        before = src.read_bytes()
        info = metadata.read(src)
        mods = modify.Modifications(nozzle_first={0: 220}, nozzle_other={0: 215})
        out = Path(d) / "out.gcode"
        modify.write_copy(info, mods, out)
        check("original untouched", src.read_bytes() == before)
        check("copy verified", not modify.verify_copy(out, {"nozzle_max": 300, "bed_max": 110, "chamber_max": 0}))
        check("temperature applied", b"S220" in out.read_bytes())
    try:
        from PySide6.QtWidgets import QApplication  # noqa: F401
        check("Qt available", True)
    except Exception:  # noqa: BLE001
        check("Qt available", False)
    print("self-test %s" % ("passed" if ok else "FAILED"))
    return 0 if ok else 1


# -- GUI ----------------------------------------------------------------------------------------------------------

class Context:
    """What the windows share: settings, materials, printer connections, simulators."""

    def __init__(self):
        from .core.settings import Settings
        from .core.materials import MaterialStore
        from .core.manager import PrinterManager
        self.settings = Settings()
        self.materials = MaterialStore()
        self.manager = PrinterManager(self.settings, on_change=self._changed)
        self.window = None
        self.sims = []
        self.sync = None

    def start_sync(self):
        """The local service OrcaSlicer fetches the ACE filaments from (core/orca_sync.py)."""
        if not self.settings.get("orca_sync", True):
            return
        from .core.orca_sync import SyncServer
        self.sync = SyncServer(self.settings, self.manager, on_upload=self._orca_upload)
        self.sync.start()
        self.sync.watch(on_change_while_open=self._ace_changed_while_orca_open)

    def _orca_upload(self, path, pid):
        if self.window is not None:
            self.window.job_from_orca.emit(path, pid or "")

    def _ace_changed_while_orca_open(self, pids):
        if self.window is not None:
            self.window.ace_changed_for_orca.emit(list(pids))

    def _changed(self, pid):
        if self.window is not None:
            self.window.notify_change(pid)

    def watch_completion(self, pid, name, comp):
        if self.window is not None:
            self.window.watch_completion(pid, name, comp)

    def start_simulators(self):
        """Three local simulated printers. They are labelled SIMULATOR everywhere and are removed on exit."""
        if self.sims:
            return False
        from .simulator.printer import SimPrinter
        from .core.settings import PrinterConfig
        specs = [("20025", 1), ("20029", 2), ("20025", 0)]
        for model, units in specs:
            sim = SimPrinter(model, ace_units=units, speed=30)
            if units == 0:
                sim.name += " (no ACE)"
            self.sims.append(sim)
            cfg = PrinterConfig(name=sim.name, host="127.0.0.1", info_port=sim.http_port, mqtt_port=sim.mqtt_port,
                                use_tls=True, model_id=model, serial=sim.serial, simulator=True)
            self.manager.add_printer(cfg)
        return True

    def shutdown(self):
        if self.sync:
            self.sync.stop()
        self.manager.shutdown()
        for sim in self.sims:
            for cfg in [c for c in self.settings.printers() if c.simulator and c.serial == sim.serial]:
                self.settings.remove_printer(cfg.id)
            sim.close()
        self.sims = []


def _clean_stale_simulators(settings):
    # simulators live only as long as the app; ports change every start
    for cfg in [c for c in settings.printers() if c.simulator]:
        settings.remove_printer(cfg.id)


def run_gui(args):
    from PySide6.QtCore import Qt
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication
    from . import i18n
    from .ui import theme
    from .ui.main_window import MainWindow, app_icon

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ID)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)

    job = args.open_job or args.gcode
    if send_to_running(["open", str(Path(job).resolve())] if job else ["show"], 800):
        return 0                                       # another instance has it now

    ctx = Context()
    _clean_stale_simulators(ctx.settings)
    theme.apply(app, ctx.settings.get("theme", "system"))
    win = MainWindow(ctx)
    ctx.window = win
    ctx.manager.start()
    ctx.start_sync()
    if args.simulator:
        ctx.start_simulators()
        win.rebuild()

    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(SERVER_NAME)

    def incoming():
        sock = server.nextPendingConnection()

        def read():
            while sock.canReadLine():
                try:
                    msg = json.loads(bytes(sock.readLine()).decode("utf-8"))
                except ValueError:
                    continue
                if msg and msg[0] == "open" and len(msg) > 1 and Path(msg[1]).is_file():
                    log.info("job received from another process: %s", msg[1])
                    win.open_job(msg[1])
                    win.notify(i18n.tr("job_received", name=Path(msg[1]).name))
                elif msg and msg[0] == "show":
                    win.bring_to_front()
        sock.readyRead.connect(read)
        sock.disconnected.connect(sock.deleteLater)
        if sock.state() == QLocalSocket.ConnectedState:
            read()
    server.newConnection.connect(incoming)

    if not (args.tray and win.tray):
        win.show()
    if job and Path(job).is_file():
        win.open_job(str(job))
    code = app.exec()
    ctx.shutdown()
    return code


def _console_streams():
    """The installed EXE is a windowed program: without a console sys.stdout is None. For the command-line modes,
    write to the console of the shell that started us, else nowhere."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    if sys.platform == "win32":
        try:
            import ctypes
            import msvcrt
            k32 = ctypes.windll.kernel32
            k32.GetStdHandle.restype = ctypes.c_void_p
            h = k32.GetStdHandle(-11)                       # STD_OUTPUT_HANDLE inherited from a pipe or file
            if h not in (None, 0, ctypes.c_void_p(-1).value) and k32.GetFileType(ctypes.c_void_p(h)) in (1, 3):
                stream = open(msvcrt.open_osfhandle(h, os.O_WRONLY), "w", encoding="utf-8", errors="replace",
                              buffering=1)
            elif k32.AttachConsole(-1):
                stream = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        except (OSError, AttributeError):
            stream = None
    stream = stream or open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or stream
    sys.stderr = sys.stderr or stream


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        _console_streams()
    args = parse(argv)
    setup_logging(args.verbose)
    if args.hook:
        return run_hook(args.gcode)
    if args.orca_install or args.orca_uninstall:
        return cli_orca(args.orca_install)
    if args.export_log:
        from .core import diagnostics
        from .core.settings import Settings
        n = diagnostics.export_log(args.export_log, printer_names=[p.name for p in Settings().printers()])
        print("anonymized log written (%d lines): %s" % (n, args.export_log))
        return 0
    if args.selftest:
        return selftest()
    return run_gui(args)
