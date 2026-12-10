# NOTICE

Anycubic Bridge for OrcaSlicer – Copyright (c) 2026 Anycubic Bridge contributors.
Released under the MIT License (see `LICENSE`). Third-party components: see `THIRD_PARTY_LICENSES.md`.

**Free and open source.** No advertising, no subscription, no account and no telemetry.

**Not an Anycubic product.** It uses the printer's LAN mode the same way Anycubic Slicer Next does. It never changes
firmware, never bypasses a printer safety function, and never starts a print without the user pressing "Send and
print" and confirming.

**Safety.** Temperatures and other values changed after slicing are written only into a copy of the G-code. The copy
is checked against the printer's limits before it is sent. You remain responsible for what you print. Never leave a
printer running unattended in a way the manufacturer advises against.

**Privacy.**
- The program talks only to printers on your local network and to OrcaSlicer on the same PC (127.0.0.1).
- It does not contact the internet, collect usage data or send telemetry.
- It stores no passwords. The printer's session credentials are fetched fresh at every connection and kept only in
  memory.
- The client certificate read from Anycubic Slicer Next is stored in your own user profile and can be deleted in
  Settings.
- Logs stay on your PC. *Settings → Save anonymized log…* writes a copy without IP addresses, serial numbers, user
  names or paths for sharing in a bug report.
