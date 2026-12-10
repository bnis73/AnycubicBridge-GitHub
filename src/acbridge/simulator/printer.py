"""A simulated Anycubic printer in LAN mode (HTTP /info, /ctrl, upload; MQTT reports and commands).

Everything a simulated printer says is labelled: its name starts with "SIMULATOR" and its serial with "SIM-".
It never talks to a real printer. Message shapes follow the captures documented in docs/Verificerede_funktioner.md.
"""

import base64
import json
import secrets
import ssl
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from ..core.gcode import metadata
from ..core.lan import handshake
from .broker import Broker

MODELS = {"20025": "Anycubic Kobra S1", "20029": "Anycubic Kobra S1 Max"}
DEFAULT_SLOTS = [("PLA", [255, 255, 255]), ("PLA", [20, 20, 20]), ("PLA", [220, 30, 40]), ("PETG", [0, 110, 200]),
                 ("PLA", [250, 200, 0]), ("PETG", [40, 160, 60]), ("PLA", [160, 90, 40]), ("PLA", [240, 140, 170])]


def self_signed(tmpdir):
    """A throwaway server certificate for the simulator's TLS broker."""
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AnycubicBridge-Simulator")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365)).sign(key, hashes.SHA256()))
    c, k = Path(tmpdir) / "sim_cert.pem", Path(tmpdir) / "sim_key.pem"
    c.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    k.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                    serialization.NoEncryption()))
    return c, k


class SimPrinter:
    def __init__(self, model_id="20025", name=None, ace_units=1, host="127.0.0.1", http_port=0, mqtt_port=0,
                 tls=True, speed=20.0, features=None, firmware="SIM-2.7.0.0", slot_types=None):
        """speed: simulated seconds per real second for the print itself (preparation is faster)."""
        self.model_id = model_id
        self.model_name = MODELS.get(model_id, "Anycubic Kobra")
        self.name = name or "SIMULATOR %s" % self.model_name.replace("Anycubic ", "")
        self.serial = "SIM-" + secrets.token_hex(4).upper()
        self.token = secrets.token_hex(16)
        self.device_id = secrets.token_hex(16)
        self.username, self.password = "sim_" + secrets.token_hex(3), secrets.token_hex(8)
        self.host, self.speed, self.firmware = host, speed, firmware
        self.upload_session = secrets.token_hex(8)
        self.files = {}
        self.dir = Path(tempfile.mkdtemp(prefix="acbridge_sim_"))
        self.features = features or {"auto_leveling_support": True, "flow_calibration_support": True,
                                     "vibration_compensation_support": True, "camera_timelapse_support": True,
                                     "drying_first_support": True, "gcode_3mf_support": True}
        self.lock = threading.RLock()
        self.state = "free"
        self.project = None
        self.temp = {"curr_nozzle_temp": 26, "target_nozzle_temp": 0, "curr_hotbed_temp": 25, "target_hotbed_temp": 0,
                     "curr_chamber_temp": 24 if model_id == "20029" else 0, "target_chamber_temp": 0}
        self.fan = {"fan_speed_pct": 0, "aux_fan_speed_pct": 0, "box_fan_level": 0}
        self.speed_mode = 2
        self.light = 1
        self.boxes = []
        slot_types = slot_types or DEFAULT_SLOTS
        for u in range(ace_units):
            slots = []
            for i in range(4):
                t, c = slot_types[(u * 4 + i) % len(slot_types)]
                # Same fields as the real printers (tests/fixtures/ace_real_captures.json): slot 1 an RFID roll with
                # a SKU and a percentage, the rest set by hand (no SKU, consumables_percent 0 = unknown).
                rfid = i == 1
                slots.append({"index": i, "type": t, "color": c, "status": 5, "sku": "SIM-%s" % t if rfid else "",
                              "edit_status": 0 if rfid else 1, "color_group": [list(c) + [255]], "icon_type": 0,
                              "consumables_percent": 80 if rfid else 0})
            model = 40002 if model_id == "20029" else 40001
            self.boxes.append({"id": u, "model_id": model, "status": 1, "auto_feed": 1, "loaded_slot": -1,
                               "temp": 28, "humidity": 30 if model == 40002 else 0,
                               "drying_status": {"status": 0, "target_temp": 0, "duration": 0, "remain_time": 0},
                               "slots": slots})
        self.log = []          # [(time, topic, payload)] of every command received (tests read it)
        self.last_start = None
        self._stop = threading.Event()
        ctx = None
        if tls:
            c, k = self_signed(self.dir)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(str(c), str(k))
        self.broker = Broker(host, mqtt_port, auth=lambda u, p: u == self.username and p == self.password,
                             ssl_context=ctx, on_publish=self._on_publish)
        self.mqtt_port = self.broker.port
        self.http = ThreadingHTTPServer((host, http_port), self._handler())
        self.http_port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True, name="sim-http").start()
        threading.Thread(target=self._tick, daemon=True, name="sim-tick").start()

    # -- HTTP --------------------------------------------------------------------------------------------------
    def info_http(self):
        return {"cn": self.serial, "ctrlInfoUrl": "http://%s:%d/ctrl" % (self.host, self.http_port), "ctrlType": "lan",
                "deviceName": self.name, "deviceType": "fdm", "env": "sim", "ip": self.host, "modelId": self.model_id,
                "modelName": self.model_name, "token": self.token, "usn": self.serial,
                "fileUploadurl": "http://%s:%d/gcode_upload?s=%s" % (self.host, self.http_port, self.upload_session)}

    def _handler(self):
        sim = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj, status=200):
                body = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if urlsplit(self.path).path == "/info":
                    return self._json(sim.info_http())
                self._json({"code": 404}, 404)

            def do_POST(self):
                u = urlsplit(self.path)
                q = parse_qs(u.query)
                if u.path == "/ctrl":
                    ts, nonce, sg = (q.get(k, [""])[0] for k in ("ts", "nonce", "sign"))
                    if handshake.sign(sim.token, ts, nonce) != sg:
                        return self._json({"code": 401, "data": None, "msg": "bad sign"})
                    iv = secrets.token_hex(8)
                    plain = json.dumps({"username": sim.username, "password": sim.password, "deviceId": sim.device_id,
                                        "modeId": sim.model_id, "modelName": sim.model_name, "ip": sim.host}).encode()
                    blob = handshake.encrypt(sim.token, iv, plain)
                    return self._json({"code": 200, "data": {"info": base64.b64encode(blob).decode(), "token": iv}})
                if u.path == "/gcode_upload":
                    if q.get("s", [""])[0] != sim.upload_session:
                        return self._json({"code": 403, "message": "bad session"})
                    length = int(self.headers.get("Content-Length", "0"))
                    ctype = self.headers.get("Content-Type", "")
                    boundary = ctype.split("boundary=")[-1].encode()
                    body = self.rfile.read(length)
                    name, data = sim._parse_multipart(body, boundary)
                    if not name:
                        return self._json({"code": 400, "message": "no file"})
                    stored = Path(name).name
                    path = sim.dir / stored
                    path.write_bytes(data)
                    with sim.lock:
                        sim.files[stored] = path
                    return self._json({"code": 200, "data": {"gcode": stored}, "message": "success"})
                self._json({"code": 404}, 404)
        return H

    @staticmethod
    def _parse_multipart(body, boundary):
        name, data = None, None
        for part in body.split(b"--" + boundary):
            head, _, content = part.partition(b"\r\n\r\n")
            if b'name="gcode"' in head:
                fn = head.split(b'filename="', 1)[1].split(b'"', 1)[0] if b'filename="' in head else b"upload.gcode"
                name, data = fn.decode("utf-8", "replace"), content[:-2] if content.endswith(b"\r\n") else content
        return name, data

    # -- MQTT --------------------------------------------------------------------------------------------------
    def _base(self):
        return "anycubic/anycubicCloud/v1/printer/public/%s/%s" % (self.model_id, self.device_id)

    def report(self, rtype, action, data, state="done", code=200, msg="done"):
        body = {"type": rtype, "action": action, "timestamp": int(time.time() * 1000), "msgid": str(uuid.uuid4()),
                "state": state, "code": code, "msg": msg, "data": data}
        self.broker.publish("%s/%s/report" % (self._base(), rtype), json.dumps(body).encode())

    def _on_publish(self, topic, payload):
        parts = topic.split("/")
        if len(parts) < 8 or parts[-3] != self.model_id or parts[-2] != self.device_id:
            return
        try:
            msg = json.loads(payload)
        except ValueError:
            return
        rtype, action, data = parts[-1], msg.get("action"), msg.get("data")
        self.log.append((time.time(), topic, msg))
        self.broker.publish(self._base() + "/response", json.dumps({"msgid": msg.get("msgid"), "code": 0, "type": "",
                                                                     "action": "", "data": None}).encode())
        threading.Thread(target=self._handle, args=(rtype, action, data), daemon=True).start()

    def _handle(self, rtype, action, data):
        time.sleep(0.05)
        with self.lock:
            if rtype == "info" and action == "query":
                self.report("info", "report", self.info_data())
            elif rtype == "multiColorBox" and action == "getInfo":
                self.report("multiColorBox", "getInfo", {"multi_color_box": self.boxes})
            elif rtype == "light" and action == "query":
                self.report("light", "query", {"lights": [{"type": 2, "status": self.light, "brightness": 100 * self.light}]})
            elif rtype == "light" and action == "control":
                self.light = 1 if data.get("status") else 0
                self.report("light", "control", {"type": 2, "status": self.light, "brightness": 100 * self.light})
            elif rtype == "print" and action == "start":
                self._start(data or {})
            elif rtype == "print" and action in ("pause", "resume", "stop"):
                self._control(action)
            elif rtype == "print" and action == "update":
                s = (data or {}).get("settings") or {}
                if "print_speed_mode" in s:
                    self.speed_mode = int(s["print_speed_mode"])
                for k in ("target_nozzle_temp", "target_hotbed_temp", "target_chamber_temp"):
                    if k in s:
                        self.temp[k] = s[k]
                self.report("print", "update", {"taskid": "-1", "settings": s})
            else:
                self.report(rtype, action or "", None, state="failed", code=10404, msg="unknown in simulator")

    def info_data(self):
        return {"printerName": self.name, "model": self.model_name, "version": self.firmware, "ip": self.host,
                "state": "busy" if self.project else "free", "temp": dict(self.temp),
                "print_speed_mode": self.speed_mode, **self.fan, "features": self.features,
                "project": dict(self.project) if self.project else None,
                "urls": {"rtspUrl": "", "fileUploadurl": self.info_http()["fileUploadurl"]},
                "peripherie": {"multiColorBox": 1 if self.boxes else 0, "camera": 1, "udisk": 0}}

    def _start(self, data):
        name = data.get("filename")
        if self.project:
            return self.report("print", "start", None, state="failed", code=10010, msg="printer busy")
        if data.get("filepath") != "/" or name not in self.files:
            self.report("print", "start", {"taskid": "-1"}, state="checking")
            return self.report("print", "stop", None, state="stoped", code=10111, msg="abnormal end of task")
        ams = data.get("ams_settings") or {}
        slots = {u["id"] * 4 + s["index"]: s for u in self.boxes for s in u["slots"]}
        if ams.get("use_ams"):
            if not self.boxes:
                return self.report("print", "start", None, state="failed", code=11503, msg="filament hub not exist")
            for e in ams.get("ams_box_mapping", []):
                s = slots.get(e.get("ams_index"))
                if not s or s.get("status") != 5:
                    return self.report("print", "start", None, state="failed", code=11504, msg="slot not ready")
        try:
            info = metadata.read(self.files[name])
            nozzle = info.start_macro.get("extruderTemp", 210)
            bed = info.start_macro.get("bedTemp", 60)
            total_s = info.estimated_time_s or 600
            layers = info.total_layers or 100
        except (OSError, ValueError):
            nozzle, bed, total_s, layers = 210, 60, 600, 100
        self.last_start = data
        self.project = {"taskid": "-1", "filename": name, "state": "checking", "progress": 0, "curr_layer": 0,
                        "total_layers": layers, "remain_time": max(1, total_s // 60), "print_time": 0, "pause": 0,
                        "_total": total_s, "_elapsed": 0.0, "_target": (nozzle, bed),
                        "_level": bool((data.get("task_settings") or {}).get("auto_leveling")), "_phase_t": 0.0}
        self.temp["target_nozzle_temp"], self.temp["target_hotbed_temp"] = 140, bed
        self.report("print", "start", {"taskid": "-1", "filename": name}, state="checking")

    def _control(self, action):
        p = self.project
        if not p:
            return self.report("print", action, None, state="failed", code=10002, msg="no task")
        if action == "pause" and p["state"] == "printing":
            p["state"], p["pause"] = "paused", 1
        elif action == "resume" and p["state"] == "paused":
            p["state"], p["pause"] = "printing", 0
        elif action == "stop":
            p["state"] = "stoped"
            self.report("print", "stop", {"taskid": "-1"}, state="stoped", code=200, msg="done")
            self._end()
            return
        self.report("print", action, {"taskid": "-1"}, state=p["state"])

    def _end(self):
        self.project = None
        self.temp["target_nozzle_temp"] = self.temp["target_hotbed_temp"] = 0
        self.fan["fan_speed_pct"] = 0

    def _tick(self):
        last_info = 0
        while not self._stop.is_set():
            time.sleep(0.5)
            with self.lock:
                for k_curr, k_tgt, rate in (("curr_nozzle_temp", "target_nozzle_temp", 12),
                                            ("curr_hotbed_temp", "target_hotbed_temp", 4),
                                            ("curr_chamber_temp", "target_chamber_temp", 1)):
                    cur, tgt = self.temp[k_curr], self.temp[k_tgt] or 25
                    if self.model_id != "20029" and k_curr == "curr_chamber_temp":
                        continue
                    if abs(cur - tgt) > 0.5:
                        self.temp[k_curr] = round(cur + max(-rate, min(rate, tgt - cur)), 1)
                p = self.project
                if p:
                    self._advance(p)
                self.report("tempature", "report", dict(self.temp))
                if time.time() - last_info > 4:
                    last_info = time.time()
                    self.report("info", "report", self.info_data())

    def _advance(self, p):
        nozzle, bed = p["_target"]
        st = p["state"]
        if st == "checking":
            p["state"] = "preheating"
        elif st == "preheating":
            if self.temp["curr_hotbed_temp"] >= bed - 1 and self.temp["curr_nozzle_temp"] >= 139:
                p["state"] = "auto_leveling" if p["_level"] else "nozzle_heating"
                p["_phase_t"] = time.time()
        elif st == "auto_leveling":
            if time.time() - p["_phase_t"] > 4:
                p["state"] = "nozzle_heating"
        elif st == "nozzle_heating":
            self.temp["target_nozzle_temp"] = nozzle
            if self.temp["curr_nozzle_temp"] >= nozzle - 1:
                p["state"] = "printing"
                self.fan["fan_speed_pct"] = 100
        elif st == "printing":
            factor = {1: 0.5, 2: 1.0, 3: 1.5}.get(self.speed_mode, 1.0)
            p["_elapsed"] += 0.5 * self.speed * factor
            frac = min(1.0, p["_elapsed"] / max(1, p["_total"]))
            p["progress"] = round(frac * 100)
            p["curr_layer"] = max(1, round(frac * p["total_layers"]))
            p["remain_time"] = max(0, round((p["_total"] - p["_elapsed"]) / 60))
            p["print_time"] = round(p["_elapsed"] / 60)
            if frac >= 1.0:
                self.report("print", "finish", {"taskid": "-1", "progress": 100, "filename": p["filename"]}, state="finished")
                self._end()
                return
        public = {k: v for k, v in p.items() if not k.startswith("_")}
        if st in ("checking", "preheating", "auto_leveling", "nozzle_heating"):
            self.report("print", "start", public, state=p["state"])
        else:
            self.report("print", "report", public, state=p["state"])

    def close(self):
        self._stop.set()
        self.broker.close()
        self.http.shutdown()
        self.http.server_close()
