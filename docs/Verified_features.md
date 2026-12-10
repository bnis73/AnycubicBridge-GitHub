# Verified features

Status for version 1.0.0-beta.1, 10 December 2026.

Printers used by the maintainer:
- Kobra S1 Max, firmware 2.7.1.4, with ACE 2 Pro
- two Kobra S1, firmware 2.7.2.7, with ACE Pro.

Two rounds of physical tests:
1. **Reading** (connection, state, ACE, ACE colours in OrcaSlicer), with a test script that refused every command
   other than `info/query` and `multiColorBox/getInfo`.
2. **Printing** (10 December 2026, by the maintainer at the printers): on a Kobra S1 with ACE Pro and on the Kobra S1
   Max with ACE 2 Pro, upload and print start, multi-colour printing with the ACE mapping, pause / resume / cancel,
   light, and changed temperatures were tried and **worked**.

Not yet tried on a printer: see the rows marked "–" in the Physical column below (e.g. 8 slots with two ACE units,
external spool, print options, speed mode, fans).

## Where is each part verified?

| Level | Meaning |
|---|---|
| **Source** | The field or command exists in at least one open source that has run against real printers (kobracontrol, anycubic_ha_local) and/or as a string in Anycubic Slicer Next 2.0.0.7; for OrcaSlicer, in OrcaSlicer's own source code |
| **Test** | Covered by automatic tests (`pytest`, 69 tests, 11 of them on real ACE answers from the maintainer's printers) |
| **Simulator** | Run end to end against the local simulator (our own implementation of the protocol – not a printer) |
| **Physical** | Tried on the maintainer's printers (10 December 2026: reading, then printing) |

| Feature | Source | Test | Simulator | Physical |
|---|---|---|---|---|
| Handshake `/info` + `/ctrl` (signature, AES) | ✔ | ✔ | ✔ | ✔ 3 printers |
| Client certificate read from Anycubic Slicer Next (key matches certificate) | ✔ (local file checked) | – | – | ✔ accepted by the printers |
| MQTT over TLS, topics, acknowledgements | ✔ | – | ✔ | ✔ |
| State: status, temperatures, firmware | ✔ | ✔ | ✔ | ✔ (idle) |
| Progress and remaining time while printing | ✔ | ✔ | ✔ | ✔ S1 + S1 Max |
| SSDP discovery | ✔ (kobracontrol) | – | – | ✔ (3 printers found) |
| Feature flags `*_support` control the options shown | ✔ | – | ✔ | – |
| ACE units: ACE Pro (40001), ACE 2 Pro (40002), 4 slots | ✔ | ✔ | ✔ | ✔ |
| ACE slots: material, exact colour (RGB/HEX), color_group, RFID/manual + SKU, % | ✔ | ✔ | ✔ | ✔ |
| Manual ACE refresh (`getInfo`), time stamp | ✔ | ✔ | ✔ | ✔ |
| Automatic mapping with the real slot colours | – | ✔ (real data) | ✔ | ✔ S1 + S1 Max (multi-colour print) |
| 8 slots (2 ACE units on one printer) | ✔ | ✔ | ✔ | – (no printer has 2 ACE units connected now) |
| Empty slot / slot reading RFID (status 8) | ✔ (sources) | ✔ | – | – (all slots were loaded) |
| Push update `autoUpdateInfo` on change | ✔ (the name in Slicer Next's mach_mqtt.dll) | ✔ | – | – (not observed; no change during the test). Polling every 10 s covers it |
| Upload (multipart, X-File-Length) | ✔ | – | ✔ | ✔ S1 + S1 Max |
| `print/start` with `task_settings` and `ams_settings` | ✔ | ✔ | ✔ | ✔ S1 + S1 Max |
| External spool (`use_ams: false`) | ✔ | ✔ | ✔ | – |
| Pause / resume / cancel | ✔ | ✔ | ✔ | ✔ S1 + S1 Max |
| Speed mode (`print/update print_speed_mode`) | ✔ | – | ✔ | – |
| Light (`light/control type 2`) | ✔ | – | ✔ | ✔ S1 + S1 Max |
| Detection of an immediate stop after the start (10111) | ✔ | – | ✔ | – |
| G-code reading: Orca 2.4.2 (60 MB) and Anycubic Slicer Next 2.0.0.7 (4 colours) | – | ✔ | ✔ | – |
| Temperatures after slicing in a copy + verification | – | ✔ | ✔ (upload contains the change) | ✔ S1 + S1 Max |
| Original G-code unchanged (md5 before/after) | – | ✔ | ✔ | – |
| `M220`/`M221` speed and flow | G-code standard (Marlin/Klipper) | ✔ | – | – |
| Fans `M106 P2/P3` | Anycubic's own profiles | ✔ | – | – |
| Chamber `M141` (S1 Max) | Anycubic's S1 Max end G-code | ✔ | – | – |
| OrcaSlicer hook install/uninstall, idempotent | Orca documentation (`post_process`) | ✔ (temporary folder) | – | – |
| Hook on a real export from OrcaSlicer (GUI) | Orca documentation | – | – | – (needs a manual export, test plan #21) |
| OrcaSlicer filament sync: service answers like Moonraker (`lane_data`, `server/info`) | Orca source 2.4.2/2.5.3 | ✔ | – | ✔ Orca 2.5.3, 3 printers |
| Sync button in Orca fetches colour + material (Filament & Color) | Orca source | – | – | ✔ S1 (PETG), S1 Max (PLA, ACE 2 Pro) |
| "Color only" keeps the user's own filament presets | Orca source | – | – | ✔ (a user filament preset was kept) |
| Colours ready when Orca starts (preload into OrcaSlicer.conf) | Orca source | ✔ | – | ✔ |
| Switching printer in Orca shows that printer's colours | Orca source | ✔ | – | ✔ 2.5.3 |
| Orca "Upload and Print" → Set & Send, no print started | Orca source | ✔ | – | ✔ (job received, start ignored; nothing sent to a printer) |
| Device tab: ACE status page | – | ✔ | – | ✔ |
| 8 slots in Orca | Orca source | ✔ | – | – (no printer with 2 ACE units) |
| Link/unlink in the user's real Orca presets | – | ✔ (temporary folder) | – | – (happens at installation; the end-to-end test used a copy) |
| Start with Windows (tray) | – | ✔ (command line) | – | – |
| Set & Send window, dark/light | – | screenshots | ✔ | – |
| Install/uninstall (per user), OrcaSlicer presets restored (all keys and values) | – | ✔ isolated profile, see below | – | – |
| Portable ZIP runs without Python | – | ✔ `--selftest` | – | – |
| Anonymized log export | – | ✔ | – | – |

## With reservations

- **Installer test (1.0.0-beta.1 release packages).** No separate clean Windows installation or Windows Sandbox was
  available. The Setup EXE was tested on the development PC with an isolated user profile: `APPDATA`, `LOCALAPPDATA`
  and `USERPROFILE` pointed to an empty test folder holding a copy of real OrcaSlicer user presets (reset to unlinked
  example addresses). The per-user registry values the installer writes were saved and restored. OrcaSlicer was
  running on the PC, so a test stub made the installer see it closed. 24 checks passed: silent install, `--selftest`,
  post-processing script in the process presets, printer presets linked, start with Windows, uninstall entry, Start
  menu shortcut, uninstall removing all of them, every key and value of the OrcaSlicer presets restored, filament
  presets byte-identical, user data kept. Presets that were changed are re-written by the program: 15 of 21 files were
  byte-identical afterwards, the others differ only in whitespace (OrcaSlicer's final line break).
- **Portable ZIP** was unzipped to a new folder and run with no Python on `PATH`: `--selftest`, `--version` and
  `--export-log` passed. The GUI was not started from the portable folder in that test.

- **OrcaSlicer filament sync** was tried in OrcaSlicer 2.5.3 started with a *copy* of the maintainer's Orca settings
  (`--datadir`), against the three physical printers (reading only). While Orca is open, an ACE change needs one click on the sync button (Orca has no push).

- **The OrcaSlicer post-processing hook has not been tried in Orca's own window.**
  - What has been tried:
    - The installation into the process presets (test).
    - The hook's copy of the job (test).
    - The hand-over to a running program, and the start when the program is not running (tried with the command
      Orca uses).
  - The *command line* of Orca 2.4.2 stops with "Slic3r::CLI::run found error" and does not run the script as soon as
    a project has a post-processing script (tried with both EXE+script and a .cmd). The same project without a script
    slices fine.
  - So the hook cannot be verified automatically with Orca's CLI. The real path (Export G-code in Orca's GUI) is test
    #21 in the physical test plan.
  - If it does not work, the G-code can always be opened manually with *Open G-code…* or dragged onto the window.
  - OrcaSlicer's **Print** button (through the filament sync link) was verified to open Set & Send, so that is an
    alternative path.

- **Flow calibration, vibration compensation, timelapse:** the field names in `task_settings` come from Anycubic
  Slicer Next and kobracontrol. They are only shown when the printer reports the flag. Their tooltip says that the
  field is verified but its effect has not been tested on a printer yet.
- **`M221` (flow):** not seen in Anycubic's own files, so it is *experimental* and hidden behind "Show experimental
  overrides".
- **Sport speed:** set after the start. The program cannot know the exact speed factor in the firmware.

## Not supported, and why

| Wish | Reason |
|---|---|
| Whole-bed mesh (full vs. adaptive) | Anycubic Slicer Next 2.0.0.7 only sends `auto_leveling` (on/off). There is no verified field or G-code |
| Standby temperature | S1/S1 Max have one nozzle. The ACE changes filament in the same hotend |
| Automatic power-off after the print | No verified command in the LAN protocol |
| Chamber heating on the Kobra S1 | The Kobra S1 has no chamber heater (S1 Max only) |
| Changing layer height, walls, supports etc. | Needs a new slice |
| Drying filament in the ACE from the program | The command exists, but is not needed to send a print and is not tested. Left out so heaters are not controlled without a physical test |
| Cloud mode | Needs an Anycubic account and the cloud. Not in this release; planned for a future release |
| Firmware update | Outside the purpose and a risk. Left out on purpose |
| Camera stream | Not part of the task. Can be added later |
| Automatic ACE push into an open OrcaSlicer | OrcaSlicer's printer agents only fetch when the sync button is pressed; there is no interface to push data in |
