# OrcaSlicer configuration

Anycubic Bridge works with an **unmodified** OrcaSlicer. It uses two documented OrcaSlicer features:

1. **Post-processing script** (*Process → Others → Post-processing scripts*): when you press *Export G-code*, OrcaSlicer
   hands the file to Anycubic Bridge, and the Set & Send window opens.
2. **Moonraker printer agent** (*Printer settings → Connection*): OrcaSlicer fetches the ACE colours from Anycubic
   Bridge with its own *Synchronize filament list from AMS* button, and the **Print** button sends the job to
   Anycubic Bridge.

The installer sets up both. This page explains how to check, change or remove them.

**Always close OrcaSlicer before you change the integration.** OrcaSlicer saves its settings when it closes and
would otherwise overwrite the change. Anycubic Bridge refuses to change the printer presets while OrcaSlicer is
running.

## 1. Post-processing script (Export G-code → Set & Send)

The line `"<program folder>\AnycubicBridge.exe" --orca-hook` is added to your own Anycubic process presets.

- **Check:** OrcaSlicer → choose an Anycubic process preset → *Others* → *Post-processing scripts*.
- **Add / remove:** Anycubic Bridge → *Settings → OrcaSlicer integration* → **Install into OrcaSlicer** /
  **Remove from OrcaSlicer**.
- **Add it yourself:** *Settings → Copy command*, then paste the line into the preset's *Post-processing scripts*.
- If you have no Anycubic process preset of your own yet, Anycubic Bridge offers to create one from the Kobra S1 /
  S1 Max system presets.

The script copies OrcaSlicer's file into Anycubic Bridge's job folder and returns at once. Your exported file is
never changed.

## 2. ACE filament sync: link the printer presets

Each OrcaSlicer **printer preset** is linked to one physical printer. The installer links presets automatically when
the preset's *Hostname, IP or URL* is the IP address of a printer added in Anycubic Bridge.

To check or change the links:

1. Close OrcaSlicer.
2. Anycubic Bridge → **OrcaSlicer** (toolbar).
3. For each OrcaSlicer printer profile choose the **Physical printer**.
4. Press **Link selected**.

![Linking OrcaSlicer printer presets (example names and addresses)](screenshots/app_orcaslicer_sync.png)

| Button | What it does |
|---|---|
| **Link selected** | Sets the three connection fields of the preset (see below). The original values are saved |
| **Remove link** | Puts the original connection fields back |
| **Load colours into OrcaSlicer now** | Writes the current ACE colours into OrcaSlicer's settings (only while OrcaSlicer is closed) |
| *Load the ACE colours into OrcaSlicer automatically while it is closed* | Keeps the colours up to date while OrcaSlicer is closed, so they are ready when it opens |

How you use the sync in OrcaSlicer: [ACE filament sync](ACE_filament_sync.md).

### Recommended OrcaSlicer setting

*Preferences* (`Ctrl+P`) → *Online* → **Filament sync mode = Color only**. Then the sync only updates the colours and
keeps your own filament presets and calibrations. With *Filament & Color* OrcaSlicer replaces them with built-in
presets for the material.

## 3. Printing from OrcaSlicer

There are two ways; both end in Set & Send, where you check everything and press **Send and print**:

| In OrcaSlicer | Needs |
|---|---|
| **Print** (top right) → *Upload* or *Upload and Print* | The printer preset is linked (section 2) and Anycubic Bridge is running |
| **Export G-code** | The post-processing script (section 1) |

OrcaSlicer can never start a print by itself through Anycubic Bridge. *Upload and Print* only opens Set & Send.

## What is changed on your PC?

| Where | What | Undone by |
|---|---|---|
| Your Anycubic **process presets** (`%APPDATA%\OrcaSlicer\user\<id>\process\`) | One line in *Post-processing scripts* | *Remove from OrcaSlicer* or uninstall |
| Linked **printer presets** (`%APPDATA%\OrcaSlicer\user\<id>\machine\`) | *Host Type* = Moonraker (Klipper), *Printer Agent* = Klipper/Moonraker printer agent, *Hostname, IP or URL* = `127.0.0.1:17125`, `:17126` … (one port per printer) | *Remove link* or uninstall – the saved original values come back |
| `%APPDATA%\OrcaSlicer\OrcaSlicer.conf` | Only the filament colours of the linked printers. Written only while OrcaSlicer is closed and only when the file's checksum is valid | OrcaSlicer overwrites them at the next sync; backups are kept |
| Registry `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` | Value `AnycubicBridge` when *Start with Windows* is on | Switching it off, or uninstall |

- Before each change a backup is made in `%APPDATA%\AnycubicBridge\orca_backup\` (the last five copies of
  `OrcaSlicer.conf` are kept in `orca_backup\conf`).
- Filament presets, process settings other than the script line, calibrations and project files (.3mf) are never
  touched.
- The local service only listens on `127.0.0.1`: other computers cannot reach it. It only answers with the ACE data
  Anycubic Bridge already has, and it sends nothing to the printers.
