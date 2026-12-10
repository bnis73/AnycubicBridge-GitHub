# Changelog

All notable changes are listed here. The project follows [Semantic Versioning](https://semver.org/).

## 1.0.0-beta.1 – 2026-12-10

First public release (beta).

### Printing over LAN
- Direct LAN printing to Anycubic Kobra S1 and Kobra S1 Max in LAN mode (HTTP handshake, MQTT over TLS, file upload,
  `print/start`), using the client certificate read from the user's own Anycubic Slicer Next installation.
- Monitoring: state, temperatures, progress, remaining time, firmware; pause, resume, cancel, light, speed mode.
- Printer discovery (SSDP), manual IP, import of printer addresses from OrcaSlicer.

### ACE
- ACE Pro and ACE 2 Pro, one or two units (4 or 8 slots): material, exact colour, multi-colour filaments, RFID/manual
  with SKU, remaining % when known, slot state. Missing values are shown as unknown and never guessed.
- Automatic filament mapping by material and nearest colour. Printing is refused for an invalid mapping (no slot,
  empty or not-ready slot, wrong material, multi-colour job on the external spool).

### OrcaSlicer integration (OrcaSlicer itself is not modified)
- ACE filament sync: a local Moonraker-compatible service on `127.0.0.1` lets OrcaSlicer's own *Synchronize filament
  list from AMS* button fetch the real ACE colours and materials. Colours are preloaded while OrcaSlicer is closed.
- OrcaSlicer's **Print** button and the *Export G-code* post-processing script open the job in Set & Send. OrcaSlicer
  can never start a print by itself.
- Linking/unlinking of printer presets with backups; original settings restored on unlink and uninstall.
- ACE status page in OrcaSlicer's Device tab.

### Set & Send
- Print options gated by the printer's reported features (auto bed levelling, flow calibration, vibration
  compensation, timelapse).
- Temperature adjustments after slicing (nozzle per filament for first/other layers, bed, chamber on S1 Max) in a
  verified copy of the G-code; the original is never changed. Fans, speed mode, optional speed/flow %.
- Material profiles with per-printer overrides.
- Explicit confirmation before every print.

### Packaging, privacy and documentation
- Per-user Setup EXE (no administrator rights, also the uninstaller) and Portable ZIP; no Python installation needed;
  SHA-256 checksums.
- Start with Windows in the tray (optional).
- *Settings → Save anonymized log…* / `--export-log`: log copy without IP/MAC addresses, serial numbers, IDs, tokens,
  credentials, e-mail addresses, user/computer/printer names or personal paths.
- No telemetry, no internet access, no stored passwords, no bundled Anycubic certificate.
- MIT licence; licence texts of all bundled components included.
- English user interface and documentation.

### Verification status
- Verified on physical printers (Kobra S1 + ACE Pro, Kobra S1 Max + ACE 2 Pro): connection, state, ACE, ACE sync in
  OrcaSlicer 2.5.3, OrcaSlicer Print → Set & Send, upload and print start, multi-colour printing with the ACE mapping,
  pause / resume / cancel, light, changed temperatures.
- **Not yet verified on a physical printer:** 8 slots (two ACE units), external spool, print options (levelling, flow
  calibration, vibration compensation, timelapse), speed mode, fans, the export hook from OrcaSlicer's window. See
  [docs/Verified_features.md](docs/Verified_features.md).
