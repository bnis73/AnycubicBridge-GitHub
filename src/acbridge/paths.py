"""Where Anycubic Bridge keeps its files. Everything stays in the user's own profile."""

import os
import sys
from pathlib import Path

from . import APP_ID

_OVERRIDE = os.environ.get("ACBRIDGE_HOME")  # tests and the simulator use a private folder


def _base(kind):
    if _OVERRIDE:
        return Path(_OVERRIDE) / kind
    if sys.platform.startswith("win"):
        env = "APPDATA" if kind == "config" else "LOCALAPPDATA"
        root = os.environ.get(env) or str(Path.home() / "AppData" / ("Roaming" if kind == "config" else "Local"))
        return Path(root) / APP_ID
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID / kind
    xdg = os.environ.get("XDG_CONFIG_HOME" if kind == "config" else "XDG_DATA_HOME")
    default = Path.home() / (".config" if kind == "config" else ".local/share")
    return Path(xdg or default) / APP_ID


def config_dir() -> Path:
    """Settings, printers, material profiles (roaming on Windows)."""
    p = _base("config")
    p.mkdir(parents=True, exist_ok=True)
    return p


def data_dir() -> Path:
    """Job copies, logs, the client identity read from Anycubic Slicer Next (local on Windows)."""
    p = _base("data")
    p.mkdir(parents=True, exist_ok=True)
    return p


def jobs_dir() -> Path:
    p = data_dir() / "jobs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def identity_dir() -> Path:
    p = data_dir() / "identity"
    p.mkdir(parents=True, exist_ok=True)
    return p


def resource_dir() -> Path:
    """Bundled data (printer definitions, default materials). Works from source and from PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "acbridge" / "data"
    return Path(__file__).resolve().parent / "data"
