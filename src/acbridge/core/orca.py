"""OrcaSlicer integration through its documented post-processing scripts setting (Process > Others >
Post-processing Scripts, key `post_process` in a process preset).

OrcaSlicer runs every script line with the path of its temporary G-code file as the last argument (environment:
SLIC3R_PP_OUTPUT_NAME = the final file name, SLIC3R_PP_HOST = "File" or "PrintHost"). The hook copies that file into
Anycubic Bridge's job folder, hands it to the running window (or starts it) and returns at once, without touching
OrcaSlicer's file.

Install = add the hook line to the user's own Anycubic process presets (a backup of each file is kept) and, when
the user has none, create one user preset per Anycubic Kobra S1 / S1 Max system process preset they choose.
Uninstall = remove exactly that line again and delete the presets this program created.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from ..paths import config_dir

HOOK_FLAG = "--orca-hook"
MANIFEST = "orca_integration.json"


def orca_config_dirs():
    if sys.platform.startswith("win"):
        root = os.environ.get("APPDATA")
        return [Path(root) / "OrcaSlicer"] if root else []
    if sys.platform == "darwin":
        return [Path.home() / "Library" / "Application Support" / "OrcaSlicer"]
    return [Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "OrcaSlicer"]


def orca_resource_dirs():
    if sys.platform.startswith("win"):
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        return [Path(pf) / "OrcaSlicer" / "resources"]
    if sys.platform == "darwin":
        return [Path("/Applications/OrcaSlicer.app/Contents/Resources")]
    return [Path("/usr/share/OrcaSlicer"), Path("/opt/OrcaSlicer/resources")]


def hook_command(exe=None):
    """The line to put into OrcaSlicer. From the installed program: the EXE; from source: pythonw + module."""
    if exe:
        return '"%s" %s' % (exe, HOOK_FLAG)
    if getattr(sys, "frozen", False):
        return '"%s" %s' % (sys.executable, HOOK_FLAG)
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").exists() else py
    main = Path(__file__).resolve().parents[1] / "__main__.py"
    return '"%s" "%s" %s' % (pyw, main, HOOK_FLAG)


def is_hook_line(line):
    return HOOK_FLAG in line and ("AnycubicBridge" in line or "acbridge" in line.lower())


def user_process_dirs():
    out = []
    for root in orca_config_dirs():
        user = root / "user"
        if user.is_dir():
            out += [d / "process" for d in user.iterdir() if (d / "process").is_dir()]
    return out


def _load(p):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _save(p, data):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def is_anycubic_preset(data, name=""):
    text = " ".join([str(data.get("inherits", "")), str(data.get("name", "")), name,
                     " ".join(data.get("compatible_printers") or [])]).lower()
    return "anycubic" in text or "kobra" in text


def scan():
    """[{path, name, anycubic, installed}] for every user process preset."""
    out = []
    for d in user_process_dirs():
        for p in sorted(d.glob("*.json")):
            data = _load(p)
            if not isinstance(data, dict):
                continue
            pp = data.get("post_process") or []
            out.append({"path": p, "name": data.get("name", p.stem), "anycubic": is_anycubic_preset(data, p.stem),
                        "installed": any(is_hook_line(x) for x in pp)})
    return out


def system_process_presets():
    """Anycubic Kobra S1 / S1 Max system process presets shipped with OrcaSlicer: [(name, setting_id)]."""
    out = []
    for r in orca_resource_dirs():
        d = r / "profiles" / "Anycubic" / "process"
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*Kobra S1*.json")):
            data = _load(p)
            if isinstance(data, dict) and data.get("instantiation") == "true":
                out.append((data.get("name", p.stem), data.get("setting_id", "")))
    return out


def orca_running():
    if not sys.platform.startswith("win"):
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq orca-slicer.exe", "/NH"], capture_output=True, text=True,
                             timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return "orca-slicer.exe" in out.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def _manifest_path():
    return config_dir() / MANIFEST


def manifest():
    data = _load(_manifest_path())
    return data if isinstance(data, dict) else {"patched": [], "created": [], "command": ""}


def install(command=None, create_for=(), only_anycubic=True):
    """Add the hook to every Anycubic user process preset; create user presets for `create_for` system presets.
    Returns {"patched": [...], "created": [...], "backup": dir}."""
    command = command or hook_command()
    man = manifest()
    backup = config_dir() / "orca_backup" / datetime.now().strftime("%Y%m%d_%H%M%S")
    patched, created = [], []
    for item in scan():
        if only_anycubic and not item["anycubic"]:
            continue
        p = item["path"]
        data = _load(p)
        current = data.get("post_process") or []
        if command in current and sum(1 for x in current if is_hook_line(x)) == 1:
            continue                                   # already installed with this exact command
        pp = [x for x in current if not is_hook_line(x)]
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, backup / p.name)
        data["post_process"] = pp + [command]
        _save(p, data)
        patched.append(str(p))
    dirs = user_process_dirs()
    target_dir = dirs[0] if dirs else (orca_config_dirs()[0] / "user" / "default" / "process" if orca_config_dirs() else None)
    if create_for and target_dir:
        target_dir.mkdir(parents=True, exist_ok=True)
        ids = dict(system_process_presets())
        for sys_name in create_for:
            name = "%s - Anycubic Bridge" % sys_name
            p = target_dir / (name + ".json")
            if p.exists():
                continue
            _save(p, {"from": "User", "inherits": sys_name, "name": name, "print_settings_id": name,
                      "post_process": [command], "version": "2.4.0.2"})
            p.with_suffix(".info").write_text("sync_info = create\nuser_id = \nsetting_id = \nbase_id = %s\nupdated_time = 0\n"
                                              % ids.get(sys_name, ""), encoding="utf-8")
            created.append(str(p))
    man["patched"] = sorted(set(man.get("patched", [])) | set(patched))
    man["created"] = sorted(set(man.get("created", [])) | set(created))
    man["command"] = command
    man["backup"] = str(backup) if patched else man.get("backup", "")
    _save(_manifest_path(), man)
    return {"patched": patched, "created": created, "backup": str(backup) if patched else ""}


def uninstall():
    """Remove the hook line from every user process preset and delete presets this program created."""
    removed, deleted = [], []
    for item in scan():
        p = item["path"]
        data = _load(p)
        pp = data.get("post_process") or []
        keep = [x for x in pp if not is_hook_line(x)]
        if len(keep) != len(pp):
            data["post_process"] = keep
            _save(p, data)
            removed.append(str(p))
    for c in manifest().get("created", []):
        p = Path(c)
        for f in (p, p.with_suffix(".info")):
            try:
                f.unlink()
                deleted.append(str(f))
            except FileNotFoundError:
                pass
    try:
        _manifest_path().unlink()
    except FileNotFoundError:
        pass
    return {"removed": removed, "deleted": deleted}


def import_printers():
    """Anycubic printers saved in OrcaSlicer machine presets with a host address: [(name, host)]."""
    out = []
    for root in orca_config_dirs():
        user = root / "user"
        if not user.is_dir():
            continue
        for d in user.iterdir():
            for p in sorted((d / "machine").glob("*.json")) if (d / "machine").is_dir() else []:
                data = _load(p)
                if not isinstance(data, dict):
                    continue
                host = str(data.get("print_host") or "").strip()
                text = (str(data.get("inherits", "")) + " " + str(data.get("name", "")) + " " + p.stem).lower()
                if host and ("anycubic" in text or "kobra" in text):
                    host = host.replace("http://", "").replace("https://", "").split("/")[0].split(":")[0]
                    out.append((data.get("name", p.stem), host, data.get("inherits", "")))
    return out


# --- hook side --------------------------------------------------------------------------------------------------

def take_job(gcode_path, jobs_dir):
    """Copy OrcaSlicer's temporary G-code into the jobs folder under its final name. Returns the copy's path."""
    src = Path(gcode_path)
    final = os.environ.get("SLIC3R_PP_OUTPUT_NAME") or src.name
    name = Path(final).name
    for suffix in (".gcode.3mf",):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)] + ".gcode"
    if not name.lower().endswith(".gcode"):
        name += ".gcode"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = Path(jobs_dir) / ("incoming_%s" % stamp) / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest
