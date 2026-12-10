# Physical test plan

**Only carried out with the printer owner's approval, by a person standing at the printer.** The maintainer's test set-up:
- 2× Kobra S1
- 2× Kobra S1 Max
- ACE Pro and ACE 2 Pro
- 8-colour setup
- PLA and PETG

Record the result in the table at the end of this document. Use small, cheap test parts (e.g. 20 × 20 × 2 mm, 1–4
colours). Stay at the printer during the test.

## Preparation

1. LAN mode switched on. Anycubic Slicer Next installed, but its printer tab closed.
2. Anycubic Bridge installed. The program shows the printer as "Ready" without errors.

## Tests

| # | Test | Expected | Stop if |
|---|---|---|---|
| 1 | Find printers | All 4 printers found with the right model | – |
| 2 | State: compare temperatures/firmware with the printer screen | Equal (±1 °C) | – |
| 3 | ACE view: load known spools into ACE Pro and ACE 2 Pro | Right type/colour/slot; 8 slots with 2 units | Wrong slot numbering |
| 4 | Light on/off | The light switches | – |
| 5 | S1, 1 colour PLA, external spool, no changes | Printer starts, first layer OK | The printer reports an error |
| 6 | S1, 1 colour PLA via ACE slot 3 | The right slot feeds | Wrong slot feeds → cancel at once |
| 7 | S1 Max, 4 colours PLA, automatic mapping, auto levelling on | Right colours on the right parts | Wrong colour → cancel |
| 8 | 8 colours over 2 ACE units (index 4–7) | Slots in the 2nd ACE are used correctly | Wrong unit |
| 9 | Pause → resume → cancel | The printer follows; the state in the program matches | – |
| 10 | Temperature: 1st layer 220 / other layers 205 (PLA) | The printer screen shows 220 in layer 1 and 205 from layer 2 | Deviation |
| 11 | Bed 1st layer 65 / other layers 55 | As set | – |
| 12 | Colour change with a different temperature per filament (PLA + PETG only if the profiles allow it) | Temperature changes after each tool change; purge unchanged | Under-extrusion/blobs |
| 13 | S1 Max chamber 40 °C (PETG) | Chamber heats to 40 | Above 45 → cancel |
| 14 | Print options: flow calibration, vibration compensation, timelapse | The printer runs them (or ignores them without error) | Error code |
| 15 | Speed mode Sport after the start | The printer screen shows Sport | – |
| 16 | Fan scaled to 50 % | Part fan at ~50 % of the sliced value | – |
| 17 | Wrong material (PETG slot for PLA) | The program refuses to send | The program sends |
| 18 | Empty slot chosen | The program refuses to send | The program sends |
| 19 | File sliced for S1 sent to S1 Max | The program refuses to send | – |
| 20 | Printer busy (already printing) | The program refuses to send | – |
| 21 | All the way from OrcaSlicer: Export G-code | Set & Send opens; exported file unchanged | – |
| 22 | All the way from OrcaSlicer: Print → Upload (ACE filament sync linked) | Set & Send opens with the printer chosen in OrcaSlicer; nothing starts by itself | Anything starts without confirmation |
| 23 | Finished notice and "switch light off" | Windows notification; light switches off | – |
| 24 | Two programs/clients at once (Slicer Next + Bridge) | Document what the printer does (expected: only one connection) | – |

## Results

| # | Date | Printer / firmware | Result | Notes |
|---|---|---|---|---|
| 5–7, 9, 4, 10–11 | 2026-12-10 | Kobra S1 + ACE Pro (2.7.2.7), Kobra S1 Max + ACE 2 Pro (2.7.1.4) | OK | Maintainer: upload, print start, multi-colour with ACE mapping, pause/resume/cancel, light, changed temperatures worked |
| | | | | |
