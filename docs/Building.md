# Building from source

## Requirements

- Windows 10/11, 64-bit
- Python **3.10** (64-bit) from python.org, including Tcl/Tk (needed for the installer window)
- Git (optional)

All Python dependencies are pinned in `requirements.txt`:

| Package | Version | Used for |
|---|---|---|
| PySide6-Essentials | 6.12.1 | User interface (Qt 6) |
| paho-mqtt | 2.2.0 | MQTT client for the printer's LAN mode |
| cryptography | 51.0.1 | AES handshake, certificate handling |
| pyinstaller | 6.22.3 | Packaging (build only) |
| pytest | 9.2.0 | Tests (build only) |

## Run from source

```powershell
py -3.10 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
$env:PYTHONPATH = "src"
.venv\Scripts\python -m acbridge                # the app
.venv\Scripts\python -m acbridge --simulator    # with three simulated printers, no hardware needed
```

## Tests

```powershell
.venv\Scripts\python -m pytest -q tests
```

The tests need no printer, no OrcaSlicer and no network: they use a private settings folder (`ACBRIDGE_HOME`), a
protocol simulator and recorded ACE answers from real printers (`tests/fixtures/ace_real_captures.json`).

## Build the release packages

```powershell
.venv\Scripts\python build.py
```

`build.py` runs the tests, builds the program with PyInstaller (one folder), checks it with `--selftest` and writes
to `dist\`:

| File | Content |
|---|---|
| `AnycubicBridge-<version>-Setup.exe` | Per-user installer and uninstaller (no administrator rights) |
| `AnycubicBridge-<version>-Portable.zip` | The program folder |
| `SHA256SUMS.txt` | SHA-256 of both |

The program folder (`build\app\AnycubicBridge`) contains `LICENSE`, `THIRD_PARTY_LICENSES.md` and the `licenses\`
folder with the licence texts of all bundled components.

`--no-tests` skips the tests. The version comes from `src/acbridge/__init__.py` (`__version__`).

## Screenshots

```powershell
.venv\Scripts\python tools\make_screenshots.py
```

Renders the program screenshots in `docs/screenshots/app_*.png` from the recorded ACE data with example printer
names and addresses. No printer and no network are used.

## Notes

- The PyInstaller bootloader is GPL-2.0 with an exception that allows bundling programs under any licence.
- Qt/PySide6 are LGPL-3.0 and stay as separate, replaceable DLLs in `_internal\PySide6` (not linked statically).
- Never add Anycubic's client certificate or any credential to the repository or the packages.
