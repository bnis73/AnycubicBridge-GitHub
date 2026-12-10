# LAN mode

Anycubic Bridge talks to the printer in its **LAN mode** – the same local interface Anycubic Slicer Next uses. No
Anycubic account, cloud service or internet connection is involved.

## Switch LAN mode on

1. At the printer's touch screen open **Settings → Network**.
2. Switch **LAN mode** on (the exact name can differ slightly between firmware versions).
3. Note the printer's IP address, shown on the same screen.

While LAN mode is on:
- The **Anycubic app** and **cloud printing** do not work. That is how the printer is made.
- The printer accepts **one LAN client at a time**. Close the printer tab (device page) in Anycubic Slicer Next
  while Anycubic Bridge is connected.

To go back to the cloud, switch LAN mode off again. Anycubic Bridge then shows *"The printer is in cloud mode"*.

## Network requirements

| Item | Value |
|---|---|
| Same network | PC and printer must be in the same local network (no guest network, no client isolation) |
| Fixed address (recommended) | Give the printer a fixed IP address (DHCP reservation) in your router so it does not change |
| Ports on the printer | TCP 18910 (handshake, HTTP) and TCP 9883 (MQTT over TLS) |
| Discovery | SSDP (UDP 1900, multicast). If *Find printers* finds nothing, add the printer by IP address |
| Windows firewall | Outgoing connections are normally allowed. If Windows asks, allow Anycubic Bridge on **private** networks |
| Local service for OrcaSlicer | `127.0.0.1:17125` and up (one port per printer). Only reachable from the same PC |

## The client certificate

The printer only accepts MQTT clients that present the client certificate built into Anycubic Slicer Next.
Anycubic Bridge **does not contain this certificate**. Instead:

- At the first connection it reads the certificate from your own Anycubic Slicer Next installation
  (`C:\Program Files\AnycubicSlicerNext\cloud_mqtt.dll`).
- It keeps a copy in your user profile (`%LOCALAPPDATA%\AnycubicBridge\identity`).
- If Anycubic Slicer Next is installed elsewhere, choose the file under *Settings → Client certificate → Choose
  cloud_mqtt.dll…*. **Forget** deletes the copy.

## What Anycubic Bridge sends to the printer

Only messages that Anycubic Slicer Next also sends:

| When | Messages |
|---|---|
| Connected | `info/query` (state, every 15 s) and `multiColorBox/getInfo` (ACE slots, every 10 s) |
| You press *Send and print* and confirm | File upload, then `print/start` with your ACE mapping and print options |
| You press pause / resume / cancel / light / speed mode | The matching single command |
| A print you started with a speed mode or "light off when finished" chosen | `print/update` (speed mode) after the start, `light/control` when the print is finished |

It never changes firmware, never bypasses a printer safety function and never starts a print without your
confirmation. Details: [Technical documentation](Technical_documentation.md).
