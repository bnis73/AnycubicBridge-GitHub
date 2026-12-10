"""Start Anycubic Bridge (in the tray) when the user logs in to Windows, so OrcaSlicer finds the ACE data.

A per-user value under HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run: no administrator rights, nothing
outside the user's own registry. Only the installed program (frozen EXE) is registered, never a Python script.
"""
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "AnycubicBridge"
FLAG = "--tray"


def command(exe=None):
    return '"%s" %s' % (exe or sys.executable, FLAG)


def available():
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def enabled():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, NAME)[0])
    except OSError:
        return False


def set_enabled(on, exe=None):
    """Add or remove the Run value. Returns the new state."""
    if sys.platform != "win32" or (on and not (exe or available())):
        return enabled()
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command(str(Path(exe)) if exe else None))
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass
    return enabled()
