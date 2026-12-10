# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 1.0.0-beta.1 | Yes |

## Reporting a vulnerability

Please **do not** open a public issue for a security problem. Use GitHub's private vulnerability reporting
(*Security → Report a vulnerability* in this repository). Include the version, steps to reproduce and the impact.
Do not include real credentials, certificates or personal data – an anonymized log is enough.

You will get an answer as soon as possible. This is a volunteer project without a bug bounty.

## Security design

- **Local only.** The program talks to the printers you add (LAN), SSDP multicast for discovery, and OrcaSlicer on
  `127.0.0.1`. It never contacts the internet: no telemetry, no update check, no cloud.
- **Local service.** The OrcaSlicer sync service binds to `127.0.0.1` only. It is read-only towards the printer: it
  serves ACE data the program already has and accepts G-code uploads, which only open in Set & Send. It never starts a
  print.
- **No stored passwords.** The printer's session credentials are fetched at every connection and kept in memory.
- **Client certificate.** Read on request from the user's own Anycubic Slicer Next installation and stored in the
  user's profile (`%LOCALAPPDATA%\AnycubicBridge\identity`). Never distributed with the program or the source.
- **Printer safety.** No firmware commands, no firmware updates, no change of safety limits. Modified temperatures are
  checked against the printer's limits; every print needs explicit confirmation.
- **Logs** stay on the PC. The anonymized export removes addresses, identifiers, credentials and personal paths.
- **Packages** are built from this repository with `build.py`; SHA-256 checksums are published with each release. The
  packages are not code-signed.

## Known risks

- LAN mode on the printer is protected only by the printer's own handshake. Anyone on your network with the right
  tools can control a printer in LAN mode – this is a property of the printer, not of Anycubic Bridge. Keep printers
  on a trusted network.
- The program uses the Anycubic Slicer Next client certificate to be accepted by the printer. It does not bypass or
  weaken any printer security function.
