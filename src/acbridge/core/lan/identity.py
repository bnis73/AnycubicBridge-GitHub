"""The TLS client identity the printer's local MQTT broker (port 9883) asks for.

Anycubic Slicer Next carries its client certificate (CN=AnycubicSlicer) and key inside its own program files
(cloud_mqtt.dll on Windows, libcloud_mqtt.dylib on macOS). Anycubic Bridge does NOT ship that certificate. It reads
it from the user's own Anycubic Slicer Next installation (or a file the user points to), keeps a copy in the user's
profile (identity folder, protected by the profile's permissions) and uses it only to talk to the user's own
printers on the local network. Some firmware versions accept a connection without it; the client then connects
without a certificate.
"""

import os
import re
import sys
import warnings
from pathlib import Path

from ...paths import identity_dir

CERT_RE = re.compile(rb"-----BEGIN CERTIFICATE-----[\r\n]+[A-Za-z0-9+/=\r\n]+?-----END CERTIFICATE-----")
KEY_RE = re.compile(rb"-----BEGIN ((?:RSA |EC )?PRIVATE KEY)-----[\r\n]+[A-Za-z0-9+/=\r\n]+?-----END \1-----")
EXPECTED_CN = "AnycubicSlicer"
CERT_FILE, KEY_FILE = "client_cert.pem", "client_key.pem"
CANDIDATE_NAMES = ("cloud_mqtt.dll", "libcloud_mqtt.dylib", "libcloud_mqtt.so")
MAX_SIZE = 200 * 1024 * 1024


def default_install_dirs():
    if sys.platform.startswith("win"):
        roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA")]
        out = []
        for r in filter(None, roots):
            out += [Path(r) / "AnycubicSlicerNext", Path(r) / "Programs" / "AnycubicSlicerNext"]
        return out
    if sys.platform == "darwin":
        return [Path("/Applications/AnycubicSlicerNext.app/Contents/Frameworks"),
                Path.home() / "Applications/AnycubicSlicerNext.app/Contents/Frameworks"]
    return [Path("/opt/AnycubicSlicerNext"), Path.home() / "AnycubicSlicerNext"]


def _cn(cert_pem):
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        cert = x509.load_pem_x509_certificate(cert_pem)
    names = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    return (names[0].value if names else ""), cert


def extract_from_file(path):
    """(cert_pem, key_pem) for the CN=AnycubicSlicer certificate and its matching key in one file, or None."""
    from cryptography.hazmat.primitives import serialization
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_SIZE:
        return None
    data = path.read_bytes()
    keys = []
    for m in KEY_RE.finditer(data):
        try:
            keys.append((m.group(0), serialization.load_pem_private_key(m.group(0), None)))
        except (ValueError, TypeError):
            continue
    for m in CERT_RE.finditer(data):
        try:
            cn, cert = _cn(m.group(0))
        except ValueError:
            continue
        if cn != EXPECTED_CN:
            continue
        pub = cert.public_key().public_numbers()
        for pem, key in keys:
            try:
                if key.public_key().public_numbers() == pub:
                    return m.group(0), pem
            except AttributeError:
                continue
    return None


def find_in_installs(extra_dirs=()):
    """Search the Anycubic Slicer Next install folders. Returns (cert_pem, key_pem, source_path) or None."""
    for d in list(extra_dirs) + default_install_dirs():
        d = Path(d)
        if not d.is_dir():
            continue
        for name in CANDIDATE_NAMES:
            p = d / name
            if p.is_file():
                found = extract_from_file(p)
                if found:
                    return found[0], found[1], str(p)
    return None


def stored():
    """(cert_path, key_path) of the saved identity, or None."""
    d = identity_dir()
    c, k = d / CERT_FILE, d / KEY_FILE
    return (c, k) if c.is_file() and k.is_file() else None


def save(cert_pem, key_pem):
    d = identity_dir()
    for name, data in ((CERT_FILE, cert_pem), (KEY_FILE, key_pem)):
        tmp = d / (name + ".tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, d / name)
        try:
            os.chmod(d / name, 0o600)
        except OSError:
            pass
    return stored()


def ensure(extra_dirs=()):
    """The identity files, reading them from Anycubic Slicer Next the first time. None when not found."""
    s = stored()
    if s:
        return s
    found = find_in_installs(extra_dirs)
    if not found:
        return None
    return save(found[0], found[1])


def forget():
    d = identity_dir()
    for name in (CERT_FILE, KEY_FILE):
        try:
            (d / name).unlink()
        except FileNotFoundError:
            pass
