"""LAN-mode handshake: GET /info, signed POST /ctrl, AES-128-CBC decrypt -> MQTT login.

Verified facts (docs/Verified_features.md):
* `GET http://<ip>:18910/info` -> {token (32 chars), modelId, modelName, ctrlType ("lan" | "cloud"), cn, ip,
  fileUploadurl, ...}. ctrlType "cloud" means LAN mode is off on the printer.
* `POST /ctrl?ts=<ms>&nonce=<6 chars>&sign=md5(md5(token[:16]) + ts + nonce)&did=<any>` ->
  {data: {info: base64(ciphertext), token: <16-char IV>}}; key = token[16:32]; plaintext JSON
  {username, password, deviceId, modeId, ...}.
The decrypted credentials are held in memory only; they are fetched again on every connection.
"""

import base64
import hashlib
import http.client
import json
import secrets
import string
import time
import urllib.parse
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

INFO_PORT = 18910
MAX_BODY = 1024 * 1024


class HandshakeError(Exception):
    def __init__(self, code, detail=""):
        super().__init__("%s %s" % (code, detail))
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Credentials:
    ip: str
    username: str
    password: str
    device_id: str
    mode_id: str
    model_name: str
    info: dict

    def __repr__(self):
        return "Credentials(ip=%r, device_id=%r, mode_id=%r, password=***)" % (self.ip, self.device_id, self.mode_id)


def _http(ip, port, method, path, timeout):
    conn = http.client.HTTPConnection(ip, port, timeout=timeout)
    try:
        conn.request(method, path, body=b"" if method == "POST" else None, headers={"Connection": "close"})
        resp = conn.getresponse()
        body = resp.read(MAX_BODY + 1)
        if resp.status != 200:
            raise HandshakeError("http_%d" % resp.status, path.split("?")[0])
    except (OSError, http.client.HTTPException) as e:
        raise HandshakeError("unreachable", "%s:%d (%s)" % (ip, port, e)) from None
    finally:
        conn.close()
    if len(body) > MAX_BODY:
        raise HandshakeError("bad_answer", "too large")
    try:
        return json.loads(body)
    except ValueError:
        raise HandshakeError("bad_answer", "not JSON") from None


def get_info(ip, port=INFO_PORT, timeout=5):
    info = _http(ip, port, "GET", "/info", timeout)
    if not isinstance(info, dict):
        raise HandshakeError("bad_answer", "/info")
    return info


def sign(token, ts, nonce):
    md5 = lambda t: hashlib.md5(t.encode()).hexdigest()  # noqa: E731
    return md5(md5(token[:16]) + ts + nonce)


def decrypt(token, iv, blob):
    """AES-128-CBC with key token[16:32], IV = the /ctrl data.token, PKCS#7 padding."""
    key = token[16:32].encode()
    ivb = iv.encode()[:16]
    if len(key) != 16 or len(ivb) != 16 or not blob or len(blob) % 16:
        raise HandshakeError("decrypt_failed")
    dec = Cipher(algorithms.AES(key), modes.CBC(ivb)).decryptor()
    plain = dec.update(blob) + dec.finalize()
    pad = plain[-1]
    if not 1 <= pad <= 16 or plain[-pad:] != bytes([pad]) * pad:
        raise HandshakeError("decrypt_failed")
    return plain[:-pad]


def encrypt(token, iv, plain: bytes):
    """Inverse of decrypt (used by the simulator only)."""
    key = token[16:32].encode()
    pad = 16 - len(plain) % 16
    enc = Cipher(algorithms.AES(key), modes.CBC(iv.encode()[:16])).encryptor()
    return enc.update(plain + bytes([pad]) * pad) + enc.finalize()


def fetch_credentials(ip, port=INFO_PORT, timeout=8) -> Credentials:
    info = get_info(ip, port, timeout)
    if str(info.get("ctrlType") or "").lower() == "cloud":
        raise HandshakeError("cloud_mode")
    token = info.get("token")
    if not isinstance(token, str) or len(token) < 32:
        raise HandshakeError("no_token")
    ts = str(int(time.time() * 1000))
    nonce = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(6))
    query = urllib.parse.urlencode({"ts": ts, "nonce": nonce, "sign": sign(token, ts, nonce), "did": "AnycubicBridge"})
    ctrl = _http(ip, port, "POST", "/ctrl?" + query, timeout)
    data = ctrl.get("data") if isinstance(ctrl, dict) else None
    if not (isinstance(data, dict) and isinstance(data.get("info"), str) and isinstance(data.get("token"), str)):
        raise HandshakeError("bad_answer", "/ctrl")
    try:
        plain = decrypt(token, data["token"], base64.b64decode(data["info"]))
        result = json.loads(plain)
    except (ValueError, HandshakeError):
        raise HandshakeError("decrypt_failed") from None
    if not isinstance(result, dict):
        raise HandshakeError("decrypt_failed")
    if result.get("error"):
        raise HandshakeError("refused", str(result["error"]))
    mode_id = str(result.get("modeId") or info.get("modelId") or "")
    return Credentials(ip=ip, username=str(result.get("username", "")), password=str(result.get("password", "")),
                       device_id=str(result.get("deviceId", "")), mode_id=mode_id,
                       model_name=str(result.get("modelName") or info.get("modelName") or ""), info=info)


def upload_target(info, ip, port=INFO_PORT):
    """(path_with_query) for the upload, taken from /info fileUploadurl; only its path and query are used, the host is
    always the printer's own address."""
    url = info.get("fileUploadurl") or ""
    parts = urllib.parse.urlsplit(url)
    if not parts.path:
        raise HandshakeError("no_upload_url")
    return parts.path + ("?" + parts.query if parts.query else "")
