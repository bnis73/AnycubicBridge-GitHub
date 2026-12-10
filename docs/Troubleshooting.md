# Troubleshooting

## Connection

| Message or problem | Do this |
|---|---|
| *Find printers* finds nothing | Check that LAN mode is on and that PC and printer are in the same network. Some routers block discovery (SSDP); add the printer with **Add printer** and its IP address |
| "The printer is in cloud mode" | Switch LAN mode on at the printer ([LAN mode](LAN_mode.md)) |
| "The printer does not answer at …" | Check the IP address (it may have changed – reserve a fixed address in the router), the network and the firewall |
| "The printer refused the login" | Another LAN client is connected. Close the printer tab in Anycubic Slicer Next and other tools, then press *Refresh* on the card |
| "The client certificate from Anycubic Slicer Next was not found" | Install Anycubic Slicer Next, or choose its `cloud_mqtt.dll` under *Settings → Client certificate* |
| The card switches between online and offline | Weak Wi-Fi at the printer, or two programs taking turns with the one LAN connection |

## ACE

| Problem | Do this |
|---|---|
| "No ACE found – external spool" | Check the ACE cable and that the ACE is switched on. A single-filament job can use *External spool* |
| A slot shows "?" or *unknown* | The printer did not report that value. Anycubic Bridge never guesses. Set the spool at the printer screen, then press **Refresh ACE** |
| Remaining % is missing | The printer only reports it for some RFID spools |
| Humidity unknown (ACE Pro) | The ACE Pro reports 0 = no measurement |

## Set & Send

| Message | Do this |
|---|---|
| "The file was sliced for another printer" | Slice again with the right printer preset |
| "slot … is empty" / "wrong material in …" / a filament without a slot | Choose another slot, load the spool, or press *Suggest automatically* |
| A temperature field is red | It is above the printer's limit; the job cannot be sent with it |
| "The printer ended the print at once (…10111…)" | The printer did not accept the file. Try again; attach an anonymized log to a bug report |

## ACE filament sync in OrcaSlicer

| Problem | Do this |
|---|---|
| The sync button reports a connection error | Anycubic Bridge is not running. Start it (system tray, bottom right) |
| The colours are old when OrcaSlicer opens | Anycubic Bridge was not running while OrcaSlicer was closed. Press the sync button, or switch on *Settings → Start Anycubic Bridge with Windows* |
| The colours do not change after a spool change | OrcaSlicer only fetches when you press *Synchronize filament list from AMS*. Anycubic Bridge reminds you |
| My own filament presets are replaced | Set OrcaSlicer *Preferences → Online → Filament sync mode = Color only* |
| The preset is not linked | Close OrcaSlicer, open Anycubic Bridge → **OrcaSlicer**, choose the printer, **Link selected** |
| "OrcaSlicer is running" | Presets and colours are only changed while OrcaSlicer is closed |
| The Device tab shows an old page or an error | Press F5 in the Device tab |
| OrcaSlicer 2.4.2 refuses to switch between an S1 and an S1 Max | Update OrcaSlicer to 2.5 or newer |
| I want my original OrcaSlicer settings back | Close OrcaSlicer, then Anycubic Bridge → OrcaSlicer → **Remove link**, or uninstall |

## OrcaSlicer export

| Problem | Do this |
|---|---|
| Set & Send does not open after *Export G-code* | Restart OrcaSlicer after the installation; check that an **Anycubic process preset** with the post-processing script is selected ([OrcaSlicer configuration](OrcaSlicer_configuration.md)) |
| It still does not open | Open the file with **Open G-code…** or drag it onto the main window. Or use OrcaSlicer's **Print** button with a linked printer preset |
| The portable version stopped opening from OrcaSlicer | The folder was moved. Press *Settings → Install into OrcaSlicer* again |

## Installation

| Problem | Do this |
|---|---|
| "Windows protected your PC" | The files are not code-signed. Compare the SHA-256 checksum with `SHA256SUMS.txt`, then *More info → Run anyway* |
| The installer asks to close Anycubic Bridge | It must be closed to replace its files. Answer *Yes* or close it from the tray icon |

## Logs and bug reports

- The log is in `%LOCALAPPDATA%\AnycubicBridge\logs\acbridge.log`. Start with `--verbose` for more detail.
- For a bug report use **Settings → Save anonymized log…** (or `AnycubicBridge.exe --export-log <file>`). IP and MAC
  addresses, serial numbers, device IDs, tokens, credentials, e-mail addresses, the Windows user and computer name,
  your printer names and personal paths are replaced by placeholders such as `<ip-1>`. **Read the file before you
  share it.**
- `AnycubicBridge.exe --selftest` checks the installation without a printer.
