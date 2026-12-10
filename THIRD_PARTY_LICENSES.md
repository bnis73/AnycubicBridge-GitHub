# Third-party licences

Anycubic Bridge itself is released under the **MIT License** (see [LICENSE](LICENSE)). The Windows packages also
contain the third-party components below. Their licence texts are in the [`licenses/`](licenses) folder of this
repository and in the `licenses` folder of the installed program.

## Bundled in the Windows packages (Setup EXE and Portable ZIP)

| Component | Version | Licence | Use | Licence text |
|---|---|---|---|---|
| Python | 3.10 | PSF License Agreement (includes OpenSSL, libffi, SQLite, Tcl/Tk notices) | Runtime, embedded by PyInstaller | `Python_LICENSE.txt` |
| Qt for Python: PySide6-Essentials, shiboken6 | 6.12.1 | LGPL-3.0-only (chosen from LGPL-3.0 / GPL-2.0 / GPL-3.0) | User interface | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| Qt 6 (Core, Gui, Widgets, Network, Svg) | 6.12 | LGPL-3.0-only | Through PySide6 | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| paho-mqtt | 2.2.0 | EPL-2.0 or EDL-1.0 (BSD-3-Clause) | MQTT client for the printer's LAN mode | `paho-mqtt_*.txt` |
| cryptography | 51.0.1 | Apache-2.0 or BSD-3-Clause | AES for the LAN handshake, certificate handling | `cryptography_*.txt` |
| OpenSSL (inside cryptography and Python) | 3.x / 1.1 | Apache-2.0 / OpenSSL licence | TLS | `cryptography_LICENSE.APACHE.txt`, `Python_LICENSE.txt` |
| cffi | 2.1.1 | MIT-0 | Dependency of cryptography | `cffi_LICENSE.txt` |
| pycparser | 3.11 | BSD-3-Clause | Dependency of cffi | `pycparser_LICENSE.txt` |
| PyInstaller bootloader | 6.22.3 | GPL-2.0 with the bootloader exception | Starts the EXE; the exception allows any licence for the bundled program | `PyInstaller_COPYING.txt` |
| Tcl/Tk (Setup EXE only) | 8.6 | Tcl/Tk licence (BSD-style) | Installer window | `Tcl-Tk_license.terms.txt` |
| Microsoft Visual C++ runtime DLLs | 14.x | Microsoft Visual C++ Redistributable licence | Required by Python and Qt | – (redistributable files) |

**LGPL compliance (Qt / PySide6).** Qt and PySide6 are used unmodified and linked dynamically. Their DLLs and `.pyd`
files are ordinary files in the program folder (`_internal\PySide6`) and can be replaced by the user with compatible
builds. The source code of Qt is available at https://code.qt.io/ and the source code of PySide6 at
https://code.qt.io/cgit/pyside/pyside-setup.git/. The source code of Anycubic Bridge is this repository.

## Not bundled: read from the user's own installation

**Anycubic Slicer Next** (Anycubic): the printer only accepts MQTT clients that present the client certificate
(CN=AnycubicSlicer) contained in Anycubic Slicer Next. Anycubic Bridge **does not contain or distribute** this
certificate or its key. On the user's request it reads them from the user's own installation (`cloud_mqtt.dll`) into
the user's own profile.

## Build and test tools (not distributed)

PyInstaller (GPL-2.0 with bootloader exception), pytest (MIT), setuptools (MIT).

## Protocol knowledge: credits

No source code from the projects below is included in Anycubic Bridge. They were read to learn facts about the
printer's LAN protocol (endpoints, message fields, values). The implementation was written independently and checked
against strings in Anycubic Slicer Next 2.0.0.7 and against real printers.

- **kobracontrol** – bloodf – https://github.com/bloodf/kobracontrol
  - LAN handshake (`/info`, `/ctrl`, signature, AES)
  - MQTT topics, print start payload
  - ACE `multiColorBox`, state names
- **u1control** – bloodf – https://github.com/bloodf/u1control ("Set & Send" window idea)
- **anycubic_ha_local** – Chris Fore – https://github.com/chrisfore/anycubic_ha_local
  - Upload headers, units (remain_time in minutes)
- **anycubic-orca-plugin** – ianloic – https://github.com/ianloic/anycubic-orca-plugin
  - OrcaSlicer integration approaches
- **OrcaSlicer** – https://github.com/OrcaSlicer/OrcaSlicer – its Moonraker printer agent and filament sync were
  studied to make the ACE filament sync compatible with an unmodified OrcaSlicer.
- **Kobralink** and **KX-Bridge**: public notes on `ams_box_mapping` and empty-slot handling.
- Anycubic Wiki, "LAN mode" guide for the Kobra S1: user-facing steps for turning on LAN mode.

## Trademarks

Anycubic, Kobra and ACE are trademarks of Anycubic. OrcaSlicer is a trademark of its owners. This project is not
affiliated with, endorsed by or supported by Anycubic or the OrcaSlicer project.
