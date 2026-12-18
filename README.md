# one-plate

**One plate, done.**

Turn a pile of downloaded 3MF/STL models into a single printable plate: auto-arrange, grade each part for overhangs, toggle support per object, slice on your PC, and push the result straight to the printer's SD card — all from a phone browser on your LAN.

![3D plate preview](docs/preview-3d.png)

[中文完整手册](README.zh-CN.md)

## Why

Downloading parts one at a time usually means one plate per part: wasted bed space, wasted time, and a lot of babysitting. one-plate collects several models, packs them onto one bed with proper spacing and forbidden-zone avoidance, then handles the two things slicers are bad at telling you:

- **Which part will fail without support** — a geometric overhang check that catches "small foot, huge overhang" parts, not just overhang angle.
- **Which support you actually asked for** — a per-object switch, so one part can be forced on and another kept off in the same plate.

## Features

- **Multi-model plate assembly** — upload several 3MF/STL files (or pick from the local model library), choose which objects to print, set copies, colors and support per object.
- **Auto-arrange** — axis-aligned bounding boxes + rectpack, configurable spacing, margin, rotation, centering, and forbidden zones (e.g. the front-left cutter area).
- **Support grading** — every object gets `ok` / `warn` / `need` with a reason: large free-hanging span, thin bridge, or small contact footprint under a wide overhang.
- **Per-object support switch** — off means definitively no support (explicit `enable_support=0`); on forces the object's support on at a 60° threshold and reports how many support lines the slice actually produced.
- **3D preview** — WebGL plate view with drag/pinch/scroll, plus a per-object rotatable mini viewer inside the detail sheet.
- **Slice + push** — OrcaSlicer CLI with flattened process/filament presets (including multi-color AMS slots), then implicit-FTPS upload to the Bambu SD card with size verification.
- **Phone-first UI** — a single-page H5 that works on iOS Safari; no app, no account.
- **Model library & history** — every upload is kept locally for later reuse; finished plates stay in history.

## Requirements

| Item | Notes |
| --- | --- |
| Windows 10/11 | Developed and tested on Windows. Linux/macOS may work (paths and scripts are Windows-oriented). |
| Python 3.12 | Or use a portable runtime under `runtime/`. |
| [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer) 2.5+ | **Not bundled.** Install it and point `slicer.exe` at it. Its profile bundle must include your printer model. |
| Bambu Lab printer | LAN mode with an access code. P1S is the tested machine; other models need their own machine profile and `printer.series`. |

## Quick start

```powershell
git clone https://github.com/genechenpoi-cell/one-plate.git
cd one-plate

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

copy config.example.yaml config.yaml     # then edit: printer host + OrcaSlicer path
copy .env.example .env                   # then fill PRINTER_ACCESS_CODE

python -m uvicorn app.main:app --host 0.0.0.0 --port 8848
```

Open `http://127.0.0.1:8848` on the PC, or `http://<pc-lan-ip>:8848` from a phone. On Windows you can also use the helper scripts:

- `scripts\start.ps1` — start the server (foreground)
- `scripts\install_auto_start.ps1` — auto-start on login
- `scripts\add_firewall_rule.ps1` — open port 8848 (run as Administrator)

## Configuration

`config.yaml` (ignored by git) — copy from `config.example.yaml`:

| Key | Meaning |
| --- | --- |
| `printer.host` | Printer LAN IP |
| `printer.ftps_port` | FTPS port (990 on Bambu) |
| `printer.name` / `printer.series` | Machine name, used to validate slice output |
| `bed.size` | Bed size in mm |
| `bed.exclude_zones` | `[x0, y0, x1, y1]` rectangles models may not occupy |
| `arrange.spacing_mm` / `margin_mm` / `allow_rotate` / `center` | Packing behaviour |
| `slicer.exe` | Full path to `orca-slicer.exe` |
| `slicer.profiles_dir` | Profile folder (`profiles/` by default) |
| `server.bind_host` / `bind_port` | HTTP bind |
| `jobs.work_dir` / `keep_days` | Job storage and retention |

`.env` (ignored by git):

| Variable | Meaning |
| --- | --- |
| `PRINTER_ACCESS_CODE` | LAN access code from the printer screen |
| `PRINTER_HOST`, `SLICER_EXE` | Optional overrides for the two machine-specific config values |
| `MAKERWORLD_TOKEN` / `MAKERWORLD_COOKIE` | Optional, for MakerWorld link import |
| `APP_TOKEN` | Optional, enables token auth on the API |
| `HA_WEBHOOK_URL` | Optional, posts job events to Home Assistant |

## How it works

1. Parse uploaded 3MF plates into objects (size, volume, filament slots).
2. Arrange selected objects with bounding boxes + rectpack inside the bed minus forbidden zones.
3. Grade overhangs per object (sampled downward faces, span, contact footprint).
4. Write a merged 3MF with per-object `extruder` and object-level support flags.
5. Call OrcaSlicer CLI with flattened machine/process/filament presets.
6. Count `; FEATURE: Support` lines in the produced gcode and report them.
7. Upload the `.gcode.3mf` over implicit FTPS and verify the remote size.

## Support grading, briefly

- `need` — a downward face hangs far from any support, or the part stands on a tiny footprint under a wide overhang (the classic "small foot, huge overhang" failure).
- `warn` — a thin bridge or a span that is borderline; support may help, may also cause edge warping.
- `ok` — nothing significant.
- Toggling support **on** sets `enable_support=1` for that object with a 60° threshold; **off** sets `enable_support=0` explicitly. On does not guarantee lines: faces inside the angle threshold, faces shadowed by the part itself, or areas below the minimum support filter will still produce none. The result panel reports the actual count.

## Known limitations

- Bambu FTPS only (implicit TLS, `bblp` user). Other printers are not supported.
- `profiles/` ships a P1S 0.4 mm setup. Other machines need their machine profile plus `bed.size` and `printer.series` changes.
- MakerWorld link scraping is best-effort and can break when the site changes; manual 3MF upload always works.
- Support grading is a geometric heuristic, not a slicer simulation — it tells you where to look, it does not replace a sliced preview.
- Files are stored under `data/`, which is intentionally untracked; back it up separately.

## License

MIT — see [LICENSE](LICENSE).

This project calls OrcaSlicer as an external process; OrcaSlicer itself is AGPL-3.0 and is **not** bundled or redistributed here. Bambu Lab, P1S and MakerWorld are trademarks of their owners; this project is unaffiliated.
