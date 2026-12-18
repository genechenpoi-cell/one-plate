# one-plate

**One plate, done.**

Put several downloaded 3MF/STL models on one bed: auto-arrange, tell you which part will fail without support, slice with OrcaSlicer, and push the result straight to a Bambu Lab printer's SD card — all from a phone browser on your LAN.

<p align="center">
  <img src="docs/screens/3-arrange.png" width="320" alt="3D plate preview with overhang markers" />
</p>

<p align="center">
  <img src="docs/screens/1-upload.png" width="176" alt="Upload page" />&nbsp;&nbsp;
  <img src="docs/screens/2-pick.png" width="176" alt="Pick objects, per-object support switch" />&nbsp;&nbsp;
  <img src="docs/screens/4-devices.png" width="176" alt="LAN printer discovery" />
</p>

<p align="center"><em>Upload → pick objects with per-part support grading → 3D plate layout with red overhang dots → LAN printer discovery.</em></p>

[中文说明](README.zh-CN.md)

## Features

- **Multi-model plate assembly** — upload several 3MF/STL files, or pick from the local library; choose which objects to print and set copies, colors and support per object.
- **Auto-arrange** — bounding boxes + rectpack with configurable spacing, margin, rotation, centering, and forbidden zones (e.g. the front-left cutter area).
- **Support grading per object** — `ok` / `warn` / `need`, with a reason: a free-hanging span, a thin bridge, or a small contact footprint under a wide overhang (the classic "small foot, huge overhang" failure). Flagged parts get a red or yellow dot on their thumbnail.
- **Per-object support switch** — off means definitively no support (explicit `enable_support=0`); on forces that object's support at a 60° threshold. The result panel reports how many support lines the slice actually produced.
- **3D preview** — WebGL plate view with drag / pinch / scroll, plus a rotatable single-part viewer.
- **Slice + push** — OrcaSlicer CLI with flattened presets (multi-color AMS slots included), then implicit-FTPS upload to the SD card with a size check.
- **Machine × material × quality × plate matrix** — P1S / A1 / A1 mini × PLA Basic / PLA Matte / PETG HF / ABS × 0.20 / 0.16 mm × Textured PEI / Smooth PEI / Cool / Engineering / High Temp. Bed size and forbidden zones follow the chosen machine.
- **LAN discovery & multiple devices** — scan the subnet for printers on port 990, add devices from the UI, and pick one per job. Access codes stay in `.env`.
- **Chinese / English UI** — one toggle, top right; Chinese by default.
- **Phone-first, library, history** — a single-page H5 for iOS Safari; every upload is kept locally for reuse.

## Requirements

| Item | Notes |
| --- | --- |
| Windows 10/11 | Developed and tested on Windows; Linux / macOS may work. |
| Python 3.12 | Or a portable runtime under `runtime/`. |
| [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer) 2.5+ | **Not bundled.** Its profile bundle must include your printer model. |
| Bambu Lab printer | LAN mode with an access code. P1S is verified on hardware; A1 / A1 mini are verified to slice. |

## Quick start

```powershell
git clone https://github.com/genechenpoi-cell/one-plate.git
cd one-plate

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

copy config.example.yaml config.yaml     # then edit: printer host, OrcaSlicer path
copy .env.example .env                   # then fill PRINTER_ACCESS_CODE

python -m uvicorn app.main:app --host 0.0.0.0 --port 8848
```

Open `http://127.0.0.1:8848` on the PC, or `http://<your-pc-ip>:8848` from a phone on the same network.

Helper scripts:

- `scripts\start.ps1` — start the server in the foreground
- `scripts\install_auto_start.ps1` — auto-start on login
- `scripts\add_firewall_rule.ps1` — open port 8848 (run as Administrator)

## Configuration

`config.yaml` (git-ignored) — copy from `config.example.yaml`:

| Key | Meaning |
| --- | --- |
| `printer.host` | Printer LAN IP |
| `printer.name` / `printer.series` | Machine name, used to validate slice output |
| `printer.ftps_port` | FTPS port (990 on Bambu Lab) |
| `bed.size` | Bed size in mm, used when the preset does not define one |
| `bed.exclude_zones` | `[x0, y0, x1, y1]` rectangles models may not occupy |
| `arrange.*` | Spacing, margin, rotation, centering |
| `slicer.exe` | Full path to `orca-slicer.exe` |
| `server.bind_host` / `bind_port` | HTTP bind |
| `printers` (optional) | List of `{id, name, model, host}`; devices added in the UI live in `data/printers.json` and take precedence |

`.env` (git-ignored):

| Variable | Meaning |
| --- | --- |
| `PRINTER_ACCESS_CODE` | LAN access code of the first device |
| `PRINTER_ACCESS_CODE_<ID>` | Access code of the 2nd, 3rd… device (`ID` uppercased, non-alphanumeric → `_`) |
| `PRINTER_HOST` / `SLICER_EXE` | Optional overrides for the two machine-specific values |
| `MAKERWORLD_TOKEN` / `MAKERWORLD_COOKIE` | Optional, for MakerWorld link import |
| `APP_TOKEN` | Optional, token auth on the API |
| `HA_WEBHOOK_URL` | Optional, post job events to Home Assistant |

## Known limitations

- Bambu FTPS only (implicit TLS, `bblp` user); other brands are not supported.
- Support grading is a geometric heuristic, not a slicer simulation — it tells you where to look.
- Discovery is a TCP scan of port 990; a printer on another subnet or behind a firewall will not be found.
- MakerWorld scraping is best-effort; manual 3MF upload always works.
- `data/` (jobs, library, device list) is untracked on purpose — back it up separately.

## License

MIT — see [LICENSE](LICENSE).

This project calls OrcaSlicer as an external process; OrcaSlicer itself is AGPL-3.0 and is not bundled or redistributed here. Bambu Lab, P1S, A1 and MakerWorld are trademarks of their owners; this project is unaffiliated.
