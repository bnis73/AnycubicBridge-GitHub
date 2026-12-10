"""Build Anycubic Bridge for Windows.

  python build.py              tests, icon, program (PyInstaller onedir), Setup EXE, Portable ZIP, checksums
  python build.py --no-tests   skip pytest

Results in dist/ (nothing else is left there):
  AnycubicBridge-<ver>-Setup.exe      per-user installer (no administrator rights), also the uninstaller
  AnycubicBridge-<ver>-Portable.zip   the program folder; unzip anywhere and run AnycubicBridge.exe
  SHA256SUMS.txt                      SHA-256 checksums of both packages
Both contain everything needed to run (Python, Qt and the other libraries); no separate Python installation is needed.
The program folder is built in build/app/AnycubicBridge.
"""

import argparse
import hashlib
import re
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
sys.path.insert(0, str(SRC))
from acbridge import __version__  # noqa: E402

PY = sys.executable


def run(cmd, **kw):
    print("> " + " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def pyinstaller(*args, dist=DIST):
    run([PY, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", dist, "--workpath", BUILD, "--specpath", BUILD, *args])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-tests", action="store_true")
    a = ap.parse_args()
    if not a.no_tests:
        run([PY, "-m", "pytest", "-q", "tests"], cwd=ROOT)
    run([PY, ROOT / "tools" / "make_icon.py"])
    sep = ";" if os.name == "nt" else ":"
    # 1. the program
    pyinstaller("--name", "AnycubicBridge", "--windowed", "--onedir", "--icon", ROOT / "installer" / "icon.ico",
                "--paths", SRC, "--add-data", "%s%sacbridge/data" % (SRC / "acbridge" / "data", sep),
                "--version-file", write_version_file(),
                "--exclude-module", "tkinter", "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.QtQuick",
                SRC / "acbridge" / "__main__.py", dist=BUILD / "app")
    app = BUILD / "app" / "AnycubicBridge"
    trim(app / "_internal" / "PySide6")
    for f in ("LICENSE", "README.md", "THIRD_PARTY_LICENSES.md", "NOTICE.md", "CHANGELOG.md"):
        if (ROOT / f).exists():
            shutil.copy2(ROOT / f, app / f)
    shutil.copytree(ROOT / "licenses", app / "licenses", dirs_exist_ok=True)   # dependency licence texts
    run([app / "AnycubicBridge.exe", "--selftest"])
    # 2. installer payload and portable zip (same files; the portable zip has one top folder)
    payload = BUILD / "payload.zip"
    portable = BUILD / ("AnycubicBridge-%s-Portable.zip" % __version__)
    for z in (payload, portable):
        z.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for f in sorted(app.rglob("*")):
                if f.is_file():
                    rel = f.relative_to(app)
                    zf.write(f, rel if z == payload else Path("AnycubicBridge-%s" % __version__) / rel)
    # 3. the setup EXE (tkinter, one file, payload inside)
    setup_src = (ROOT / "installer" / "setup_main.py").read_text(encoding="utf-8")
    setup_src = re.sub(r'(?m)^VERSION = ".*"$', 'VERSION = "%s"' % __version__, setup_src)
    gen = BUILD / "setup_gen.py"
    gen.write_text(setup_src, encoding="utf-8")
    if DIST.exists():                                  # dist/ holds only this version's packages
        shutil.rmtree(DIST)
    pyinstaller("--name", "AnycubicBridge-%s-Setup" % __version__, "--onefile", "--windowed",
                "--icon", ROOT / "installer" / "icon.ico",
                "--add-data", "%s%s." % (payload, sep), "--add-data", "%s%s." % (ROOT / "installer" / "icon.ico", sep),
                "--exclude-module", "PySide6", gen)
    shutil.copy2(portable, DIST / portable.name)
    sums = []
    for f in sorted(DIST.iterdir()):
        if f.suffix in (".exe", ".zip"):
            sums.append("%s *%s" % (hashlib.sha256(f.read_bytes()).hexdigest(), f.name))
    (DIST / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="ascii", newline="\n")  # LF for sha256sum -c
    print("\nDone:")
    for f in sorted(DIST.iterdir()):
        print("  ", f.name)


def trim(qt):
    """Drop Qt parts a widgets app does not load: the 20 MB software-OpenGL fallback and foreign translations."""
    for f in ("opengl32sw.dll", "plugins/platforms/qdirect2d.dll", "plugins/platforms/qoffscreen.dll"):
        p = qt / f
        if p.exists():
            p.unlink()
    tr = qt / "translations"
    if tr.is_dir():
        for f in tr.iterdir():
            if not any(f.name.startswith(k) for k in ("qtbase_en", "qt_en")):
                f.unlink()


def write_version_file():
    nums = [int(x) for x in re.findall(r"\d+", __version__.split("-")[0])]     # 1.0.0-beta.1 -> 1.0.0.0
    v = tuple((nums + [0] * 4)[:4])
    p = BUILD / "version_info.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("""VSVersionInfo(
  ffi=FixedFileInfo(filevers=%(v)s, prodvers=%(v)s, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', 'Anycubic Bridge contributors'),
    StringStruct('FileDescription', 'Anycubic Bridge for OrcaSlicer'),
    StringStruct('FileVersion', '%(s)s'), StringStruct('InternalName', 'AnycubicBridge'),
    StringStruct('LegalCopyright', 'MIT License. Not made or supported by Anycubic.'),
    StringStruct('OriginalFilename', 'AnycubicBridge.exe'), StringStruct('ProductName', 'Anycubic Bridge'),
    StringStruct('ProductVersion', '%(s)s')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""" % {"v": v, "s": __version__}, encoding="utf-8")
    return p


if __name__ == "__main__":
    main()
