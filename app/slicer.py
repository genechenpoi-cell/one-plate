"""调用 OrcaSlicer 命令行切片，并解析出打印时间与用料。

实测要点：
- `--load-settings` 只认 OrcaSlicer 自带 resources\\profiles 里的路径（预设名或外部路径都不行）；
- 参数用 list 形式传给 subprocess，由 Windows 侧统一加引号，避免空格把参数拆断；
- 切片产物是 .gcode.3mf，元数据在 Metadata/slice_info.config。
"""
from __future__ import annotations

import json
import subprocess
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

import yaml
from lxml import etree

from .threemf_reader import Project3MF, read_3mf

CUSTOM_VENDOR = "Custom"


@dataclass
class SliceResult:
    ok: bool
    output: Path | None = None
    print_time_s: int | None = None
    filament_g: float | None = None
    filaments: list[dict] | None = None
    error_code: str | None = None
    log_tail: str = ""

    @property
    def print_time_hms(self) -> str:
        if self.print_time_s is None:
            return "未知"
        s = int(self.print_time_s)
        return f"{s // 3600}h{(s % 3600) // 60:02d}m"


def load_presets(profiles_dir: Path) -> dict:
    """读 presets.yaml。

    支持两种写法：
    - 新版矩阵：machines × materials × qualities × plates 展开成组合，
      key = <机型>__<材料>__<质量>__<板型>，再追加 aliases 里的旧 key。
    - 旧版平铺：直接返回 presets 段。
    """
    path = profiles_dir / "presets.yaml"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if data.get("machines") and not data.get("presets"):
        return _expand_presets(data)
    return data.get("presets", {})


def _expand_presets(cfg: dict) -> dict:
    machines = cfg.get("machines") or {}
    materials = cfg.get("materials") or {}
    qualities = cfg.get("qualities") or {}
    plates = cfg.get("plates") or {}
    base = dict(cfg.get("base_overrides") or {})
    out: dict[str, dict] = {}
    for mk, m in machines.items():
        procs = m.get("processes") or {}
        for matk, fil in (m.get("filaments") or {}).items():
            mat = materials.get(matk) or {}
            for qk, q in qualities.items():
                proc = procs.get(qk)
                if not proc:
                    continue
                for pk, pl in plates.items():
                    key = f"{mk}__{matk}__{qk}__{pk}"
                    ovr = dict(base)
                    ovr["curr_bed_type"] = pl.get("value") or "Textured PEI Plate"
                    out[key] = {
                        "label": " · ".join([
                            m.get("label", mk), mat.get("label", matk),
                            q.get("label", qk), pl.get("label", pk),
                        ]),
                        "machine": m["machine"],
                        "process": proc,
                        "filament": fil,
                        "material": mat.get("material"),
                        "nozzle": 0.4,
                        "layer_height": q.get("layer_height"),
                        "bed": list(m.get("bed") or [256, 256, 256]),
                        "excludes": [list(e) for e in (m.get("excludes") or [])],
                        "machine_key": mk,
                        "material_key": matk,
                        "quality_key": qk,
                        "plate_key": pk,
                        "overrides": ovr,
                    }
    for alias, target in (cfg.get("aliases") or {}).items():
        if target in out:
            out[alias] = out[target]
    return out


def preset_meta(profiles_dir: Path) -> dict:
    """给前端下拉用：机型 / 材料 / 质量 / 板型 四组，外加默认 key。"""
    path = profiles_dir / "presets.yaml"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not data.get("machines"):
        return {}
    machines = data.get("machines") or {}
    return {
        "machines": [
            {"key": k, "label": v.get("label", k),
             "bed": list(v.get("bed") or [256, 256, 256]),
             "materials": list((v.get("filaments") or {}).keys())}
            for k, v in machines.items()
        ],
        "materials": [
            {"key": k, "label": v.get("label", k), "material": v.get("material")}
            for k, v in (data.get("materials") or {}).items()
        ],
        "qualities": [
            {"key": k, "label": v.get("label", k),
             "layer_height": v.get("layer_height")}
            for k, v in (data.get("qualities") or {}).items()
        ],
        "plates": [
            {"key": k, "label": v.get("label", k)}
            for k, v in (data.get("plates") or {}).items()
        ],
        "default": "P1S__pla_basic__q020__textured_pei",
    }


def bundle_root(exe: Path) -> Path:
    for cand in (exe.parent / "resources" / "profiles",
                 exe.parent.parent / "resources" / "profiles"):
        if (cand / "BBL").exists():
            return cand
    raise FileNotFoundError(f"找不到 {exe} 同级的 resources/profiles/BBL")


def _preset_index(root: Path) -> dict[str, dict[str, str]]:
    """扫描 resources/profiles 下所有 vendor manifest，建 preset 名 -> 相对路径 索引。"""
    out: dict[str, dict[str, str]] = {}
    for jf in root.glob("*.json"):
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(d, dict):
            continue
        idx: dict[str, str] = {}
        for key in ("machine_list", "process_list", "filament_list"):
            for item in d.get(key) or []:
                if isinstance(item, dict) and item.get("name") and item.get("sub_path"):
                    idx[item["name"]] = item["sub_path"]
        if idx:
            out[jf.stem] = idx
    return out


def _flatten_preset(root: Path, vendor: str, name: str,
                    idx: dict[str, dict[str, str]], depth: int = 0) -> dict:
    """按 inherits 链把预设展开成一份扁平配置。"""
    if depth > 12:
        return {}
    rel = idx.get(vendor, {}).get(name)
    if not rel:
        for v, m in idx.items():
            if name in m:
                vendor, rel = v, m[name]
                break
    if not rel:
        raise KeyError(f"预设 {name} 未在 vendor manifest 中登记")
    d = json.loads((root / vendor / rel).read_text(encoding="utf-8"))
    out: dict = {}
    parent = d.get("inherits")
    if parent:
        out.update(_flatten_preset(root, vendor, parent, idx, depth + 1))
    out.update({k: v for k, v in d.items() if k != "inherits"})
    return out


def _register_custom(root: Path, name: str, sub_path: str, list_key: str = "process_list") -> None:
    cj = root / f"{CUSTOM_VENDOR}.json"
    if not cj.exists():
        return
    d = json.loads(cj.read_text(encoding="utf-8"))
    lst = d.setdefault(list_key, [])
    if not any(isinstance(x, dict) and x.get("name") == name for x in lst):
        lst.append({"name": name, "sub_path": sub_path})
        cj.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_custom_process(exe: Path, name: str, machine_rel: str, process_rel: str,
                          overrides: dict) -> Path:
    """把 BBL 工艺链展开 + 套上覆盖参数，写成 Custom vendor 的自定义预设。

    Orca 的 --load-settings 只认 bundle 内已登记的预设（外部路径会被拒：
    "Preset was not found in the loaded bundle"），所以只能落在它自己的
    resources/profiles/Custom 下。每次切片前校验，被升级冲掉会自动重建。
    """
    root = bundle_root(exe)
    idx = _preset_index(root)
    proc_vendor, proc_path = process_rel.split("/", 1)
    full = _flatten_preset(root, proc_vendor, Path(proc_path).stem, idx)
    full.pop("inherits", None)
    full.update(overrides or {})

    out = root / CUSTOM_VENDOR / "process" / f"{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(full, ensure_ascii=False, indent=2)
    if not out.exists() or out.read_text(encoding="utf-8") != text:
        out.write_text(text, encoding="utf-8")
    _register_custom(root, name, f"process/{name}.json")
    return out


def ensure_custom_filament(exe: Path, slot: int, color: str,
                           base_rel: str = "BBL/filament/Bambu PLA Basic @BBL P1S 0.4 nozzle.json") -> Path:
    """按槽位 + 颜色生成一份扁平耗材预设，注册到 Custom vendor 的 filament_list。

    Orca 的 --load-filaments 只认 bundle 内已登记、且不能带 inherits 的预设：
    带 inherits 的副本会报 "Vendor bundle contains invalid presets"，
    所以先把 BBL 的 PLA 链展开成扁平配置，再套上颜色。
    """
    root = bundle_root(exe)
    idx = _preset_index(root)
    vendor, rel = base_rel.split("/", 1)
    full = _flatten_preset(root, vendor, Path(rel).stem, idx)
    full.pop("inherits", None)

    color = color.strip()
    if not color:
        color = "#FFFFFF"
    if not color.startswith("#"):
        color = "#" + color
    hexpart = color.lstrip("#").upper()
    name = f"one-plate fil{slot} {hexpart}"
    full.update({
        "name": name,
        "type": "filament",
        "instantiation": "true",
        "from": "system",
        "setting_id": f"HUBFIL{slot}_{hexpart}",
        "filament_colour": [color, color],
        "filament_settings_id": [name],
    })

    out = root / CUSTOM_VENDOR / "filament" / f"{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(full, ensure_ascii=False, indent=2)
    if not out.exists() or out.read_text(encoding="utf-8") != text:
        out.write_text(text, encoding="utf-8")
    _register_custom(root, name, f"filament/{name}.json", "filament_list")
    return out


def resolve_preset(exe: Path, preset: dict, profiles_dir: Path,
                   preset_key: str = "", extra_overrides: dict | None = None,
                   colors: list[str] | None = None) -> tuple[str, str]:
    """返回 (--load-settings 的值, --load-filaments 的值)，都是 bundle 内绝对路径。

    colors 长度 > 1 时按槽位生成多份耗材预设，用分号串起来交给 -load-filaments，
    配合 3MF 里的 model_settings.config 就能切出多色。
    """
    root = bundle_root(exe)
    machine = root / preset["machine"]
    overrides = dict(preset.get("overrides") or {})
    overrides.update(extra_overrides or {})
    if overrides:
        name = f"one-plate {preset_key or Path(preset['process']).stem}"
        process = ensure_custom_process(exe, name, preset["machine"],
                                        preset["process"], overrides)
    else:
        process = root / preset["process"]

    filament_parts: list[str] = []
    if colors and len(colors) > 1:
        for i, c in enumerate(colors, start=1):
            filament_parts.append(str(ensure_custom_filament(exe, i, c, preset["filament"])))
        filament_arg = ";".join(filament_parts)
        filament_paths = [Path(x) for x in filament_parts]
    else:
        filament_arg = str(root / preset["filament"])
        filament_paths = [root / preset["filament"]]

    missing = [p for p in [machine, process, *filament_paths] if not p.exists()]
    if missing:
        raise FileNotFoundError("预设文件缺失：" + "、".join(str(p) for p in missing))
    return f"{machine};{process}", filament_arg


# ---------------------------------------------------------------- slice_info

def _parse_slice_info(z: zipfile.ZipFile) -> tuple[int | None, float | None, list[dict]]:
    if "Metadata/slice_info.config" not in z.namelist():
        return None, None, []
    root = etree.fromstring(z.read("Metadata/slice_info.config"))
    plate = root.find("plate")
    if plate is None:
        return None, None, []
    meta = {m.get("key"): m.get("value") for m in plate.iterfind("metadata")}
    secs = None
    if meta.get("prediction"):
        try:
            secs = int(float(meta["prediction"]))
        except ValueError:
            secs = None
    grams = None
    if meta.get("weight"):
        try:
            grams = float(meta["weight"])
        except ValueError:
            grams = None
    used = []
    for f in plate.iterfind("filament"):
        used.append({
            "id": f.get("id"),
            "type": f.get("type"),
            "color": f.get("color"),
            "used_m": f.get("used_m"),
            "used_g": f.get("used_g"),
        })
    return secs, grams, used


def read_slice_info(path: Path) -> tuple[int | None, float | None, list[dict]]:
    with zipfile.ZipFile(path) as z:
        return _parse_slice_info(z)


# ---------------------------------------------------------------- 主流程

def slice_project(src_3mf: Path, out_dir: Path, preset: dict, exe: Path,
                  profiles_dir: Path, timeout_s: int = 600,
                  preset_key: str = "", extra_overrides: dict | None = None,
                  colors: list[str] | None = None) -> SliceResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "output.gcode.3mf"
    # 清掉上一次的产物，否则这次切片失败时会误读到旧文件、报成成功
    if out_path.exists():
        try:
            out_path.unlink()
        except OSError:
            pass

    try:
        settings, filaments = resolve_preset(exe, preset, profiles_dir, preset_key,
                                             extra_overrides=extra_overrides,
                                             colors=colors)
    except FileNotFoundError as e:
        return SliceResult(ok=False, error_code="SLICE_FAILED", log_tail=str(e))

    cmd = [
        str(exe),
        "--load-settings", settings,
        "--load-filaments", filaments,
        "--arrange", "0",
        "--slice", "0",
        "--export-3mf", str(out_path),
        str(src_3mf),
    ]

    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        out, _ = p.communicate(timeout=timeout_s)
        rc = p.returncode
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        return SliceResult(ok=False, error_code="SLICE_TIMEOUT",
                           log_tail=(out or "")[-800:])
    elapsed = time.time() - t0
    tail = "\n".join((out or "").strip().splitlines()[-10:])

    if not out_path.exists():
        return SliceResult(ok=False, error_code="SLICE_FAILED",
                           log_tail=f"rc={rc} 用时 {elapsed:.0f}s\n{tail}")

    secs, grams, used = read_slice_info(out_path)
    project = None
    try:
        project = read_3mf(out_path)
    except Exception:  # noqa: BLE001
        pass

    return SliceResult(
        ok=True, output=out_path, print_time_s=secs, filament_g=grams,
        filaments=used, log_tail=f"rc={rc} 用时 {elapsed:.0f}s",
    )


def build_src_summary(src_3mf: Path) -> str:
    return f"{src_3mf.name}"
