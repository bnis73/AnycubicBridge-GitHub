"""Anycubic Bridge Setup: installs, updates and uninstalls the program for the current Windows user.

No administrator rights: the program goes to %LOCALAPPDATA%\\Programs\\AnycubicBridge, shortcuts to the user's Start
menu, the uninstall entry to HKCU. Built into one EXE by build.py with the program as payload.zip.

  AnycubicBridge-Setup.exe                 interactive install
  AnycubicBridge-Setup.exe --silent        install with defaults (Orca integration on), no windows
  AnycubicBridge-Setup.exe --no-orca       do not touch OrcaSlicer
  AnycubicBridge-Setup.exe --no-autostart  do not start Anycubic Bridge with Windows
  AnycubicBridge-Setup.exe --dir <path>    install somewhere else
  uninstall.exe --uninstall [--silent] [--remove-data]
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

APP = "Anycubic Bridge"
APP_ID = "AnycubicBridge"
EXE = "AnycubicBridge.exe"
VERSION = "1.0.0-beta.1"
PUBLISHER = "Anycubic Bridge contributors (not Anycubic)"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % APP_ID
NO_WINDOW = 0x08000000


TXT = {
    "title": "Install Anycubic Bridge",
    "intro": "Anycubic Bridge sends G-code from OrcaSlicer to Anycubic Kobra S1 / S1 Max over your local network.\n\n"
              "It is installed for your user only – no administrator rights are needed. No telemetry, no cloud.",
    "folder": "Install folder:",
    "orca": "Add the OrcaSlicer integration: post-processing script and ACE filament sync\n"
             "(your Anycubic printer presets in OrcaSlicer are linked to Anycubic Bridge; a backup is made)",
    "desktop": "Desktop shortcut",
    "install": "Install",
    "cancel": "Cancel",
    "close": "Close",
    "start": "Start Anycubic Bridge now",
    "autostart": "Start Anycubic Bridge with Windows in the tray (recommended: the ACE colours are ready in OrcaSlicer)",
    "running": "Anycubic Bridge is running. Close it (also in the system tray) and try again.",
    "close_q": "Anycubic Bridge is running and must be closed to be updated.\n\nClose Anycubic Bridge now and continue? "
                "Printers and running prints are not affected.",
    "done": "Anycubic Bridge %s is installed.",
    "orca_result": "OrcaSlicer: ",
    "orca_running": "OrcaSlicer is running – restart OrcaSlicer afterwards so it loads the change.",
    "failed": "Installation failed: %s",
    "un_q": "Uninstall Anycubic Bridge?\n\nThe OrcaSlicer integration is removed as well and your OrcaSlicer printer "
             "presets get their original printer addresses back. Close OrcaSlicer first.",
    "un_data": "Also delete settings, printer list, material profiles and job copies?",
    "un_done": "Anycubic Bridge has been uninstalled.",
}


def t(k):
    return TXT[k]


def default_dir():
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / APP_ID


def start_menu():
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def desktop():
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True, creationflags=NO_WINDOW, timeout=20).stdout.strip()
        if out:
            return Path(out)
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / "Desktop"


def payload():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / "payload.zip"


def app_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % EXE, "/NH"], capture_output=True, text=True,
                             creationflags=NO_WINDOW, timeout=20).stdout
        return EXE.lower() in out.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def close_app(timeout=10):
    """Ask the running Anycubic Bridge to close (WM_CLOSE), then end it if it is still there. The printers are not
    affected: a running print continues on the printer."""
    import time
    subprocess.run(["taskkill", "/IM", EXE], capture_output=True, creationflags=NO_WINDOW, timeout=20)
    end = time.time() + timeout
    while app_running() and time.time() < end:
        time.sleep(0.5)
    if app_running():
        subprocess.run(["taskkill", "/F", "/IM", EXE], capture_output=True, creationflags=NO_WINDOW, timeout=20)
        time.sleep(1)
    return not app_running()


def make_shortcut(lnk, target, icon=None, args=""):
    lnk.parent.mkdir(parents=True, exist_ok=True)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:ACB_LNK);$s.TargetPath=$env:ACB_TARGET;"
          "$s.Arguments=$env:ACB_ARGS;$s.WorkingDirectory=$env:ACB_WD;$s.IconLocation=$env:ACB_ICON;$s.Save()")
    env = dict(os.environ, ACB_LNK=str(lnk), ACB_TARGET=str(target), ACB_ARGS=args, ACB_WD=str(Path(target).parent),
               ACB_ICON=str(icon or target))
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], env=env,
                   creationflags=NO_WINDOW, check=True, timeout=60)


def register(dest, size_kb):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        vals = {"DisplayName": APP, "DisplayVersion": VERSION, "Publisher": PUBLISHER,
                "InstallLocation": str(dest), "DisplayIcon": str(dest / EXE),
                "UninstallString": '"%s" --uninstall' % (dest / "uninstall.exe"),
                "QuietUninstallString": '"%s" --uninstall --silent' % (dest / "uninstall.exe"),
                "URLInfoAbout": "https://github.com/", "Comments": "Local LAN bridge OrcaSlicer -> Anycubic Kobra S1"}
        for name, v in vals.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, v)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, int(size_kb))


def unregister():
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass


def installed_dir():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            return Path(winreg.QueryValueEx(k, "InstallLocation")[0])
    except OSError:
        return None


def run_app(dest, *args, timeout=120):
    r = subprocess.run([str(dest / EXE), *args], capture_output=True, text=True, creationflags=NO_WINDOW, timeout=timeout)
    return r.returncode, (r.stdout + r.stderr).strip()


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(dest=None):
    """Per-user Run value starting the app in the tray; dest None removes it."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if dest:
            winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, '"%s" --tray' % (Path(dest) / EXE))
        else:
            try:
                winreg.DeleteValue(k, APP_ID)
            except FileNotFoundError:
                pass


def install(dest, orca=True, desk=False, log=print, autostart=True):
    dest = Path(dest)
    if app_running():
        raise RuntimeError(t("running"))
    zf = zipfile.ZipFile(payload())
    if dest.exists():                                  # update: replace the program files, never user data
        for child in dest.iterdir():
            if child.name.lower() == "uninstall.exe":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    dest.mkdir(parents=True, exist_ok=True)
    log("…")
    zf.extractall(dest)
    me = Path(sys.executable)
    if getattr(sys, "frozen", False):
        shutil.copy2(me, dest / "uninstall.exe")
    size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) // 1024
    exe = dest / EXE
    make_shortcut(start_menu() / (APP + ".lnk"), exe)
    if desk:
        make_shortcut(desktop() / (APP + ".lnk"), exe)
    register(dest, size)
    if installed_dir() is None or Path(installed_dir()) != dest:
        raise RuntimeError("Windows uninstall entry could not be written (HKCU %s)" % UNINSTALL_KEY)
    set_autostart(dest if autostart else None)
    notes = []
    if orca:
        code, out = run_app(dest, "--orca-install")
        notes.append(t("orca_result") + (out or str(code)))
    return notes


def uninstall(dest, remove_data=False):
    dest = Path(dest)
    if (dest / EXE).exists():
        try:
            run_app(dest, "--orca-uninstall")
        except (OSError, subprocess.SubprocessError):
            pass
    set_autostart(None)
    for lnk in (start_menu() / (APP + ".lnk"), desktop() / (APP + ".lnk")):
        try:
            lnk.unlink()
        except FileNotFoundError:
            pass
    unregister()
    if remove_data:
        for env in ("APPDATA", "LOCALAPPDATA"):
            root = os.environ.get(env)
            if root:
                shutil.rmtree(Path(root) / APP_ID, ignore_errors=True)
    # This EXE lives in dest, so it and the then empty folder are removed by a short-lived cmd after we exit.
    # Plain rmdir (not /s): if a new installation has already been put in the folder, it is left alone.
    for child in dest.iterdir() if dest.exists() else []:
        if child.name.lower() == "uninstall.exe":
            continue
        shutil.rmtree(child, ignore_errors=True) if child.is_dir() else child.unlink(missing_ok=True)
    subprocess.Popen('cmd /c ping -n 3 127.0.0.1 >nul & del /q "%s" & rmdir "%s"' % (dest / "uninstall.exe", dest),
                     creationflags=NO_WINDOW | 0x00000008,
                     close_fds=True, cwd=tempfile.gettempdir())


# -- GUI ----------------------------------------------------------------------------------------------------------

def gui_install(args):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    root = tk.Tk()
    root.title(t("title"))
    root.resizable(False, False)
    try:
        root.iconbitmap(str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icon.ico"))
    except tk.TclError:
        pass
    frm = ttk.Frame(root, padding=18)
    frm.grid()
    ttk.Label(frm, text="%s %s" % (APP, VERSION), font=("Segoe UI", 15, "bold")).grid(column=0, row=0, columnspan=3, sticky="w")
    ttk.Label(frm, text=t("intro"), wraplength=520, justify="left").grid(column=0, row=1, columnspan=3, sticky="w", pady=(8, 12))
    ttk.Label(frm, text=t("folder")).grid(column=0, row=2, sticky="w")
    dvar = tk.StringVar(value=str(args.dir or installed_dir() or default_dir()))
    ttk.Entry(frm, textvariable=dvar, width=58).grid(column=0, row=3, columnspan=2, sticky="we")
    ttk.Button(frm, text="…", width=3, command=lambda: dvar.set(filedialog.askdirectory() or dvar.get())).grid(column=2, row=3)
    ovar, dsk, svar = tk.BooleanVar(value=not args.no_orca), tk.BooleanVar(value=False), tk.BooleanVar(value=True)
    avar = tk.BooleanVar(value=not args.no_autostart)
    ttk.Checkbutton(frm, text=t("orca"), variable=ovar).grid(column=0, row=4, columnspan=3, sticky="w", pady=(10, 0))
    ttk.Checkbutton(frm, text=t("desktop"), variable=dsk).grid(column=0, row=5, columnspan=3, sticky="w")
    ttk.Checkbutton(frm, text=t("autostart"), variable=avar).grid(column=0, row=6, columnspan=3, sticky="w")
    ttk.Checkbutton(frm, text=t("start"), variable=svar).grid(column=0, row=7, columnspan=3, sticky="w")
    status = ttk.Label(frm, text="", wraplength=520, justify="left")
    status.grid(column=0, row=8, columnspan=3, sticky="w", pady=8)
    btns = ttk.Frame(frm)
    btns.grid(column=0, row=9, columnspan=3, sticky="e")

    def go():
        if app_running():
            if not messagebox.askyesno(APP, t("close_q")):
                return
            close_app()
        b_inst.state(["disabled"])
        root.config(cursor="watch")
        root.update()
        try:
            notes = install(dvar.get(), ovar.get(), dsk.get(), log=lambda s: (status.config(text=s), root.update()),
                            autostart=avar.get())
        except Exception as e:  # noqa: BLE001
            root.config(cursor="")
            b_inst.state(["!disabled"])
            messagebox.showerror(APP, t("failed") % e)
            return
        root.config(cursor="")
        messagebox.showinfo(APP, "\n\n".join([t("done") % VERSION] + notes))
        if svar.get():
            subprocess.Popen([str(Path(dvar.get()) / EXE)], close_fds=True, cwd=dvar.get())
        root.destroy()
    b_inst = ttk.Button(btns, text=t("install"), command=go)
    b_inst.grid(column=1, row=0, padx=(6, 0))
    ttk.Button(btns, text=t("cancel"), command=root.destroy).grid(column=0, row=0)
    root.mainloop()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--uninstall", action="store_true")
    p.add_argument("--silent", action="store_true")
    p.add_argument("--no-orca", action="store_true")
    p.add_argument("--desktop", action="store_true")
    p.add_argument("--no-autostart", action="store_true")
    p.add_argument("--remove-data", action="store_true")
    p.add_argument("--dir")
    args = p.parse_args()
    if args.uninstall:
        dest = Path(args.dir) if args.dir else (installed_dir() or Path(sys.executable).parent)
        if args.silent:
            uninstall(dest, args.remove_data)
            return 0
        from tkinter import messagebox, Tk
        r = Tk()
        r.withdraw()
        if not messagebox.askyesno(APP, t("un_q")):
            return 1
        data = args.remove_data or messagebox.askyesno(APP, t("un_data"), default="no")
        uninstall(dest, data)
        messagebox.showinfo(APP, t("un_done"))
        return 0
    if args.silent:
        try:
            for n in install(args.dir or installed_dir() or default_dir(), not args.no_orca, args.desktop, log=lambda s: None,
                             autostart=not args.no_autostart):
                print(n)
        except Exception as e:  # noqa: BLE001
            print(t("failed") % e, file=sys.stderr)
            return 1
        return 0
    gui_install(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
