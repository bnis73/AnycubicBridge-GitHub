# ACE filament sync with OrcaSlicer

With Anycubic Bridge, OrcaSlicer shows the real filament colours and materials from the ACE Pro / ACE 2 Pro of
the printer you selected. You see them in the **Prepare** tab before you slice.

OrcaSlicer is **not** modified or updated. Anycubic Bridge runs a small local service on your own PC (only
`127.0.0.1`), and OrcaSlicer fetches the ACE data from it with its own built-in sync button.

---

## How it works (short)

| Situation | What happens |
|---|---|
| You **open** OrcaSlicer | The ACE colours are already there. Anycubic Bridge writes them into OrcaSlicer's settings while OrcaSlicer is closed |
| You **switch printer** in OrcaSlicer | The colour list switches at once to that printer's ACE |
| You press the **sync button** | OrcaSlicer fetches colours *and* materials from the printer right now |
| You change a spool in the ACE **while OrcaSlicer is open** | Anycubic Bridge shows a notice: "ACE changed on … – press the sync button under Filament in OrcaSlicer." One click and OrcaSlicer is up to date |
| You press **Print** in OrcaSlicer | The job opens in Anycubic Bridge's **Set & Send**. Nothing is printed before you confirm it there |

4 slots (one ACE) and 8 slots (two ACE units) are supported.

---

## 1. Setting it up (once)

The installer links your OrcaSlicer printer presets to the physical printers by IP address. How to check or change
the links: [OrcaSlicer configuration](OrcaSlicer_configuration.md#2-ace-filament-sync-link-the-printer-presets).

![Linking OrcaSlicer printer presets to physical printers (example names and addresses)](screenshots/app_orcaslicer_sync.png)

---

## 2. Using it in OrcaSlicer

### See the colours

1. Start OrcaSlicer and go to the **Prepare** tab.
2. Choose the printer in the field under **Printer** at the top left (e.g. *Kobra S1 Max 0.4 – My settings*).
3. Under **Filament** the slots **1–4** (or 1–8) show the printer's real colours.

![ACE colours when OrcaSlicer starts (preset name blurred)](screenshots/orca_1_colours_at_start.jpg)

### Sync with the printer now

1. Under **Filament** there is a row of small buttons to the right of **Flushing volumes**.
2. Press the button with the tooltip **Synchronize filament list from AMS**. ("AMS" is OrcaSlicer's word for a
   multi-colour system such as the ACE.)
3. OrcaSlicer shows *Successfully synchronized color and type of filament from printer.* Press **OK**.

![After sync, Kobra S1 with PETG](screenshots/orca_2_sync_S1_PETG.jpg)

![After sync, Kobra S1 Max with ACE 2 Pro](screenshots/orca_3_sync_S1Max_PLA.jpg)

Do this whenever you changed a spool while OrcaSlicer was open.

### Switch printer

Choose another printer in the field under **Printer**. The slots show that printer's ACE colours at once. Press the
sync button as well if you also want the materials updated.

### Keep your own filament presets (recommended)

OrcaSlicer can sync in two ways. The choice is in **Preferences** (`Ctrl+P`) → **Online** tab → **Filament sync
mode**:

| Choice | Effect |
|---|---|
| **Color only** | Only the colours are fetched. Your own filament presets (e.g. *SUNLU PETG* with your calibrations) stay. **Recommended** |
| **Filament & Color** (default) | The material is fetched too. OrcaSlicer then picks a built-in preset for the material (e.g. *Anycubic PLA*) instead of your own |

![Color only: your preset SUNLU PETG stays, the colours are updated](screenshots/orca_4_sync_S1-2_color_only.jpg)

### See the ACE status in OrcaSlicer

The **Device** tab shows a page from Anycubic Bridge with the printer's ACE slots: colour, HEX, material and whether
the information comes from RFID or was set manually. The page refreshes itself every 10 seconds.

![The ACE status page shown in the Device tab (rendered offline; in OrcaSlicer each row also has a colour swatch)](screenshots/app_orca_device_page.png)

### Print

1. Press **Slice plate**, then **Print** (top right).
2. In the window *Send G-code to printer host* press **Upload** or **Upload and Print**. Both do the same: the job is
   sent to Anycubic Bridge.
3. **Set & Send** opens with the printer you chose in OrcaSlicer and with the ACE mapping. Check it and press **Send
   and print** there.

OrcaSlicer cannot start a print through Anycubic Bridge by itself. *Upload and Print* starts nothing.

---

## 3. Unknown colours and empty slots

- **Empty slot**: shown without a material in OrcaSlicer.
- **Unknown colour** (the printer has not reported it): OrcaSlicer shows the slot as transparent/black ("00000000").
  A colour is never guessed.
- **The printer is off or has not reported its ACE yet**: the sync button gives an error and the colours from last
  time stay. Switch the printer on, wait a moment and try again.

---

## 4. Troubleshooting

See [Troubleshooting → ACE filament sync](Troubleshooting.md#ace-filament-sync-in-orcaslicer).

---

## 5. Differences from Anycubic Slicer Next

- **While OrcaSlicer is open, an ACE change needs one click** on the sync button. OrcaSlicer only fetches ACE data when
  the button is pressed; another program cannot push data into it. Anycubic Bridge tells you when it is needed.
- With **Filament & Color** OrcaSlicer picks built-in filament presets. Use **Color only** to keep your own.
- OrcaSlicer **2.5 or newer** is recommended. In 2.4.2 OrcaSlicer does not reconnect when you switch between two linked
  printers. Anycubic Bridge compensates for that, but OrcaSlicer 2.4.2 itself may still block a switch between a
  Kobra S1 and an S1 Max.

---

## What is changed on your PC?

- In your **OrcaSlicer printer presets** (only the linked ones) three fields are changed:
  - **Host Type** = *Moonraker (Klipper)*
  - **Printer Agent** = *Klipper/Moonraker printer agent*
  - **Hostname, IP or URL** = `127.0.0.1:17125`, `:17126`, `:17127` … (one port per printer)

  The original values are saved and come back with *Remove link* or when you uninstall.
- In `OrcaSlicer.conf` **only the colours** of the linked printers are written. This only happens while OrcaSlicer is
  closed and the file's checksum is valid, and a backup is made first (the last 5 are in
  `%APPDATA%\AnycubicBridge\orca_backup\conf`).
- Project files (.3mf), filament presets, process presets and calibrations are not touched.
- The service only listens on `127.0.0.1`, so other machines on the network cannot reach it. It sends no commands to
  the printers; it only reads the ACE status Anycubic Bridge already has.
- With *Start with Windows* a value named `AnycubicBridge` is added under
  `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`. It is removed when you switch the option off or
  uninstall.
