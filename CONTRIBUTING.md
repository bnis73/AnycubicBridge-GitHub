# Contributing

Thank you for helping. Anycubic Bridge is a free, non-commercial project. Contributions are accepted under the
[MIT License](LICENSE).

## Reporting bugs

- Use the **Bug report** issue template.
- Attach an **anonymized** log: *Settings → Save anonymized log…* (or `AnycubicBridge.exe --export-log log.txt`).
  Read the file before you upload it.
- Never post your printer's serial number, IP address, tokens, the Anycubic client certificate or its key.
- Say which printer, firmware, ACE unit(s), OrcaSlicer version and Windows version you use.

## Development

See [docs/Building.md](docs/Building.md).

```powershell
py -3.10 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest -q tests
```

## Rules for pull requests

- Run the tests; add tests for new behaviour.
- **Never add protocol fields or commands that are not verified.** Cite the source (a capture from a real printer,
  an open-source project that runs against real printers, or strings in Anycubic Slicer Next) in the code or in the
  printer JSON `notes`. Do not copy code from projects with an incompatible licence; facts and protocol knowledge
  are fine, with credit in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
- **Never** add Anycubic's client certificate, keys, tokens, credentials or personal data (IP addresses, serial
  numbers, user paths) to code, tests, fixtures, screenshots or logs.
- Do not add telemetry, advertising, update checks or any internet access.
- A print must never start without the user's explicit confirmation. Do not weaken the mapping or temperature checks.
- Do not add firmware commands or anything that bypasses printer safety functions.
- Mark anything not tested on a physical printer as such in [docs/Verified_features.md](docs/Verified_features.md).
- UI texts live in `src/acbridge/i18n.py`.
- New printer models: see [Technical documentation → Adding a printer model](docs/Technical_documentation.md#adding-a-printer-model).

## Physical tests

Tests on real printers are only done by a person at the printer, following
[docs/Physical_test_plan.md](docs/Physical_test_plan.md). Please report the results (printer, firmware, test number,
result) in an issue.
