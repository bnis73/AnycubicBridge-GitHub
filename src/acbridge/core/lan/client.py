"""MQTT connection to one printer in LAN mode, plus G-code upload.

Topics (verified): publish `anycubic/anycubicCloud/v1/{slicer|web}/printer/<modeId>/<deviceId>/<type>` with
{type, action, timestamp, msgid, data}; subscribe `anycubic/anycubicCloud/v1/printer/public/<modeId>/<deviceId>/#`.
The printer acks every request on `.../<deviceId>/response` (msgid echoed; means "received" only) and answers later
on `<type>/report` with its own msgid and the request's action (info/query is answered with action "report").
Report topics are shared with other clients, so a request settles on the first report of its type and action
after it was sent.
"""

import hashlib
import http.client
import json
import logging
import os
import secrets
import ssl
import threading
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt

from . import handshake
from .handshake import HandshakeError

log = logging.getLogger(__name__)
MQTT_PORT = 9883
REPLY_ACTIONS = {("info", "query"): "report"}
UPLOAD_CHUNK = 256 * 1024


class LanError(Exception):
    def __init__(self, code, detail=""):
        super().__init__("%s %s" % (code, detail))
        self.code = code
        self.detail = detail


class _Pending:
    def __init__(self, msgid, rtype, action, accept=None):
        self.msgid, self.rtype, self.action, self.accept = msgid, rtype, action, accept
        self.event = threading.Event()
        self.reply = None
        self.acked = False


def tls_context(identity=None):
    """TLS for the printer's broker. The printer's certificate is self-signed and cannot be verified; the
    connection only ever goes to an address the user chose on the local network."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:
        pass
    if identity:
        ctx.load_cert_chain(str(identity[0]), str(identity[1]))
    return ctx


class LanClient:
    def __init__(self, host, info_port=handshake.INFO_PORT, mqtt_port=MQTT_PORT, identity=None, use_tls=True,
                 on_report=None, on_connection=None, timeout=8):
        self.host, self.info_port, self.mqtt_port = host, int(info_port), int(mqtt_port)
        self.identity, self.use_tls, self.timeout = identity, use_tls, timeout
        self.on_report, self.on_connection = on_report, on_connection
        self.creds = None
        self._client = None
        self._connected = threading.Event()
        self._lock = threading.Lock()
        self._pending = []
        self.client_id = "acbridge_" + secrets.token_hex(4)

    # -- connection -----------------------------------------------------------------------------------------
    @property
    def connected(self):
        return self._connected.is_set()

    def connect(self):
        self.close()
        self.creds = handshake.fetch_credentials(self.host, self.info_port, self.timeout)
        attempts = [self.identity, None] if (self.use_tls and self.identity) else [None]
        last = None
        for ident in attempts:
            try:
                self._open(ident)
                return self.creds
            except LanError as e:
                last = e
                self.close()
        raise last or LanError("connect_failed")

    def _open(self, ident):
        c = self.creds
        client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id=self.client_id,
                             protocol=mqtt.MQTTv311, clean_session=True)
        client.username_pw_set(c.username, c.password)
        if self.use_tls:
            client.tls_set_context(tls_context(ident))
            client.tls_insecure_set(True)
        result = {}
        done = threading.Event()

        def on_connect(cl, userdata, flags, rc, props=None):
            result["rc"] = rc
            if not rc.is_failure:
                cl.subscribe("anycubic/anycubicCloud/v1/printer/public/%s/%s/#" % (c.mode_id, c.device_id), qos=0)
                self._connected.set()
                self._emit_conn(True, "")
            done.set()

        def on_disconnect(cl, userdata, flags, rc, props=None):
            was = self._connected.is_set()
            self._connected.clear()
            self._fail_pending()
            done.set()
            if was:
                self._emit_conn(False, str(rc))

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(2, 30)
        try:
            client.connect(self.host, self.mqtt_port, keepalive=60)
        except (OSError, ssl.SSLError) as e:
            raise LanError("mqtt_unreachable", str(e)) from None
        client.loop_start()
        self._client = client
        if not done.wait(self.timeout) or "rc" not in result:
            raise LanError("mqtt_timeout")
        if result["rc"].is_failure:
            raise LanError("mqtt_refused", str(result["rc"]))

    def close(self):
        client, self._client = self._client, None
        if client is not None:
            try:
                client.disconnect()
                client.loop_stop()
            except Exception:  # noqa: BLE001 - closing must never raise
                pass
        self._connected.clear()
        self._fail_pending()

    def _emit_conn(self, up, reason):
        if self.on_connection:
            try:
                self.on_connection(up, reason)
            except Exception:  # noqa: BLE001
                log.exception("connection callback")

    # -- messages -------------------------------------------------------------------------------------------
    def _topic(self, kind, rtype):
        return "anycubic/anycubicCloud/v1/%s/printer/%s/%s/%s" % (kind, self.creds.mode_id, self.creds.device_id, rtype)

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload)
        except ValueError:
            return
        if not isinstance(payload, dict):
            return
        parts = msg.topic.split("/")
        if parts[-1] == "response":
            with self._lock:
                for p in self._pending:
                    if p.msgid == payload.get("msgid"):
                        p.acked = True
            return
        if len(parts) < 2 or parts[-1] != "report":
            return
        rtype = parts[-2]
        with self._lock:
            waiting = [p for p in self._pending if p.rtype == rtype]
        for p in waiting:
            if p.msgid == payload.get("msgid") or ((p.action is None or p.action == payload.get("action"))
                                                   and (p.accept is None or p.accept(payload))):
                self._resolve(p, payload)
        if self.on_report:
            try:
                self.on_report(rtype, payload)
            except Exception:  # noqa: BLE001
                log.exception("report callback")

    def _resolve(self, p, payload):
        with self._lock:
            if p in self._pending:
                self._pending.remove(p)
        if not p.event.is_set():
            p.reply = payload
            p.event.set()

    def _fail_pending(self):
        with self._lock:
            pending, self._pending = list(self._pending), []
        for p in pending:
            p.event.set()

    def publish(self, rtype, action, data=None, kind="slicer", msgid=None):
        client = self._client
        if client is None or not self.connected:
            return None
        msgid = msgid or str(uuid.uuid4())
        body = {"type": rtype, "action": action, "timestamp": int(time.time() * 1000), "msgid": msgid, "data": data}
        info = client.publish(self._topic(kind, rtype), json.dumps(body), qos=0)
        return msgid if info.rc == mqtt.MQTT_ERR_SUCCESS else None

    def request(self, rtype, action, data=None, kind="slicer", timeout=6, reply_action="__same__", accept=None):
        """Publish and wait for the answer on <type>/report. Returns the report, {"ack": True} when only the
        receipt came, or None when nothing came."""
        if not self.connected:
            return None
        if reply_action == "__same__":
            reply_action = REPLY_ACTIONS.get((rtype, action), action)
        msgid = str(uuid.uuid4())
        p = _Pending(msgid, rtype, reply_action, accept)
        with self._lock:
            self._pending.append(p)
        if not self.publish(rtype, action, data, kind, msgid):
            self._resolve(p, None)
            return None
        p.event.wait(timeout)
        self._resolve(p, p.reply)
        if p.reply is None and p.acked:
            return {"ack": True}
        return p.reply

    # -- commands (each documented in docs/Verified_features.md) ------------------------------------------
    def query_info(self):
        return self.request("info", "query")

    def query_ace(self):
        return self.request("multiColorBox", "getInfo", timeout=5, reply_action=None)

    def query_light(self):
        return self.request("light", "query", kind="web", timeout=4, reply_action=None)

    def pause(self):
        return self.request("print", "pause", {"taskid": "-1"}, timeout=10)

    def resume(self):
        return self.request("print", "resume", {"taskid": "-1"}, timeout=10)

    def stop(self):
        return self.request("print", "stop", {"taskid": "-1"}, timeout=10)

    def set_speed_mode(self, mode):
        return self.publish("print", "update", {"taskid": "-1", "settings": {"print_speed_mode": int(mode)}}, kind="web")

    def set_light(self, on, light_type=2):
        return self.publish("light", "control", {"type": int(light_type), "status": 1 if on else 0,
                                                 "brightness": 100 if on else 0}, kind="web")

    def start_print(self, payload, timeout=15):
        return self.request("print", "start", payload, timeout=timeout)

    # -- upload ---------------------------------------------------------------------------------------------
    def upload(self, path, remote_name, progress=None, cancelled=None):
        """Upload a file over HTTP to the path /info announces (fileUploadurl). Returns the name the printer
        stored it under."""
        info = handshake.get_info(self.host, self.info_port, self.timeout)
        target = handshake.upload_target(info, self.host, self.info_port)
        path = Path(path)
        size = path.stat().st_size
        boundary = "----AnycubicBridge" + secrets.token_hex(8)
        name = remote_name.replace('"', "").replace("\r", "").replace("\n", "")
        head = ("--{b}\r\nContent-Disposition: form-data; name=\"filename\"\r\n\r\n{f}\r\n--{b}\r\n"
                "Content-Disposition: form-data; name=\"gcode\"; filename=\"{f}\"\r\n"
                "Content-Type: application/octet-stream\r\n\r\n").format(b=boundary, f=name).encode("utf-8")
        tail = ("\r\n--%s--\r\n" % boundary).encode()
        conn = http.client.HTTPConnection(self.host, self.info_port, timeout=30)
        try:
            conn.putrequest("POST", target)
            conn.putheader("Content-Type", "multipart/form-data; boundary=" + boundary)
            conn.putheader("Content-Length", str(len(head) + size + len(tail)))
            conn.putheader("X-File-Length", str(size))
            conn.putheader("User-Agent", "AnycubicBridge")
            conn.putheader("Connection", "close")
            conn.endheaders()
            conn.send(head)
            sent = 0
            with path.open("rb") as f:
                while True:
                    if cancelled and cancelled():
                        raise LanError("cancelled")
                    chunk = f.read(UPLOAD_CHUNK)
                    if not chunk:
                        break
                    conn.send(chunk)
                    sent += len(chunk)
                    if progress:
                        progress(sent, size)
            if sent != size:
                raise LanError("upload_short")
            conn.send(tail)
            conn.sock.settimeout(180)
            resp = conn.getresponse()
            body = resp.read(1024 * 1024)
        except (OSError, http.client.HTTPException) as e:
            raise LanError("upload_failed", str(e)) from None
        finally:
            conn.close()
        if resp.status != 200:
            raise LanError("upload_http", str(resp.status))
        try:
            answer = json.loads(body)
        except ValueError:
            raise LanError("upload_answer", body[:200].decode("utf-8", "replace")) from None
        if not isinstance(answer, dict) or answer.get("code") not in (200, 0):
            raise LanError("upload_refused", str(answer.get("message") if isinstance(answer, dict) else answer))
        data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
        return str(data.get("gcode") or name)


def file_md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def print_start_payload(filename, size, md5, ams_settings, options):
    """print/start data (Anycubic Slicer Next 2.0.0.7 field names; filepath is the folder "/")."""
    return {
        "taskid": "-1", "url": "", "filename": filename, "md5": md5, "filepath": "/",
        "filetype": 1, "project_type": 1, "filesize": int(size),
        "ams_settings": ams_settings,
        "task_settings": {
            "auto_leveling": 1 if options.get("auto_leveling") else 0,
            "vibration_compensation": 1 if options.get("vibration_compensation") else 0,
            "flow_calibration": 1 if options.get("flow_calibration") else 0,
            "dry_mode": 0,
            "ai_settings": {"status": 0, "count": 0, "type": 1},
            "timelapse": {"status": 1 if options.get("timelapse") else 0, "count": 0, "type": 64},
            "drying_settings": {"status": 0, "target_temp": 0, "duration": 0, "remain_time": 0},
            "model_objects_skip_parts": [],
        },
    }
