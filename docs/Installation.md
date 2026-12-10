# Installation

Anycubic Bridge runs on **Windows 10 and Windows 11 (64-bit)**. Both packages contain everything the program needs
(Python, Qt and the other libraries). You do not need to install Python.

| Package | For whom |
|---|---|
| `AnycubicBridge-1.0.0-beta.1-Setup.exe` | Most users. Installs for the current user, adds the OrcaSlicer integration, a Start menu entry and (optionally) start with Windows. Also the uninstaller |
| `AnycubicBridge-1.0.0-beta.1-Portable.zip` | Users who do not want an installer. Unzip and run `AnycubicBridge.exe` |

## Before you install

| You need | Why |
|---|---|
| Anycubic Kobra S1 or Kobra S1 Max on the same network as the PC | Everything happens on your local network |
| **LAN mode** switched on at the printer | See [LAN mode](LAN_mode.md) |
| **Anycubic Slicer Next** installed on the same PC | The printer only accepts clients that present Anycubic Slicer Next's client certificate. Anycubic Bridge reads it from your installation and does not ship it |
| OrcaSlicer 2.x (2.5 or newer recommended) | For slicing. The ACE filament sync needs OrcaSlicer's Moonraker printer agent (2.4 or newer) |

## Check the download

Every release has a `SHA256SUMS.txt`. In PowerShell:

```powershell
Get-FileHash .\AnycubicBridge-1.0.0-beta.1-Setup.exe -Algorithm SHA256
```

The hash must be the same as the line for that file in `SHA256SUMS.txt`.

The files are **not code-signed** (this is a free project without a signing certificate). Windows SmartScreen may
therefore show *"Windows protected your PC"*. Choose **More info → Run anyway** only if the checksum matches.

## Install with the Setup EXE

1. **Close OrcaSlicer.** OrcaSlicer writes its settings when it closes and would overwrite the changes.
2. Run `AnycubicBridge-1.0.0-beta.1-Setup.exe`. No administrator rights are needed.
3. Keep the suggested choices:
   - Folder: `%LOCALAPPDATA%\Programs\AnycubicBridge`.
   - **Add the OrcaSlicer integration: post-processing script and ACE filament sync** – on.
   - **Start Anycubic Bridge with Windows in the tray** – on (then the ACE colours are ready whenever OrcaSlicer
     opens).
   - Desktop shortcut – optional.
4. Press **Install**.
5. Start Anycubic Bridge from the Start menu and add your printers (**Find printers** or **Add printer**).

What the installer changes is listed in [OrcaSlicer configuration](OrcaSlicer_configuration.md#what-is-changed-on-your-pc).

### Silent installation

```powershell
.\AnycubicBridge-1.0.0-beta.1-Setup.exe --silent
```

Options: `--dir <folder>`, `--no-orca` (no OrcaSlicer integration), `--no-autostart`, `--desktop`.

## Use the Portable ZIP

1. Unzip `AnycubicBridge-1.0.0-beta.1-Portable.zip` to a folder you keep, e.g. `D:\Tools\AnycubicBridge`.
2. Run `AnycubicBridge.exe`.
3. Set up OrcaSlicer from the program (close OrcaSlicer first):
   - *Settings → OrcaSlicer integration → Install into OrcaSlicer* (post-processing script).
   - The **OrcaSlicer** button in the toolbar (ACE filament sync).

Notes for the portable version:
- The post-processing script in OrcaSlicer points to the folder where `AnycubicBridge.exe` was when you pressed
  *Install into OrcaSlicer*. If you move the folder, press it again.
- Settings and logs are still kept in your user profile (`%APPDATA%\AnycubicBridge` and
  `%LOCALAPPDATA%\AnycubicBridge`), not in the program folder.
- *Start with Windows* is available in Settings.
- Before you delete the folder: close OrcaSlicer and press *Settings → Remove from OrcaSlicer* and *OrcaSlicer →
  Remove link*, so OrcaSlicer gets its original settings back.

## Update

Close Anycubic Bridge and OrcaSlicer and run the new Setup EXE. Your printers, settings and material profiles are
kept.

## Uninstall

*Windows Settings → Apps → Installed apps → Anycubic Bridge → Uninstall* (or run `uninstall.exe` in the program
folder). Close OrcaSlicer first.

- The post-processing script is removed from your OrcaSlicer process presets.
- Linked OrcaSlicer printer presets get their original host type, agent and address back. (The preset file is
  re-written, so its whitespace can differ slightly; a copy of the original file is kept in
  `%APPDATA%\AnycubicBridge\orca_backup`.)
- *Start with Windows* and the shortcuts are removed.
- You are asked whether your Anycubic Bridge settings should be deleted as well (default: keep them).
- Your OrcaSlicer filament presets, process presets, calibrations and projects are never touched.
