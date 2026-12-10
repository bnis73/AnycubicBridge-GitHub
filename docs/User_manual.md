# User manual – Anycubic Bridge

This guide is for printing from OrcaSlicer on an Anycubic Kobra S1 or S1 Max without going through Anycubic Slicer
Next.

Before you start, install the program and switch on LAN mode at the printer:
- [Installation](Installation.md)
- [LAN mode](LAN_mode.md)
- [OrcaSlicer configuration](OrcaSlicer_configuration.md)

## 1. Add your printers

- **Find printers** finds printers in LAN mode on your network. Tick them and press **Add selected**.
- **Import from OrcaSlicer** (in the same window) takes the IP addresses you already entered in OrcaSlicer's printer
  presets.
- **Add printer** lets you type the IP address yourself. **Test connection** shows whether the printer answers.

**Tip:** give the printer a fixed IP address in your router so its address does not change.

Each printer is shown as a card with:
- state (Ready, Printing, Paused, Error …)
- nozzle, bed and chamber temperature
- progress and remaining time
- firmware
- the slots of the ACE units with material and colour.

**The ACE slots** are shown exactly as the printer reports them:
- material (e.g. PLA, PETG, PLA Matte)
- the colour's HEX code
- whether the spool was recognised by **RFID** (with Anycubic's SKU) or **set manually** at the printer.

What the printer does not report is shown as **unknown**:
- Remaining %: only known for some RFID spools. For manually set spools the printer sends 0, which means unknown.
- Humidity on the ACE Pro: the printer sends 0, which means no measurement.
- Colour: a missing colour is shown as "?" and is never guessed.

The slots update by themselves about every 10 seconds and when the printer reports a change. **Refresh ACE** fetches
them at once. Hover over a slot to see all details.

![Main window with three printers (example names and addresses; ACE data from real printers)](screenshots/app_main_window.png)

The buttons on the card give pause, resume, cancel and light. Under **⋯** you find *Refresh*, *Disconnect*, *Edit*
and *Remove*.

## 2. From OrcaSlicer to print

> OrcaSlicer can show the printer's real ACE colours and materials before you slice, and the **Print** button in
> OrcaSlicer sends the job straight to Set & Send. See [ACE filament sync](ACE_filament_sync.md).

1. Choose an **Anycubic** process preset in OrcaSlicer. The integration has been added to your own Anycubic process
   presets.
2. Slice and press **Export G-code**. Save the file wherever you like.
3. The **Set & Send** window opens with a copy of the job. Your exported file stays unchanged.

You can also open any G-code with **Open G-code…** or by dragging the file onto the main window.

### The Set & Send window

![Set & Send with a four-colour job on a Kobra S1 Max with ACE 2 Pro](screenshots/app_set_and_send.png)

**The left side** shows the job:
- picture
- time and filament use
- number of colour changes, layers and nozzle
- which printer the file was sliced for
- the filaments used.

**Printer:** the program picks the best printer itself: the right model, idle and with enough ACE slots. When the
job came from OrcaSlicer's Print button, the printer chosen in OrcaSlicer is preselected. If it says
**[SIMULATOR]**, nothing is sent to a real printer.

**Filament placement:**
- Each filament in the file gets an ACE slot. **Suggest automatically** chooses the same material and the nearest
  colour.
- With a single filament you can choose **External spool**.

The program **refuses to send** when:
- a filament has no slot
- the slot is empty or not ready
- the material is wrong (e.g. a PETG slot for PLA)
- a multi-colour job is set to the external spool.

It warns, but allows it, for:
- another variant (e.g. PLA Matte for PLA)
- another colour
- an almost empty spool
- two filaments in the same slot.

**Print options:** auto bed levelling, flow calibration, vibration compensation and timelapse. An option is only
shown when the printer itself reports that it has the feature. "Not available on this printer/firmware" lists what
is missing and why.

**Temperatures:**
- Change the nozzle temperature for the **1st layer** and **Other layers** per filament, the bed for the 1st layer and
  other layers, and the chamber on the S1 Max.
- If you choose a material **Profile**, its values are filled in.
- Fields turn orange outside the material's range and red above the printer's limit. Above the limit the job cannot
  be sent.
- **Reset to sliced** puts everything back to the sliced values.

**More settings:**

| Setting | What it does |
|---|---|
| Speed mode (printer) | Silent / Standard / Sport, set on the printer after the start (Sport needs a filament that cools well enough – see the warnings) |
| Part fan, auxiliary fan, chamber fan | *As sliced*, *Scale %*, *Fixed %* or *Off*. Scaling never switches on a fan that was off. |
| Speed % / Flow % | Only when *Show experimental overrides* is on in Settings. Speed 50–150 %, flow 90–110 %. The speed is refused if it exceeds the filament's maximum volumetric flow. |
| When the print is finished | Windows notification and optionally switch the light off. Done by Anycubic Bridge, so the program must be running. |

Changes that need a new slice (layer height, walls, supports, infill …) cannot be made here.

**Send and print:**
1. All errors and warnings are listed at the bottom.
2. When there are no errors you can press **Send and print**.
3. You are asked one last time (printer, job, time, filament).
4. Only when you answer **Yes** is the copy uploaded and the print started.

**Save modified copy…** saves the copy with your changes without sending it.

## 3. Material profiles

Under **Materials** you can edit, duplicate and create profiles:
- temperatures for the first layer and other layers
- bed
- allowed range
- chamber
- maximum volumetric flow
- cooling.

Under *Overrides per printer model* a profile can have other values on e.g. the S1 Max. **Restore defaults** brings
back the original profiles.

![Material profiles](screenshots/app_materials.png)

## 4. Settings

- Theme (follow Windows / dark / light).
- Open Set & Send when OrcaSlicer exports.
- Remember last choices per printer.
- Show experimental overrides (speed and flow in %).
- **Start Anycubic Bridge with Windows (in the tray)**: then the ACE colours are ready in OrcaSlicer whenever you open
  it.
- **OrcaSlicer integration:**
  - **Install into OrcaSlicer** and **Remove from OrcaSlicer**.
  - **Copy command** if you want to add it to a preset yourself (*Process → Others → Post-processing scripts*).
  - Create a new Anycubic process preset if you do not have one yet.
- **Client certificate:** search again, choose the file manually or forget it.
- **Open data folder:** settings, job copies and log.
- **Save anonymized log…:** a copy of the log for a bug report, with IP addresses, serial numbers, IDs, credentials,
  user and computer names and personal paths replaced. Check the file before you share it.

![Settings](screenshots/app_settings.png)

The ACE filament sync with OrcaSlicer is set up with the **OrcaSlicer** button in the main window's toolbar (see
[ACE filament sync](ACE_filament_sync.md)).

## 5. Try it without a printer

**Find printers → Start simulator printers** starts three local simulated printers:
- S1 with 1 ACE
- S1 Max with 2 ACE
- S1 without ACE

They are clearly marked **SIMULATOR**, send nothing to a real printer and disappear when the program closes.

## 6. Why must Anycubic Slicer Next be installed?

The printer only accepts connections that present Anycubic Slicer Next's client certificate. Anycubic Bridge may not
ship this certificate itself. So the program reads it from your own installation (`C:\Program
Files\AnycubicSlicerNext`) and keeps a copy in your user profile. If you installed it somewhere else, point to the file
under *Settings → Client certificate → Choose cloud_mqtt.dll…*.

## 7. Troubleshooting

See [Troubleshooting](Troubleshooting.md).
