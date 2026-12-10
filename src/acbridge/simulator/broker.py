"""A small MQTT 3.1.1 broker for the printer simulator (QoS 0, CONNECT/SUBSCRIBE/PUBLISH/PING/DISCONNECT).

It exists so the bridge's real network code (paho client, TLS, topics, request/answer matching) can be exercised
without a printer. It is not a general-purpose broker.
"""

import socket
import ssl
import struct
import threading


def _read_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf


def _read_packet(sock):
    first = _read_exact(sock, 1)[0]
    mult, length = 1, 0
    while True:
        b = _read_exact(sock, 1)[0]
        length += (b & 127) * mult
        if not b & 128:
            break
        mult *= 128
        if mult > 128 ** 3:
            raise ValueError("bad length")
    return first >> 4, first & 15, _read_exact(sock, length) if length else b""


def _remaining(n):
    out = b""
    while True:
        b = n % 128
        n //= 128
        out += bytes([b | (128 if n else 0)])
        if not n:
            return out


def _str(data, pos):
    ln = struct.unpack(">H", data[pos:pos + 2])[0]
    return data[pos + 2:pos + 2 + ln].decode("utf-8", "replace"), pos + 2 + ln


def topic_matches(flt, topic):
    f, t = flt.split("/"), topic.split("/")
    for i, part in enumerate(f):
        if part == "#":
            return True
        if i >= len(t) or (part != "+" and part != t[i]):
            return False
    return len(f) == len(t)


def publish_packet(topic, payload: bytes):
    tb = topic.encode()
    body = struct.pack(">H", len(tb)) + tb + payload
    return bytes([0x30]) + _remaining(len(body)) + body


class Broker:
    def __init__(self, host="127.0.0.1", port=0, auth=None, ssl_context=None, on_publish=None):
        """auth(username, password) -> bool; on_publish(topic, payload) is called for every client PUBLISH."""
        self.auth, self.ssl_context, self.on_publish = auth, ssl_context, on_publish
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind((host, port))
        self._srv.listen(8)
        self.port = self._srv.getsockname()[1]
        self._clients = {}   # sock -> [filters]
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        threading.Thread(target=self._accept, daemon=True, name="sim-broker").start()

    def close(self):
        self._stop.set()
        try:
            self._srv.close()
        except OSError:
            pass
        with self._lock:
            for s in list(self._clients):
                try:
                    s.close()
                except OSError:
                    pass
            self._clients.clear()

    def _accept(self):
        while not self._stop.is_set():
            try:
                sock, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def _serve(self, sock):
        try:
            if self.ssl_context:
                sock = self.ssl_context.wrap_socket(sock, server_side=True)
            ptype, _, body = _read_packet(sock)
            if ptype != 1:
                return
            # CONNECT: protocol name, level, flags, keepalive, client id, [user], [password]
            pos = 0
            _, pos = _str(body, pos)
            flags = body[pos + 1]
            pos += 4
            _, pos = _str(body, pos)
            user = pw = ""
            if flags & 0x04:  # will
                _, pos = _str(body, pos)
                _, pos = _str(body, pos)
            if flags & 0x80:
                user, pos = _str(body, pos)
            if flags & 0x40:
                pw, pos = _str(body, pos)
            if self.auth and not self.auth(user, pw):
                sock.sendall(bytes([0x20, 2, 0, 5]))
                return
            sock.sendall(bytes([0x20, 2, 0, 0]))
            with self._lock:
                self._clients[sock] = []
            while not self._stop.is_set():
                ptype, flags, body = _read_packet(sock)
                if ptype == 3:   # PUBLISH
                    topic, pos = _str(body, 0)
                    qos = (flags >> 1) & 3
                    if qos:
                        pos += 2
                    payload = body[pos:]
                    if self.on_publish:
                        self.on_publish(topic, payload)
                    self.publish(topic, payload)
                elif ptype == 8:  # SUBSCRIBE
                    pid = body[:2]
                    pos, granted = 2, b""
                    while pos < len(body):
                        flt, pos = _str(body, pos)
                        pos += 1
                        with self._lock:
                            self._clients.setdefault(sock, []).append(flt)
                        granted += b"\x00"
                    self._send(sock, bytes([0x90]) + _remaining(2 + len(granted)) + pid + granted)
                elif ptype == 12:
                    self._send(sock, bytes([0xD0, 0]))
                elif ptype == 14:
                    return
        except (ConnectionError, OSError, ValueError, ssl.SSLError, IndexError, struct.error):
            pass
        finally:
            with self._lock:
                self._clients.pop(sock, None)
            try:
                sock.close()
            except OSError:
                pass

    def publish(self, topic, payload: bytes):
        pkt = publish_packet(topic, payload)
        with self._lock:
            targets = [s for s, flts in self._clients.items() if any(topic_matches(f, topic) for f in flts)]
        for s in targets:
            self._send(s, pkt)

    def _send(self, sock, data):
        with self._send_lock:
            try:
                sock.sendall(data)
            except OSError:
                pass
