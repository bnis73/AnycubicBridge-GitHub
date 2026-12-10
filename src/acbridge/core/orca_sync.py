"""Filament sync from the ACE units into OrcaSlicer, before slicing.

How OrcaSlicer does it (checked in its source, v2.4.2 and v2.5.3, src/slic3r/Utils/MoonrakerPrinterAgent.cpp):
a printer preset whose connection uses the built-in "Klipper/Moonraker printer agent" (printer_agent = moonraker)
gets the filament-sync button in Prepare > Filament ("Synchronize filament list from AMS"). The button makes the
agent fetch

    GET <print_host>/server/database/item?namespace=lane_data
    -> {"result": {"namespace": "lane_data", "value": {"lane1": {"lane": "0", "color": "#RRGGBB",
                                                                 "material": "PLA"}, ...}}}

("lane" = 0-based slot number, empty "material" = empty slot), and OrcaSlicer's own sync dialog then sets the
filament list (colour only, or colour + material preset, per Preferences > "Filament sync mode").
When connecting the agent asks GET /server/info; the Print button uploads with POST /server/files/upload.

Anycubic printers do not speak Moonraker, so Anycubic Bridge answers those few requests itself, on 127.0.0.1 only,
one port per printer, from the ACE state it reads from the printer (core/lan/state.py). Nothing is changed in
OrcaSlicer's program. Missing data is never filled in: an offline printer or an ACE that has not reported yet answers
503 (OrcaSlicer then reports the printer as not connected); an unknown colour is sent as no colour.

An upload from OrcaSlicer is never printed directly: it is saved as a new job file and opened in Set & Send, where the
user checks the mapping and confirms. Requests to start a print are answered but do nothing.

Linking = in the user's own OrcaSlicer printer presets, set print_host to the Bridge port, host_type and
printer_agent to "moonraker" (a backup of every file is kept, the original values are recorded and put back by
unlink). Only presets the user links are touched; filament and process presets are never written.

Preload = while OrcaSlicer is closed, write the current ACE colours into the per-printer filament colours OrcaSlicer
keeps in OrcaSlicer.conf (orca_presets[...].filament_colors), so the colours are there the moment OrcaSlicer opens.
Only colours of linked printers are changed, filament presets are kept; the file's MD5 line is recomputed the way
OrcaSlicer writes it (src/libslic3r/AppConfig.cpp) and a backup is kept.
"""

import email
import email.policy
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import ace, orca
from .. import __version__
from ..paths import config_dir, jobs_dir

log = logging.getLogger(__name__)

BASE_PORT = 17125
HOST = "127.0.0.1"
MANIFEST = "orca_sync.json"
AGENT = "moonraker"
LINK_KEYS = ("print_host", "host_type", "printer_agent")
MAX_UPLOAD = 2 * 1024 ** 3


# -- what OrcaSlicer receives ---------------------------------------------------------------------------------------

class NotAvailable(Exception):
    """The printer's ACE state is not known (offline, not reported yet): nothing may be sent."""


def lane_data(status):
    """lane_data for one printer status. Raises NotAvailable when the ACE state is unknown."""
    if status is None or not status.online:
        raise NotAvailable("printer offline")
    if not status.ace_reported:
        raise NotAvailable(status.ace_error or "ACE not reported yet")
    lanes = {}
    for slot in ace.all_slots(status.ace_units):
        n = ace.ams_index(slot, status.ace_units)
        lane = {"lane": str(n)}
        if not slot.empty:
            lane["material"] = slot.type or ""
            lane["color"] = slot.hex or ""          # unknown colour: no colour, never a default
            if slot.rfid and slot.sku:
                lane["sku"] = slot.sku              # extra fields are ignored by OrcaSlicer; kept for transparency
            lane["source"] = slot.source
        else:
            lane["material"] = ""
            lane["color"] = ""
        lanes["lane%d" % (n + 1)] = lane
    return lanes


def orca_view(lanes):
    """What OrcaSlicer makes of a lane_data answer, following fetch_moonraker_filament_data() and
    build_ams_payload() of v2.4.2/v2.5.3: [(slot_index, has_filament, material, RRGGBBAA)] and the AMS unit count."""
    def norm(c):
        v = (c or "").strip()
        if v[:2].lower() == "0x":
            v = v[2:]
        v = v.lstrip("#")
        v = "".join(ch for ch in v if ch in "0123456789abcdefABCDEF").upper()
        if len(v) == 6:
            v += "FF"
        return v if len(v) == 8 else "00000000"
    trays, top = [], 0
    for obj in lanes.values():
        if not isinstance(obj, dict):
            continue
        try:
            idx = int(obj.get("lane") if isinstance(obj.get("lane"), str) else "")
        except ValueError:
            continue
        if idx < 0:
            continue
        material = obj.get("material") if isinstance(obj.get("material"), str) else ""
        colour = obj.get("color") if isinstance(obj.get("color"), str) else ""
        trays.append((idx, bool(material), material, norm(colour) if material else "00000000"))
        top = max(top, idx)
    return sorted(trays), (top + 4) // 4


# -- OrcaSlicer's files ---------------------------------------------------------------------------------------------

def orca_conf_path():
    for root in orca.orca_config_dirs():
        p = root / "OrcaSlicer.conf"
        if p.is_file():
            return p
    return None


def _md5_line(text):
    return "# MD5 checksum %s\n" % hashlib.md5(text.encode("utf-8")).hexdigest().upper()


def read_conf(path=None):
    """(data, checksum_ok). OrcaSlicer reads the file in text mode, so the MD5 is over the LF text up to the last '}'."""
    path = path or orca_conf_path()
    if not path:
        return None, False
    try:
        raw = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return None, False
    end = raw.rfind("}")
    if end < 0:
        return None, False
    body = raw[: end + 1]
    tail = raw[end + 2:] if len(raw) > end + 1 else ""
    try:
        data = json.loads(body)
    except ValueError:
        return None, False
    return data, tail == _md5_line(body)


def write_conf(data, path):
    body = json.dumps(data, indent="\t", ensure_ascii=False)
    text = body + "\n" + _md5_line(body)
    tmp = path.with_name(path.name + ".acbridge.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\r\n" if os.name == "nt" else "\n") as f:
        f.write(text)
    os.replace(tmp, path)


def selected_orca_printer(path=None):
    """Name of the printer preset currently selected in OrcaSlicer (saved by OrcaSlicer whenever it changes)."""
    data, _ok = read_conf(path)
    try:
        return (data or {}).get("presets", {}).get("machine") or None
    except AttributeError:
        return None


def machine_presets():
    """[(path, data)] of the user's own OrcaSlicer printer presets."""
    out = []
    for root in orca.orca_config_dirs():
        user = root / "user"
        if not user.is_dir():
            continue
        for d in sorted(user.iterdir()):
            m = d / "machine"
            if m.is_dir():
                for p in sorted(m.glob("*.json")):
                    data = orca._load(p)
                    if isinstance(data, dict):
                        out.append((p, data))
    return out


def _host_of(value):
    v = str(value or "").strip()
    v = re.sub(r"^[a-z]+://", "", v, flags=re.I)
    v = v.split("/")[0]
    if "@" in v:
        v = v.split("@", 1)[1]
    return v.split(":")[0].lower()


def _bridge_url(port):
    return "%s:%d" % (HOST, port)


# -- the manifest: ports and links ----------------------------------------------------------------------------------

def _manifest_path():
    return config_dir() / MANIFEST


def manifest():
    data = orca._load(_manifest_path())
    if not isinstance(data, dict):
        data = {}
    data.setdefault("ports", {})          # printer id -> port
    data.setdefault("links", {})          # preset path -> {name, printer_id, port, original{key: value|None}}
    return data


def _save_manifest(data):
    orca._save(_manifest_path(), data)


def port_for(printer_id, used=None):
    """Stable local port of a printer (kept in the manifest)."""
    man = manifest()
    ports = man["ports"]
    if printer_id in ports:
        return int(ports[printer_id])
    taken = {int(p) for p in ports.values()} | set(used or ())
    port = BASE_PORT
    while port in taken:
        port += 1
    ports[printer_id] = port
    _save_manifest(man)
    return port


def link_status(settings):
    """One row per user printer preset: {path, name, host, printer_id (linked or matched by IP), linked, port}."""
    man = manifest()
    printers = {c.id: c for c in settings.printers() if not c.simulator}
    by_host = {c.host.lower(): c.id for c in printers.values()}
    rows = []
    for p, data in machine_presets():
        key = str(p)
        link = man["links"].get(key)
        host = _host_of(data.get("print_host"))
        linked = bool(link) and data.get("printer_agent") == AGENT and _host_of(data.get("print_host")) == HOST
        pid = link.get("printer_id") if link else by_host.get(host)
        if pid not in printers:
            pid = None
        rows.append({"path": p, "name": data.get("name", p.stem), "host": data.get("print_host", ""),
                     "printer_id": pid, "linked": linked, "port": link.get("port") if link else None,
                     "anycubic": orca.is_anycubic_preset(data, p.stem)})
    return rows


def link(settings, pairs, backup_root=None):
    """pairs: [(preset_path, printer_id)]. Points each preset at the printer's Bridge port. Returns linked names."""
    if orca.orca_running():
        raise RuntimeError("orca_running")
    man = manifest()
    backup = Path(backup_root or (config_dir() / "orca_backup" / datetime.now().strftime("%Y%m%d_%H%M%S")))
    done = []
    for path, pid in pairs:
        path = Path(path)
        data = orca._load(path)
        if not isinstance(data, dict) or settings.printer(pid) is None:
            continue
        port = port_for(pid)
        prev = man["links"].get(str(path))
        original = prev["original"] if prev else {k: data.get(k) for k in LINK_KEYS}
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup / path.name)
        data["print_host"] = _bridge_url(port)
        data["host_type"] = "moonraker"
        data["printer_agent"] = AGENT
        orca._save(path, data)
        man = manifest()
        man["links"][str(path)] = {"name": data.get("name", path.stem), "printer_id": pid, "port": port,
                                   "original": original, "backup": str(backup)}
        _save_manifest(man)
        done.append(data.get("name", path.stem))
    return done


def unlink(paths=None):
    """Put the original connection values back into linked presets (all when paths is None)."""
    if orca.orca_running():
        raise RuntimeError("orca_running")
    man = manifest()
    done = []
    for key in list(man["links"]):
        if paths is not None and key not in {str(Path(p)) for p in paths}:
            continue
        entry = man["links"].pop(key)
        p = Path(key)
        data = orca._load(p)
        if isinstance(data, dict):
            for k, v in entry.get("original", {}).items():
                if v is None:
                    data.pop(k, None)
                else:
                    data[k] = v
            orca._save(p, data)
            done.append(entry.get("name", p.stem))
    _save_manifest(man)
    return done


def auto_link(settings):
    """Link every user printer preset whose own print_host is the address of a printer in Anycubic Bridge."""
    pairs = [(r["path"], r["printer_id"]) for r in link_status(settings)
             if not r["linked"] and r["printer_id"] and _host_of(r["host"]) != HOST]
    return link(settings, pairs) if pairs else []


def linked_printers():
    """{preset name: printer id} of linked presets."""
    return {v.get("name"): v.get("printer_id") for v in manifest()["links"].values()}


# -- preload into OrcaSlicer.conf -----------------------------------------------------------------------------------

def preload_colours(status_for, conf=None):
    """Write the ACE colours of linked printers into OrcaSlicer's remembered filament colours. Only when OrcaSlicer
    is closed and its config checksum is valid. status_for(printer_id) -> PrinterStatus. Returns changed preset names."""
    conf = conf or orca_conf_path()
    if not conf or orca.orca_running():
        return []
    data, ok = read_conf(conf)
    if not data or not ok:
        log.info("OrcaSlicer.conf not preloaded: missing or checksum not valid")
        return []
    links = linked_printers()
    changed = []
    for entry in data.get("orca_presets") or []:
        name = entry.get("machine")
        pid = links.get(name)
        if not pid:
            continue
        try:
            lanes = lane_data(status_for(pid))
        except NotAvailable:
            continue
        colours = [c for c in (entry.get("filament_colors") or "").split(",")]
        multi = [c for c in (entry.get("filament_multi_colors") or "").split(",")]
        if not colours or colours == [""]:
            continue
        before = list(colours)
        by_index = {int(v["lane"]): v for v in lanes.values()}
        for i in range(len(colours)):
            lane = by_index.get(i)
            if lane and lane.get("material") and lane.get("color"):
                colours[i] = lane["color"]
                if i < len(multi):
                    multi[i] = lane["color"]
        if colours != before:
            entry["filament_colors"] = ",".join(colours)
            if multi and multi != [""]:
                entry["filament_multi_colors"] = ",".join(multi)
            changed.append(name)
    if changed:
        backup = config_dir() / "orca_backup" / "conf"
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(conf, backup / ("OrcaSlicer.conf.%s" % datetime.now().strftime("%Y%m%d_%H%M%S")))
        for old in sorted(backup.glob("OrcaSlicer.conf.*"))[:-5]:
            old.unlink(missing_ok=True)
        if orca.orca_running():                       # started meanwhile: leave its file alone
            return []
        write_conf(data, conf)
        log.info("ACE colours preloaded into OrcaSlicer for %s", ", ".join(changed))
    return changed


# -- the local server ---------------------------------------------------------------------------------------------

def _parse_multipart(content_type, body):
    msg = email.message_from_bytes(b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + body,
                                   policy=email.policy.HTTP)
    fields, files = {}, {}
    for part in msg.iter_parts() if msg.is_multipart() else ():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            files[name] = (filename, payload)
        elif name:
            fields[name] = payload.decode("utf-8", "replace")
    return fields, files


def _safe_name(name):
    name = Path(str(name).replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "orca_job.gcode"
    if name.lower().endswith(".gcode.3mf"):
        return name
    return name if name.lower().endswith(".gcode") else name + ".gcode"


class SyncServer:
    """One small HTTP server per printer on 127.0.0.1, answering the requests OrcaSlicer's Moonraker agent makes."""

    def __init__(self, settings, manager, on_upload=None, conf_path=None):
        self.settings = settings
        self.manager = manager
        self.on_upload = on_upload
        self.conf_path = conf_path
        self.servers = {}                     # printer id -> (server, thread)
        self.requests = []                    # (time, port, path, printer id, status) for the log / tests
        self._lock = threading.Lock()
        self._seen = {}                       # printer id -> last lane_data signature
        self._orca_open = False               # OrcaSlicer running at the last check
        self._stop = threading.Event()

    # which printer answers -------------------------------------------------------------------------------------
    def printer_for(self, port, user_agent=""):
        """The printer whose data a request on `port` gets: the port's own printer. OrcaSlicer before 2.5 keeps
        talking to the port of the first Moonraker preset it connected to when the user switches to another one
        (fixed in 2.5, OrcaSlicer issue #12506), so for those versions the printer selected in OrcaSlicer
        (OrcaSlicer.conf, saved on every change) decides when it is a linked preset."""
        if old_orca(user_agent):
            sel = selected_orca_printer(self.conf_path)
            pid = linked_printers().get(sel) if sel else None
            if pid and self.settings.printer(pid):
                return pid
        for p, (srv, _t) in self.servers.items():
            if srv.server_address[1] == port:
                return p
        return None

    def status(self, pid):
        conn = self.manager.get(pid) if pid else None
        return conn.snapshot() if conn else None

    # lifecycle --------------------------------------------------------------------------------------------------
    def start(self):
        for cfg in self.settings.printers():
            if cfg.simulator or cfg.id in self.servers:
                continue
            self._serve(cfg.id, port_for(cfg.id))
        return {pid: srv.server_address[1] for pid, (srv, _t) in self.servers.items()}

    def _serve(self, pid, port):
        owner = self

        class Handler(_Handler):
            sync = owner
        try:
            srv = ThreadingHTTPServer((HOST, port), Handler)
        except OSError as e:
            log.warning("OrcaSlicer sync port %d for printer %s not available: %s", port, pid, e)
            return None
        srv.daemon_threads = True
        t = threading.Thread(target=srv.serve_forever, name="orca-sync-%d" % port, daemon=True)
        t.start()
        self.servers[pid] = (srv, t)
        log.info("OrcaSlicer filament sync for printer %s on http://%s:%d", pid, HOST, port)
        return port

    # keeping OrcaSlicer current --------------------------------------------------------------------------------
    def check_changes(self, on_change_while_open=None, preload=True):
        """Compare the ACE state of linked printers with the last check. Changed while OrcaSlicer is closed: preload
        the colours into its config. Changed while it is open: call on_change_while_open(printer ids), since OrcaSlicer
        only fetches when its sync button is pressed. Returns (changed ids, preloaded preset names)."""
        changed = []
        for pid in set(linked_printers().values()):
            try:
                sig = json.dumps(lane_data(self.status(pid)), sort_keys=True)
            except NotAvailable:
                sig = None
            old = self._seen.get(pid, "unset")
            self._seen[pid] = sig
            if sig is not None and sig != old:
                changed.append((pid, old != "unset" and old is not None))
        running = orca.orca_running()
        just_closed, self._orca_open = self._orca_open and not running, running
        if not changed and not just_closed:
            return [], []
        preloaded = []
        if running:
            real = [pid for pid, was_known in changed if was_known]
            if real and on_change_while_open:
                on_change_while_open(real)
        elif preload:
            # also right after OrcaSlicer closed: it saved its own config on exit, so the next start gets the
            # colours as they are now even if the ACE changed while it was open
            preloaded = preload_colours(self.status, self.conf_path)
        return [pid for pid, _k in changed], preloaded

    def watch(self, interval=5.0, on_change_while_open=None):
        def loop():
            while not self._stop.wait(interval):
                try:
                    self.check_changes(on_change_while_open, self.settings.get("orca_preload", True))
                except Exception:  # noqa: BLE001 - never let the watcher die
                    log.exception("OrcaSlicer sync check failed")
        self._stop.clear()
        threading.Thread(target=loop, name="orca-sync-watch", daemon=True).start()

    def stop(self):
        self._stop.set()
        for srv, _t in self.servers.values():
            srv.shutdown()
            srv.server_close()
        self.servers = {}

    def note(self, port, path, pid, code):
        with self._lock:
            self.requests.append((time.time(), port, path, pid, code))
            del self.requests[:-200]


def old_orca(user_agent):
    """True for OrcaSlicer older than 2.5 (User-Agent "OrcaSlicer/2.4.2"); unknown clients count as old."""
    m = re.search(r"OrcaSlicer/(\d+)\.(\d+)", user_agent or "")
    return not m or (int(m.group(1)), int(m.group(2))) < (2, 5)


class _Handler(BaseHTTPRequestHandler):
    sync = None
    server_version = "AnycubicBridge/" + __version__

    def log_message(self, fmt, *args):
        log.debug("orca-sync: " + fmt, *args)

    def _json(self, code, obj, pid=None):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.sync.note(self.server.server_address[1], self.path, pid, code)

    def _page(self, cfg, st, pid):
        """OrcaSlicer's Device tab shows the print host's web page: a read-only view of the printer's ACE slots."""
        from html import escape
        rows = []
        try:
            lanes = lane_data(st)
            for lane in sorted(lanes.values(), key=lambda v: int(v["lane"])):
                colour = lane.get("color") or ""
                swatch = ('<span style="display:inline-block;width:18px;height:18px;border-radius:9px;'
                          'border:1px solid #888;background:%s"></span>' % escape(colour)) if colour else "?"
                rows.append("<tr><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    int(lane["lane"]) + 1, swatch, escape(colour or ("–" if not lane.get("material") else "?")),
                    escape(lane.get("material") or "empty"),
                    escape(" ".join(x for x in (lane.get("source", ""), lane.get("sku", "")) if x))))
            body = ("<table><tr><th>#</th><th></th><th>HEX</th><th>Material</th><th>Source</th></tr>%s</table>"
                    % "".join(rows))
        except NotAvailable as e:
            body = "<p>ACE status unknown: %s</p>" % escape(str(e))
        html = ("<!DOCTYPE html><html><head><meta charset='utf-8'><meta http-equiv='refresh' content='10'>"
                "<title>Anycubic Bridge</title><style>body{font-family:Segoe UI,sans-serif;margin:24px;color:#222}"
                "td,th{padding:6px 14px;text-align:left;border-bottom:1px solid #ddd}</style></head><body>"
                "<h2>%s</h2><p>Anycubic Bridge %s &middot; ACE &rarr; OrcaSlicer. A job sent from OrcaSlicer opens in "
                "Anycubic Bridge's Set &amp; Send and is only printed after you confirm it there.</p>%s"
                "</body></html>") % (escape(cfg.name or cfg.host), __version__, body)
        data = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        self.sync.note(self.server.server_address[1], self.path, pid, 200)

    def _error(self, code, message, pid=None):
        self._json(code, {"error": {"code": code, "message": message}}, pid)

    def do_GET(self):
        url = urlparse(self.path)
        pid = self.sync.printer_for(self.server.server_address[1], self.headers.get("User-Agent", ""))
        cfg = self.sync.settings.printer(pid) if pid else None
        if cfg is None:
            return self._error(404, "no printer")
        st = self.sync.status(pid)
        if url.path in ("/", "/index.html"):
            return self._page(cfg, st, pid)
        if url.path == "/server/info":
            online = bool(st and st.online)
            return self._json(200, {"result": {
                "klippy_connected": online, "klippy_state": "ready" if online else "disconnected",
                "machine_name": cfg.name, "hostname": cfg.name,
                "moonraker_version": "AnycubicBridge-%s" % __version__, "components": [], "warnings": []}}, pid)
        if url.path == "/server/database/item":
            ns = parse_qs(url.query).get("namespace", [""])[0]
            if ns != "lane_data":
                return self._error(404, "namespace %s not found" % ns, pid)
            try:
                lanes = lane_data(st)
            except NotAvailable as e:
                return self._error(503, str(e), pid)
            return self._json(200, {"result": {"namespace": "lane_data", "key": None, "value": lanes}}, pid)
        if url.path == "/printer/objects/list":
            return self._json(200, {"result": {"objects": []}}, pid)
        if url.path == "/printer/objects/query":
            return self._json(200, {"result": {"eventtime": time.time(), "status": {}}}, pid)
        if url.path == "/server/files/directory":
            usage = shutil.disk_usage(jobs_dir())        # jobs from OrcaSlicer are saved here, not on the printer
            return self._json(200, {"result": {"dirs": [], "files": [], "root_info": {"name": "gcodes",
                                                                                   "permissions": "rw"},
                                               "disk_usage": {"total": usage.total, "used": usage.used,
                                                              "free": usage.free}}}, pid)
        if url.path == "/server/files/roots":
            return self._json(200, {"result": [{"name": "gcodes", "path": "", "permissions": "rw"}]}, pid)
        return self._error(404, "not supported by Anycubic Bridge", pid)

    def do_POST(self):
        url = urlparse(self.path)
        pid = self.sync.printer_for(self.server.server_address[1], self.headers.get("User-Agent", ""))
        if url.path == "/server/files/upload":
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_UPLOAD:
                return self._error(413 if length else 411, "bad length", pid)
            body = self.rfile.read(length)
            fields, files = _parse_multipart(self.headers.get("Content-Type", ""), body)
            if "file" not in files:
                return self._error(400, "no file", pid)
            filename, data = files["file"]
            name = _safe_name(filename)
            dest = jobs_dir() / ("orca_%s" % datetime.now().strftime("%Y%m%d_%H%M%S_%f")) / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            log.info("job received from OrcaSlicer (%d bytes) for printer %s: %s", len(data), pid, dest)
            if self.sync.on_upload:
                self.sync.on_upload(str(dest), pid)
            return self._json(201, {"result": {"item": {"path": name, "root": fields.get("root", "gcodes")},
                                               "print_started": False, "action": "create_file"}}, pid)
        if url.path in ("/printer/print/start", "/printer/gcode/script"):
            # Never starts anything: the job waits in Set & Send for the user's confirmation.
            log.info("OrcaSlicer asked to start a print (%s): ignored, the job waits in Set & Send", url.path)
            return self._json(200, {"result": "ok"}, pid)
        return self._error(404, "not supported by Anycubic Bridge", pid)
