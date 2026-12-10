# Supported printers and known limitations

## Printers

| Printer | Model ID | Status in 1.0.0-beta.1 |
|---|---|---|
| Anycubic **Kobra S1** | 20025 | Supported. Verified with ACE Pro (firmware 2.7.2.7), including multi-colour printing |
| Anycubic **Kobra S1 Max** | 20029 | Supported. Verified with ACE 2 Pro (firmware 2.7.1.4), including multi-colour printing |
| Other Anycubic printers (Kobra 3, Kobra 3 Max, …) | – | **Not supported.** Their LAN mode may be similar, but nothing has been verified. See [CONTRIBUTING](../CONTRIBUTING.md) to add a model |

## ACE units

| Unit | Slots | Status |
|---|---|---|
| **ACE Pro** (ID 40001) | 4 | Verified on Kobra S1 (reading and printing) |
| **ACE 2 Pro** (ID 40002) | 4 | Verified on Kobra S1 Max (reading and printing) |
| Two units on one printer | 8 | Supported in the code, tests and simulator; **not yet verified** on a printer with two units |
| No ACE | External spool | Supported for single-filament jobs |

## Software

| Software | Version |
|---|---|
| Windows | 10 or 11, 64-bit |
| OrcaSlicer | 2.x for the export hook; 2.4 or newer for the ACE filament sync; **2.5 or newer recommended** (tested: 2.4.2, 2.5.3) |
| Anycubic Slicer Next | Must be installed for its client certificate (tested: 2.0.0.7) |

## Beta: what has and has not been tried on real printers

This is a **beta**. Read [Verified features](Verified_features.md) for the full table. In short:

- **Verified on physical printers:** connection and login, state, temperatures, firmware, ACE slots (material,
  colour, RFID/manual, SKU), the ACE colours in OrcaSlicer, OrcaSlicer's *Print* → Set & Send, upload and print start,
  multi-colour printing with the ACE mapping, pause / resume / cancel, light, changed temperatures.
- **Not yet verified on physical printers:** 8 slots with two ACE units, external spool, print options (levelling,
  flow calibration, vibration compensation, timelapse), speed mode, fans, the export hook from OrcaSlicer's window.
  These are implemented from verified sources and tested against the protocol simulator.

## Known limitations

| Limitation | Reason |
|---|---|
| **Cloud mode is not supported** | Anycubic Bridge uses LAN mode only. Cloud support is planned for a future release |
| One LAN client at a time | The printer accepts only one LAN connection. Close Anycubic Slicer Next's printer tab |
| Anycubic Slicer Next must be installed | The printer requires its client certificate, which may not be redistributed |
| ACE changes need one click in an open OrcaSlicer | OrcaSlicer only fetches filament data when its sync button is pressed; there is no way to push data into it |
| *Filament & Color* sync picks built-in filament presets | OrcaSlicer behaviour. Use *Color only* to keep your own |
| OrcaSlicer 2.4.2 may block switching between S1 and S1 Max | OrcaSlicer 2.4.2 does not reconnect when the printer changes. Fixed in 2.5 |
| The export hook could not be tested automatically | OrcaSlicer's command line does not run post-processing scripts. Use *Print* or *Open G-code…* if it fails |
| Whole-bed vs. adaptive mesh | Anycubic Slicer Next only sends auto levelling on/off; no verified field exists |
| Standby temperature | One nozzle; the ACE swaps filament in the same hotend |
| Power off after the print | No verified command in the LAN protocol |
| Chamber heating on the Kobra S1 | The Kobra S1 has no chamber heater (S1 Max only) |
| Layer height, walls, supports … | Need a new slice |
| ACE drying | The command exists but is not needed for printing and has not been tested, so it is left out |
| Camera stream | Not implemented |
| Firmware updates | Out of scope on purpose |
| Windows only | The program is written in Python/Qt and may run on macOS/Linux from source, but packages and tests are Windows only |
| Not code-signed | Free project without a signing certificate; verify the SHA-256 checksums |
