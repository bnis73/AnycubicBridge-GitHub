# Anycubic Bridge for OrcaSlicer 1.0.0-beta.1

**First public beta.** Print from OrcaSlicer to Anycubic **Kobra S1** and **Kobra S1 Max** over your local network,
with the real **ACE Pro / ACE 2 Pro** filament colours shown directly in OrcaSlicer.

Free and open source under the MIT License. No advertising, no subscription, no account, no cloud and no telemetry.

> **Beta.** Printing is verified on a Kobra S1 with ACE Pro and a Kobra S1 Max with ACE 2 Pro (upload, print start,
> multi-colour ACE mapping, pause / resume / cancel, light, changed temperatures). Some features are not yet tried on
> a printer – see below and [Verified features](docs/Verified_features.md). Please report your results.

## Highlights

### Printers and ACE
- **Kobra S1** and **Kobra S1 Max** in LAN mode.
- **ACE Pro** and **ACE 2 Pro**, one or two units: **4 and 8 slots**. External spool for single-filament jobs.
- Each slot shows the printer's own data: material, exact colour, RFID or manual (with SKU), remaining % when known.
  Missing values are shown as *unknown* – never guessed.

### OrcaSlicer filament sync
- OrcaSlicer's own **Synchronize filament list from AMS** button fetches the real ACE colours and materials of the
  selected printer, through a small local service on `127.0.0.1`. **OrcaSlicer is not modified.**
- The colours are already loaded when OrcaSlicer starts; switching printers in OrcaSlicer switches the colours.
- OrcaSlicer's **Print** button (and *Export G-code*) opens the job in Anycubic Bridge's **Set & Send**.
- *Color only* sync mode keeps your own filament presets and calibrations.

### Set & Send
- **Automatic mapping** of every filament to an ACE slot by material and nearest colour. Sending is refused for an
  invalid mapping (no slot, empty or not-ready slot, wrong material).
- **Temperature adjustments** after slicing: nozzle per filament for the first and other layers, bed, chamber
  (S1 Max). Written into a verified copy – the original G-code is never changed. Values above the printer's limits
  are refused.
- **Bed levelling** and the other print options the printer reports (flow calibration, vibration compensation,
  timelapse). Options the printer does not support are not shown.
- Speed mode, fan overrides, finish notification, material profiles with per-printer values.
- **Every print needs your explicit confirmation.**

### Direct LAN printing and monitoring
- Upload and print start over the printer's LAN mode (the same interface Anycubic Slicer Next uses).
- State, temperatures, progress, remaining time, firmware; pause, resume, cancel, light.
- Printer discovery on the network, or add a printer by IP address.

### Privacy and safety
- Talks only to your printers and to OrcaSlicer on the same PC. No internet access, no telemetry, no stored passwords.
- The Anycubic client certificate is **not** included; it is read from your own Anycubic Slicer Next installation.
- No firmware commands, no firmware updates, no bypassing of printer safety functions.
- *Settings → Save anonymized log…* for bug reports.

## Downloads

| File | Description |
|---|---|
| `AnycubicBridge-1.0.0-beta.1-Setup.exe` | Installer for the current user (no administrator rights). Also the uninstaller |
| `AnycubicBridge-1.0.0-beta.1-Portable.zip` | Portable version – unzip and run `AnycubicBridge.exe` |
| `SHA256SUMS.txt` | SHA-256 checksums |

Both packages include everything needed (Python, Qt and all libraries). **No Python installation is required.**
The files are not code-signed; verify the checksums (`Get-FileHash <file> -Algorithm SHA256`).

**Requirements:** Windows 10/11 64-bit · LAN mode on the printer · Anycubic Slicer Next installed on the same PC (for
its client certificate) · OrcaSlicer 2.x (2.5 or newer recommended).

**Install:** close OrcaSlicer, run the Setup EXE, keep *OrcaSlicer integration* and *Start with Windows* on, then add
your printers. See [Installation](docs/Installation.md).

## Verification status

| Verified on physical printers | Not yet verified on a physical printer |
|---|---|
| Kobra S1 + ACE Pro (fw 2.7.2.7), Kobra S1 Max + ACE 2 Pro (fw 2.7.1.4) | 8 slots (two ACE units) |
| Connection, login, state, temperatures, firmware | External spool |
| ACE slots: material, colour, RFID/manual, SKU | Print options (levelling, flow calibration, vibration compensation, timelapse) |
| ACE colours in OrcaSlicer 2.5.3 (sync, preload, printer switch), *Print* → Set & Send | Speed mode, fan overrides |
| Upload and print start, multi-colour printing with the ACE mapping | Export-G-code hook from OrcaSlicer's own window |
| Pause / resume / cancel, light, changed temperatures |  |

Automatic tests: 69 (including real ACE answers recorded from the printers above). The installer was tested with an
isolated user profile (install, OrcaSlicer integration, uninstall, presets restored); not on a separate clean
Windows installation.

## Known limitations

- **Cloud mode is not supported.** LAN mode only; cloud support is planned for a future release.
- The printer accepts one LAN client at a time – close the printer tab in Anycubic Slicer Next.
- In an open OrcaSlicer, an ACE change needs one click on the sync button (OrcaSlicer has no push interface).
- OrcaSlicer 2.4.2 may block switching between an S1 and an S1 Max – use 2.5 or newer.
- On uninstall, OrcaSlicer presets get all their original values back; the files are re-written, so whitespace may
  differ from the original file (a backup of each original is kept).
- Windows only. Other Anycubic printers are not supported.

Full list: [Supported printers and limitations](docs/Supported_printers_and_limitations.md).

## Feedback

Please open an issue with an **anonymized** log. Physical test reports (printer, firmware, what you tried, result)
are especially welcome.

*Not affiliated with, endorsed by or supported by Anycubic or the OrcaSlicer project. Anycubic, Kobra and ACE are
trademarks of Anycubic.*
