"""Anonymized copy of the program's log, for attaching to a bug report.

The log itself stays on the user's PC and is never sent anywhere by the program. `export_log` writes one file that
can be shared: IP and MAC addresses, serial numbers, device ids, tokens, credentials, e-mail addresses, the Windows
user and computer name and personal folder paths are replaced by neutral placeholders. The same value always gets the
same placeholder ("<ip-1>", "<id-2>" …), so the log can still be followed.
"""
import getpass
import os
import platform
import re
from pathlib import Path

from .. import __version__, paths

LOG_NAME = "acbridge.log"

_SECRET_KEYS = ("password", "passwd", "pwd", "token", "secret", "username", "user_name", "deviceid", "device_id",
                "cn", "sn", "serial", "serial_number", "mac", "key", "auth", "authorization", "cookie")
_KEY_RE = re.compile(r'(?i)(["\']?\b(?:%s)\b["\']?\s*[:=]\s*)(["\']?)([^"\'\s,;}&]+)(\2)' % "|".join(_SECRET_KEYS))
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_IPV4_RE = re.compile(r"(?<![\d.])((?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3})(?![\d.])")
_IPV6_RE = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){4,7}[0-9A-Fa-f]{1,4}(?![0-9A-Fa-f:])")
_MAC_RE = re.compile(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f])")
_HEX_ID_RE = re.compile(r"(?<![0-9A-Za-z])(?=[0-9A-Fa-f]*\d)(?=[0-9A-Fa-f]*[A-Fa-f])[0-9A-Fa-f]{12,}(?![0-9A-Za-z])")
_SERIAL_RE = re.compile(r"(?<![0-9A-Za-z])(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{14,}(?![0-9A-Za-z])")
_USER_DIR_RE = re.compile(r"(?i)([A-Z]:[\\/]+(?:Users|Documents and Settings)[\\/]+)([^\\/\r\n\"']+)")
_HOME_RE = re.compile(r"(/(?:home|Users)/)([^/\s\"']+)")
_KEEP_IPS = {"127.0.0.1", "0.0.0.0", "255.255.255.255", "239.255.255.250"}   # loopback, any, broadcast, SSDP


class Anonymizer:
    """Replaces personal values with stable placeholders. One instance per exported file."""

    def __init__(self, extra=(), printer_names=()):
        self.maps = {}
        self.printers = sorted({n for n in printer_names if n and len(n) >= 3}, key=len, reverse=True)
        names = set(extra)
        for getter in (getpass.getuser, lambda: os.environ.get("USERNAME", ""), lambda: os.environ.get("COMPUTERNAME", ""),
                       platform.node):
            try:
                v = (getter() or "").strip()
            except Exception:  # noqa: BLE001 - no user name available
                v = ""
            if len(v) >= 3:
                names.add(v)
        self.names = sorted(names, key=len, reverse=True)

    def _tag(self, kind, value):
        m = self.maps.setdefault(kind, {})
        if value not in m:
            m[value] = "<%s-%d>" % (kind, len(m) + 1)
        return m[value]

    def __call__(self, text):
        for n in self.printers:                     # names the user gave their printers
            text = re.sub(r"(?i)(?<![0-9A-Za-z])%s(?![0-9A-Za-z])" % re.escape(n),
                          lambda m, n=n: self._tag("printer", n), text)
        text = _KEY_RE.sub(lambda m: m.group(1) + m.group(2) + "<redacted>" + m.group(4), text)
        text = _EMAIL_RE.sub("<email>", text)
        text = _USER_DIR_RE.sub(lambda m: m.group(1) + "<user>", text)
        text = _HOME_RE.sub(lambda m: m.group(1) + "<user>", text)
        for n in self.names:
            text = re.sub(r"(?i)(?<![0-9A-Za-z])%s(?![0-9A-Za-z])" % re.escape(n), "<user>", text)
        text = _MAC_RE.sub(lambda m: self._tag("mac", m.group(0).lower()), text)
        text = _IPV6_RE.sub(lambda m: self._tag("ip6", m.group(0).lower()), text)
        text = _IPV4_RE.sub(lambda m: m.group(0) if m.group(0) in _KEEP_IPS else self._tag("ip", m.group(0)), text)
        text = _HEX_ID_RE.sub(lambda m: self._tag("id", m.group(0).lower()), text)
        text = _SERIAL_RE.sub(lambda m: self._tag("serial", m.group(0)), text)
        return text


def anonymize(text, extra=()):
    return Anonymizer(extra)(text)


def log_files(log_dir=None):
    """The log and its rotated copies, oldest first."""
    d = Path(log_dir or paths.logs_dir())
    files = [p for p in d.glob(LOG_NAME + "*") if p.is_file()]

    def age(p):
        suffix = p.name[len(LOG_NAME):].lstrip(".")
        return -int(suffix) if suffix.isdigit() else 0
    return sorted(files, key=age)


def export_log(dest, log_dir=None, printer_names=()):
    """Write an anonymized copy of all log files to `dest`. Printer names the user gave are replaced as well.
    Returns the number of log lines written."""
    from . import printers
    models = {printers.get(m).name.lower() for m in printers.models()}
    an = Anonymizer(printer_names=[n for n in printer_names if n and n.lower() not in models])
    out = ["Anycubic Bridge %s – anonymized log" % __version__,
           "Windows %s, Python %s" % (platform.release() or "?", platform.python_version()),
           "IP addresses, IDs, serial numbers, credentials, user and computer names and personal paths are replaced.",
           ""]
    n = 0
    for p in log_files(log_dir):
        out.append("===== %s =====" % p.name)
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            out.append(an(line))
            n += 1
    if n == 0:
        out.append("(the log is empty)")
    Path(dest).write_text("\n".join(out) + "\n", encoding="utf-8")
    return n
