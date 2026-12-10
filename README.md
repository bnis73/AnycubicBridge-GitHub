# Anycubic Bridge for OrcaSlicer

**Print from OrcaSlicer to Anycubic Kobra S1 and Kobra S1 Max printers over your local network – with the ACE Pro /
ACE 2 Pro filament colours shown directly in OrcaSlicer.**

Free and open source (MIT). No advertising, no subscription, no account, no cloud and no telemetry.

> **Beta (1.0.0-beta.1).** Verified on a Kobra S1 with ACE Pro and a Kobra S1 Max with ACE 2 Pro: connection, state,
> ACE, the ACE colours in OrcaSlicer, upload and print start, multi-colour printing with the ACE mapping, pause /
> resume / cancel, light and changed temperatures. Some features are not yet tried on a printer (8 slots with two ACE
> units, external spool, print options, speed mode, fans). See [Verified features](docs/Verified_features.md).

![Anycubic Bridge main window (example printer names and addresses)](docs/screenshots/app_main_window.png)

## Features

- **Direct LAN printing** to Kobra S1 / S1 Max using the printer's own LAN mode – the same interface Anycubic Slicer
  Next uses.
- **ACE Pro and ACE 2 Pro**, one or two units (4 or 8 slots): material, exact colour, RFID or manual, remaining %.
- **ACE filament sync into OrcaSlicer:** OrcaSlicer's own *Synchronize filament list from AMS* button fetches the real
  colours and materials of the selected printer. The colours are already there when OrcaSlicer opens. OrcaSlicer is
  not modified.
- **Set & Send window** for every job:
  - **automatic filament mapping** by material and nearest colour, with checks for wrong material, empty or
    not-ready slots;
  - **bed levelling** and the other print options the printer reports (flow calibration, vibration compensation,
    timelapse);
  - **temperature adjustments** after slicing: nozzle per filament for the first and other layers, bed, chamber
    (S1 Max). Written into a *copy* of the G-code – the original is never changed;
  - speed mode, fans, finish notification.
- **Monitoring:** state, temperatures, progress, remaining time, firmware; pause, resume, cancel, light.
- **Material profiles** (PLA, PLA Matte, PLA HS, PETG, ABS, ASA, TPU), editable, with per-printer overrides.
- **Safe by design:** never prints without your explicit confirmation, refuses invalid mappings, never changes
  firmware or safety limits.
- **Anonymized log export** for bug reports.
- Dark and light theme.

![Set & Send](docs/screenshots/app_set_and_send.png)

## Download

From the Releases page of this repository:

| File | |
|---|---|
| `AnycubicBridge-1.0.0-beta.1-Setup.exe` | Installer (per user, no administrator rights) |
| `AnycubicBridge-1.0.0-beta.1-Portable.zip` | Portable version |
| `SHA256SUMS.txt` | Checksums |

Python is **not** required – everything is included.

## Quick start

1. Switch **LAN mode** on at the printer ([LAN mode](docs/LAN_mode.md)).
2. Install **Anycubic Slicer Next** on the same PC (the printer requires its client certificate; Anycubic Bridge reads
   it from your installation and never ships it).
3. **Close OrcaSlicer** and run the Setup EXE. Keep *OrcaSlicer integration* and *Start with Windows* on.
4. Open Anycubic Bridge → **Find printers** (or **Add printer** with the IP address).
5. In OrcaSlicer press the sync button under **Filament**, slice, and press **Print**. Set & Send opens; check and
   press **Send and print**.

## Documentation

| | |
|---|---|
| [Installation](docs/Installation.md) | Setup, portable, update, uninstall |
| [User manual](docs/User_manual.md) | Printers, Set & Send, materials, settings |
| [OrcaSlicer configuration](docs/OrcaSlicer_configuration.md) | What is set up in OrcaSlicer and how to undo it |
| [ACE filament sync](docs/ACE_filament_sync.md) | ACE colours in OrcaSlicer |
| [LAN mode](docs/LAN_mode.md) | Printer and network set-up |
| [Troubleshooting](docs/Troubleshooting.md) | Common problems, logs |
| [Supported printers and limitations](docs/Supported_printers_and_limitations.md) | What works, what does not |
| [Verified features](docs/Verified_features.md) | What is verified on real printers and what is not |
| [Technical documentation](docs/Technical_documentation.md) | Architecture and protocol |
| [Building from source](docs/Building.md) | Development, tests, packaging |

## Supported

| | |
|---|---|
| Printers | Anycubic Kobra S1, Kobra S1 Max (LAN mode) |
| Filament systems | ACE Pro, ACE 2 Pro; 1 or 2 units (4/8 slots); external spool |
| Slicer | OrcaSlicer 2.x (2.5+ recommended) |
| OS | Windows 10/11 64-bit |

**Not supported in this release:** cloud mode (planned for a future release), other printer models, macOS/Linux
packages. See [limitations](docs/Supported_printers_and_limitations.md).

## Privacy

Anycubic Bridge only talks to the printers on your local network and to OrcaSlicer on the same PC (`127.0.0.1`). It
never contacts the internet, stores no passwords and collects no data. See [NOTICE](NOTICE.md) and
[SECURITY](SECURITY.md).

## Contributing

Bug reports and pull requests are welcome – see [CONTRIBUTING](CONTRIBUTING.md). Please attach an **anonymized** log
(*Settings → Save anonymized log…*).

## Licence

[MIT](LICENSE). Bundled third-party components keep their own licences (Qt/PySide6: LGPL-3.0, paho-mqtt:
EPL-2.0/EDL-1.0, and others) – see [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) and [`licenses/`](licenses).

This project is not affiliated with, endorsed by or supported by Anycubic or the OrcaSlicer project. Anycubic, Kobra
and ACE are trademarks of Anycubic.
