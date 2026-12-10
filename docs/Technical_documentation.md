# Technical documentation

## Architecture

```
src/acbridge/
  app.py                CLI modes (--orca-hook, --orca-install/-uninstall, --selftest, --simulator, --tray), single instance
  paths.py              config (%APPDATA%\AnycubicBridge), data/jobs/logs/identity (%LOCALAPPDATA%\AnycubicBridge)
  i18n.py               all user interface texts (English)
  core/
    printers.py         printer models from data/printers/*.json (+ the user's own), print options and "not supported"
    gcode/metadata.py   one streaming pass: filaments, temperature commands with layer/tool, config block, thumbnail
    gcode/modify.py     writes a modified COPY + verify_copy (scans every temperature command against the limits)
    ace.py              ACE units/slots, suggestions, validation, ams_settings for print/start
    jobs.py             check() (all blocking errors/warnings), prepare_copy(), send()
    lan/handshake.py    HTTP /info + /ctrl (signature, AES) → MQTT credentials
    lan/identity.py     finds the client certificate in the user's Anycubic Slicer Next
    lan/client.py       MQTT over TLS: queries, commands, upload, start payload
    lan/state.py        PrinterStatus + apply(report)
    lan/discovery.py    SSDP + probe (private addresses only)
    manager.py          one thread per printer: connect with backoff, poll info/ACE, commands
    settings.py         settings, printers, last choices (JSON)
    materials.py        material profiles with per-printer values
    orca.py             OrcaSlicer integration: install/uninstall the hook, import printers, take_job
    orca_sync.py        ACE filament sync with OrcaSlicer (local Moonraker-compatible service, preset linking)
    autostart.py        per-user "start with Windows" (HKCU Run, --tray)
  simulator/            minimal MQTT broker + simulated printer (HTTP+MQTT), marked SIMULATOR
  ui/                   PySide6: main_window, send_dialog (Set & Send), printer_card, dialogs, materials_dialog,
                        orca_sync_dialog
```

The core (`core/`) does not import Qt. The UI calls the core from worker threads (`ui/widgets.run_async`). The
printer threads report changes, which `MainWindow.notify_change` passes to the UI thread through a Qt signal.

## The printer's LAN protocol (Kobra S1 family)

Everything below comes from the open-source projects in THIRD_PARTY_LICENSES.md and was cross-checked against
strings in Anycubic Slicer Next 2.0.0.7. Nothing is invented.

### 1. Handshake (HTTP, port 18910)

1. `GET /info` returns `token` (32 characters), `modelId`, `ctrlType` (`lan`/`cloud`), `cn` (serial number) and
   `fileUploadurl`.
2. `POST /ctrl?ts=<ms>&nonce=<6>&sign=<s>&did=<cn>` with `s = md5(md5(token[:16]) + ts + nonce)`. The answer contains
   `data.info` and `data.token`.
3. `data.info` is base64 of AES-128-CBC with key `token[16:32]`, IV `data.token[:16]` and PKCS#7 padding. The plain
   text is JSON with `username`, `password`, `deviceId` and `modeId`.

### 2. MQTT 3.1.1 over TLS (port 9883)

- The user name and password from step 3 are only kept in memory and never stored.
- The client certificate (CN=AnycubicSlicer) is read from the user's Anycubic Slicer Next. The server certificate is
  self-signed, so it is not verified. This is the same behaviour as Anycubic Slicer Next.
- Publish to `anycubic/anycubicCloud/v1/slicer/printer/<modeId>/<deviceId>/<type>` and subscribe to
  `anycubic/anycubicCloud/v1/printer/public/<modeId>/<deviceId>/#`.
- Answers come as `<type>/report`. Acknowledgements come on `/response`.

### 3. Messages used

| type / action | Purpose |
|---|---|
| `info/query` | State, firmware, temperatures, fans, `*_support` flags, active job |
| `multiColorBox/getInfo` | ACE units and slots (`status 5` = ready) |
| `print/start` | Start the file just uploaded. `filepath "/"`, `filetype 1`, `task_settings`, `ams_settings` |
| `print/pause`, `print/resume`, `print/stop` | `{taskid: "-1"}` |
| `print/update` | `print_speed_mode` 1/2/3 |
| `light/control` | `type 2`, `status 0/1` |

### 4. Upload

`multipart/form-data` with the fields `filename` and `gcode` is sent to the path from `fileUploadurl`, always on the
printer's own IP address. The header `X-File-Length` is included and the User-Agent is `AnycubicBridge`. The program
does not pretend to be Anycubic Slicer Next.

### 5. ACE index

`ams_index = box*4 + slot`. When there is a "head feeder" (box `-1`), the index is shifted by 4.

`ams_box_mapping` gets one row per paint index from 0 to the highest used. Unused indexes point at the slot of the
first used filament, because the printer rejects empty slots.

An external spool is sent as `use_ams: false` with an empty mapping. Only one filament is allowed.

### 6. After the start

The program watches for 6 seconds. If the printer stops at once (e.g. code 10111 for a bad file), this is reported as
an error. A start acknowledgement alone is no proof that the print is running.

## Temperature rules (core/gcode/modify.py)

The original is only opened for reading. `write_copy` refuses to write to the same path. The copy is written as
`.part` and renamed afterwards.

1. `G9111 bedTemp= extruderTemp=` (the start macro) gets new values for the 1st layer and the start tool.
2. `M104`/`M109` are only rewritten when the value is one of the sliced temperatures for the active tool. The new
   value is the one that applies to the layer after the user's change.
   - `S0`, purge temperatures, calibration and filament change sequences and the user's own values stay unchanged.
   - The tool is the `T` parameter, otherwise the active tool.
   - Files without `T` use the only filament used.
3. `M140`/`M190` and `M141` follow the same rule.
4. At `;Z:` in layer 2, `M104`/`M140` are inserted when the effective values for layer 1 and layers ≥ 2 differ. This
   also happens when the original values were equal.
5. If the tools have different temperatures, `M104 S<value>` is inserted after each `T<n>`.
6. If chamber heating is wanted and there is no `M141`, `M141` is inserted after `G9111` (S1 Max only).
7. Speed and flow: `M220`/`M221` are inserted in layer 1 and after each tool change. An existing `M220 S100` is
   rewritten.
8. Fans:
   - *Scale* multiplies each `M106`. 0 stays 0, so a fan is never switched on.
   - *Fixed* sets all non-zero values.
   - *Off* sets all to 0.
   - `P2` is the auxiliary fan and `P3` the chamber fan.
9. Each changed line gets `; AnycubicBridge` at the end. A summary follows `HEADER_BLOCK_END`.
10. `verify_copy` reads the whole copy again and rejects any temperature above the printer's limit and any non-zero
    extrusion temperature below 170 °C. On failure nothing is sent.

`jobs.check` also checks:
- the printer's limits and the material's range
- chamber (only with a chamber heater)
- speed 50–150 % and flow 90–110 %
- volumetric flow: the G-code's highest flow × speed × flow compared with the filament's maximum
- ACE validation
- whether the file was sliced for the chosen printer model.

## Adding a printer model

1. Create `src/acbridge/data/printers/<name>.json`, or put it in `%APPDATA%\AnycubicBridge\printer_models\` without
   rebuilding:

```json
{
  "model_id": "<modelId from /info>",
  "name": "Anycubic Kobra X",
  "match_names": ["Anycubic Kobra X"],
  "bed_mm": [250, 250, 250],
  "limits": {"nozzle_max": 300, "nozzle_min_extrude": 170, "bed_max": 110, "chamber_max": 0},
  "chamber_heater": false,
  "fans": {"part": true, "aux": true, "chamber": false},
  "ace": {"max_units": 2, "slots_per_unit": 4, "head_feeder": false},
  "print_options": ["auto_leveling", "flow_calibration", "vibration_compensation", "timelapse"],
  "speed_modes": [1, 2, 3],
  "light_type": 2,
  "notes": "sources for the numbers"
}
```

2. `match_names` is compared with `printer_model` in the G-code's config block.
3. Print options are only shown when the printer also reports the matching `*_support` flag.
4. If the model uses another protocol set (e.g. Kobra 3 with other topics), `core/lan/client.py` must be extended.
   Only add fields that are verified.
5. Add tests in `tests/` and a simulator variant (`SimPrinter(model_id=...)`).

## OrcaSlicer integration (post-processing hook)

OrcaSlicer runs the process preset's `post_process` lines after slicing and adds the G-code path as the last
argument. The program adds the line `"<path>\AnycubicBridge.exe" --orca-hook` to the **user's own** Anycubic process
presets (`%APPDATA%\OrcaSlicer\user\<id>\process\*.json`).

- Before any change a backup is made in `%APPDATA%\AnycubicBridge\orca_backup\`, and every change is recorded in a
  manifest.
- `--orca-uninstall` removes the line again and only deletes presets the program created itself.

The hook:
1. Copies Orca's temporary file to the jobs folder under the name from `SLIC3R_PP_OUTPUT_NAME`.
2. Passes the path to a running program through a local socket (current user only), or starts the program.
3. Exits at once with code 0 so Orca's export never fails.

The hook never changes Orca's file.

OrcaSlicer's Python plugin API (2.5+) is not used: it requires plugins inside Orca, while `post_process` and the
Moonraker agent are stable and documented.

## ACE filament sync with OrcaSlicer (core/orca_sync.py)

Investigated in OrcaSlicer's source code (v2.4.2 and v2.5.3). Orca needs no modification.

- Orca's `printer_agent` = `moonraker` ("Klipper/Moonraker printer agent") is a *pull* agent. The button
  "Synchronize filament list from AMS" (`Sidebar::sync_ams_list`) calls `fetch_filament_info`:
  `GET /server/database/item?namespace=lane_data` with the answer
  `{"result":{"namespace":"lane_data","value":{"lane1":{"lane":"0","color":"#RRGGBB","material":"PLA",...}}}}`.
  `has_filament` = material not empty. An invalid colour becomes "00000000". 2.5.3 also reads an optional
  `filament_id`.
- On connect: `GET /server/info` (`result.klippy_state`); 2.5.3 also `/printer/objects/query?...` and the websocket
  `/websocket` (not implemented; Orca retries in the background, without effect).
- Upload: `POST /server/files/upload` (multipart root/print/file); start: `POST /printer/print/start`.
- Orca fetches **only** when the button is pressed. There is no way to push data into a running Orca.
- Orca stores the filament choice and colours per printer in `OrcaSlicer.conf` → `orca_presets[]` (`machine`,
  `filament_colors`, `filament_multi_colors`) and loads them at start and when the printer is switched
  (`PresetBundle::update_selections`). The file is JSON indented with tabs, followed by `# MD5 checksum <HEX>` over the
  text (LF) up to the last `}`.

Anycubic Bridge:
1. **Service** on `127.0.0.1`, one port per printer (from 17125, stored in `orca_sync.json`). Answers the above with
   the printer's ACE status that Anycubic Bridge already has. Unknown/offline ACE → 503. No commands to the printer.
   `GET /` is a read-only status page (Orca's Device tab).
2. **Linking** (`link`/`unlink`/`auto_link`): sets `print_host`, `host_type`, `printer_agent` in the user's printer
   presets. Only while Orca is closed. Backup and original values in the manifest.
3. **Preload** (`preload_colours`): writes only `filament_colors`/`filament_multi_colors` for linked presets in
   `orca_presets`, only while Orca is closed and the checksum is valid. Backup (last 5). With unchanged content the
   file is byte-identical.
4. **Watcher** (`check_changes` every 5 s): ACE changed and Orca closed → preload; Orca just closed → preload; Orca
   open → tray notice.
5. **Upload** → copy in the jobs folder → Set & Send with the printer preselected. `print/start` is ignored.
6. Orca < 2.5 (User-Agent `OrcaSlicer/x.y`) does not switch port when the printer is switched (fixed in 2.5, #12506):
   there the printer selected in `OrcaSlicer.conf` decides.

**Start with Windows** (`core/autostart.py`, installer option): the value `AnycubicBridge` = `"<exe>" --tray` under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. Closing the main window keeps the program in the tray while the
sync service is serving OrcaSlicer.

## Security and privacy

- The program only talks to private addresses: SSDP multicast and the printers the user adds. There is no internet
  traffic, no telemetry and no update check. The OrcaSlicer sync service listens on `127.0.0.1` only.
- No passwords are stored. The MQTT credentials are fetched on every connection.
- The client certificate and key are stored in `%LOCALAPPDATA%\AnycubicBridge\identity` with access for the user only,
  and can be deleted in Settings.
- No firmware commands, no updates, no change of safety limits.
- A print is only started after the user pressed *Send and print* and answered *Yes* in the confirmation.
- Logs stay local. `core/diagnostics.py` writes an anonymized copy for bug reports (IP/MAC addresses, serial numbers,
  device IDs, tokens, credentials, e-mail addresses, user/computer/printer names and personal paths are replaced by
  stable placeholders).

## Build and test

See [Building.md](Building.md). The simulator can also run without the GUI:

```powershell
.venv\Scripts\python -m acbridge.simulator --model 20029 --ace 2
```

For macOS and Linux these parts need adapting:
- `paths.py` and `orca.orca_config_dirs()` already have macOS/Linux branches.
- `identity.default_install_dirs()` has branches too.
- The installer, `autostart.py` and `orca_running()` (tasklist) are Windows-specific.
- PyInstaller can build an `.app` and an AppImage with the same `build.py` steps.
