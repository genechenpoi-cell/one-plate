"""任务状态机 + 单线程执行队列。

状态：created → downloading → parsed → arranging → arranged → slicing → uploading → done
任意环节出错 → failed（带 error_code 与 message）

同一时间只跑一个重活（下载/切片/上传），用单 worker 线程池串行化。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .arranger import arrange, render_svg
from .config import settings
from .makerworld import download_3mf, model_page_url, probe_model, resolve_link
from .notifier import notify
from .printer_ftps import upload_to_printer
from .scene import solid_volume
from .slicer import load_presets, slice_project
from .threemf_reader import Object3MF, read_3mf, read_any, summarize
from .threemf_writer import build_merged_3mf

# AMS 四槽的默认颜色，用户可在页面上改；只影响 gcode/预览里的颜色标记
DEFAULT_PALETTE = {1: "#FFFFFF", 2: "#000000", 3: "#C12E1F", 4: "#0066CC"}

# 高级参数白名单：键名必须在 Orca 的工艺预设里存在，值统一转成字符串
ADVANCED_ALLOW = {
    "layer_height", "initial_layer_print_height",
    "sparse_infill_density", "sparse_infill_pattern",
    "wall_loops", "top_shell_layers", "bottom_shell_layers",
    "enable_support", "support_type", "support_threshold_angle",
    "raft_layers", "brim_width", "brim_object_gap",
    "bridge_speed", "bridge_flow", "auxiliary_fan",
    "outer_wall_speed", "initial_layer_speed",
}

# 这些键在 BBL 预设里是"双挤出机"数组，P1S 只用第一项但格式必须保留
ARRAY_KEYS = {"outer_wall_speed", "initial_layer_speed", "bridge_speed", "auxiliary_fan"}

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="job")
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

TERMINAL = {"done", "failed"}


def _job_lock(job_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(job_id, threading.Lock())


# ---------------------------------------------------------------- 存取

def job_dir(job_id: str) -> Path:
    return settings.jobs_dir / job_id


def _job_file(job_id: str) -> Path:
    return job_dir(job_id) / "job.json"


def save(job: dict) -> dict:
    d = job_dir(job["id"])
    d.mkdir(parents=True, exist_ok=True)
    job["updated_at"] = time.time()
    # 原子写：先写 .tmp 再替换，后台线程并发读时不会读到写了一半的文件
    target = _job_file(job["id"])
    tmp = target.with_name(target.name + "-" + uuid.uuid4().hex[:6] + ".tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    return job


def load(job_id: str) -> dict | None:
    f = _job_file(job_id)
    for _ in range(3):
        if not f.exists():
            return None
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            time.sleep(0.05)
    return None


def _job_bed(job: dict) -> tuple[float, float, float]:
    b = job.get("bed") or settings.bed
    return tuple(float(x) for x in b)  # type: ignore[return-value]


def _job_excludes(job: dict) -> list[tuple[float, float, float, float]]:
    e = job.get("excludes")
    if e is None:
        return list(settings.exclude_zones)
    return [tuple(float(v) for v in z) for z in e]  # type: ignore[misc]


def create(links: list[str], preset: str, printer_id: str | None = None) -> dict:
    job_id = uuid.uuid4().hex[:10]
    pr = load_presets(settings.profiles_dir).get(preset) or {}
    job = {
        "id": job_id,
        "state": "created",
        "preset": preset,
        "printer_id": printer_id or settings.default_printer_id,
        "bed": list(pr.get("bed") or settings.bed),
        "excludes": [list(z) for z in (pr["excludes"] if "excludes" in pr else settings.exclude_zones)],
        "links": links,
        "models": [{"link": l, "ok": False} for l in links],
        "placements": [],
        "slice": {},
        "upload": {},
        "error_code": None,
        "message": "",
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    job_dir(job_id).mkdir(parents=True, exist_ok=True)
    save(job)
    return job


def _set(job: dict, state: str, **kw) -> dict:
    job["state"] = state
    job.update(kw)
    return save(job)


def _fail(job: dict, code: str, msg: str) -> dict:
    return _set(job, "failed", error_code=code, message=msg)


# ---------------------------------------------------------------- 各阶段

def _wait_link(instance_id: int | None, timeout: float = 300) -> bool:
    """等浏览器那边把直链交过来（写进 data/links.json）。"""
    if not instance_id:
        return False
    from . import links as link_pool
    deadline = time.time() + timeout
    while time.time() < deadline:
        if link_pool.get(instance_id):
            return True
        time.sleep(3)
    return False


def resolve_stage(job: dict) -> dict:
    """解析链接，尝试确认模型；下载失败不阻断，交给手动上传。"""
    with _job_lock(job["id"]):
        job = _set(job, "downloading")
        models = []
        for item in job["models"]:
            link = item["link"]
            info = resolve_link(link, settings.makerworld_cookie)
            if not info.ok:
                models.append({"link": link, "ok": False,
                               "error_code": info.error_code, "message": info.message})
                continue
            probe = probe_model(info.model_id, settings.base_url, settings.makerworld_cookie)
            entry = {
                "link": link,
                "ok": True,
                "model_id": info.model_id,
                "url": info.url or model_page_url(info.model_id, settings.base_url),
                "title": probe.get("title") or f"模型 {info.model_id}",
                "file": None,
                "plates": [],
                "selected_plate": 1,
                "copies": 1,
            }
            if not probe.get("ok"):
                entry["download_error"] = probe.get("message")
            else:
                # 不阻塞等直链：拿不到就让用户直接上传 3MF，立刻可用
                dl = download_3mf(info.model_id, settings.base_url,
                                  settings.makerworld_cookie, settings.cache_dir)
                if not dl.get("ok") and dl.get("error_code") == "NEED_LINK":
                    iid = (dl.get("instance") or {}).get("instance_id")
                    if iid:
                        need = job.setdefault("need_links", [])
                        if iid not in need:
                            need.append(iid)
                if dl.get("ok"):
                    entry["file"] = dl["path"]
                    entry.update(_read_plates(Path(dl["path"])))
                    _ensure_selection(entry)
                else:
                    entry["download_error"] = dl.get("message") or "请上传 3MF 文件"
                    entry["error_code"] = dl.get("error_code")
                    entry["need_upload"] = True
            models.append(entry)

        if all(not m.get("ok") for m in models):
            first = models[0]
            return _fail(job, first.get("error_code") or "LINK_INVALID",
                         first.get("message") or "全部链接都无法解析")

        job["models"] = models
        missing = [m for m in models if not m.get("file")]
        msg = ("链接已解析；下载受限的模型，请在卡片里「选择文件」上传 3MF"
               if missing else "链接已解析，文件已就位")
        return _set(job, "parsed", message=msg)


def _ensure_selection(entry: dict) -> None:
    """给模型补上“按件”选择清单：每个对象一行，默认可用、各 1 件、槽位 1。"""
    objs = [o for p in (entry.get("plates") or []) for o in (p.get("objects") or [])]
    if not objs:
        return
    sel = entry.get("object_selection")
    if not sel:
        entry["object_selection"] = [
            {"name": o.get("name"), "count": 1, "enabled": True,
             "color": 1, "support": "off",
             "w": o.get("w"), "d": o.get("d"), "h": o.get("h")} for o in objs]
        return
    names = {s.get("name") for s in sel}
    for o in objs:
        if o.get("name") not in names:
            sel.append({"name": o.get("name"), "count": 1, "enabled": True,
                        "color": 1, "support": "off",
                        "w": o.get("w"), "d": o.get("d"), "h": o.get("h")})
    for s in sel:
        if s.get("color") is None:
            s["color"] = 1
        if s.get("support") not in ("on", "off", "auto"):
            s["support"] = "off"


def _read_plates(path: Path) -> dict:
    project = read_any(path)
    plates = []
    for p in project.plates:
        plates.append({
            "index": p.index,
            "objects": [{
                "name": o.name,
                "w": round(o.footprint_box[0], 1),
                "d": round(o.footprint_box[1], 1),
                "h": round(o.height, 1),
                "volume_cm3": round(solid_volume(o.mesh.vertices, o.mesh.triangles) / 1000.0, 2),
            } for o in p.objects],
        })
    return {
        "plates": plates,
        "filaments": project.filaments,
        "layer_height": project.layer_height,
        "nozzle": project.nozzle_diameter,
        "summary": summarize(project),
    }


def attach_file(job: dict, index: int, path: Path, display_name: str | None = None,
                library_id: str | None = None) -> dict:
    """手动上传文件后调用：读盘信息并写回 job。

    display_name 只对"单对象文件"（STL/OBJ）生效，把对象名换成用户看到的文件名，
    否则列表里只会显示 model_0 这种内部名。
    """
    with _job_lock(job["id"]):
        job["models"][index]["ok"] = True
        job["models"][index]["file"] = str(path)
        if display_name:
            job["models"][index]["display"] = display_name
        if library_id:
            job["models"][index]["library_id"] = library_id
        job["models"][index].pop("download_error", None)
        job["models"][index].pop("error_code", None)
        job["models"][index].pop("need_upload", None)
        info = _read_plates(path)
        if display_name:
            plates = info.get("plates") or []
            if len(plates) == 1 and len(plates[0].get("objects") or []) == 1:
                plates[0]["objects"][0]["name"] = display_name
        job["models"][index].update(info)
        _ensure_selection(job["models"][index])
        return save(job)


def _support_override(sel_item: dict, advanced: dict) -> dict | None:
    """单件的支撑三态：auto=不覆盖（跟全局），on/off=写成 object 级覆盖。

    Orca 认 object 级 enable_support（已实测）。单件强制开时顺带把支撑类型/角度
    也钉在该件上，免得全局没开撑时类型取到空值。
    """
    mode = str(sel_item.get("support") or "auto").lower()
    if mode not in ("on", "off"):
        return None
    if mode == "off":
        return {"enable_support": "0"}
    ov = {"enable_support": "1"}
    st = str(advanced.get("support_type") or "tree(auto)")
    ov["support_type"] = st if st not in ("auto", "default") else "tree(auto)"
    # 关键：30° 阈值下 Orca 会认为"小孔自己能桥接"，网孔筒实测一条支撑都不生成；
    # 放到 60° 才真的兜住（实测 0 条 → 327 条）。用户显式设了角度就尊重用户。
    ang = advanced.get("support_threshold_angle")
    ov["support_threshold_angle"] = str(ang) if ang not in (None, "", "auto", "default") else "60"
    return ov


def arrange_stage(job: dict) -> dict:
    """读 3MF → 摆盘 → 写 merged.3mf + preview.svg。"""
    with _job_lock(job["id"]):
        job = _set(job, "arranging", error_code=None, message="")
        objects = []
        slots: list[int] = []
        obj_settings: list[dict] = []
        for m in job["models"]:
            if not m.get("ok") or not m.get("file"):
                continue
            if not Path(m["file"]).exists():
                shown = m.get("display") or Path(m["file"]).name
                return _fail(job, "FILE_GONE",
                             f"模型文件已删除：{shown}，请回首页重新上传")
            project = read_any(Path(m["file"]))
            plate_idx = int(m.get("selected_plate") or 1)
            plate = next((p for p in project.plates if p.index == plate_idx),
                         project.plates[0] if project.plates else None)
            if plate is None:
                continue
            sel = m.get("object_selection")
            if sel:
                by_name = {o.name: o for o in plate.objects}
                for s in sel:
                    if not s.get("enabled", True):
                        continue
                    n = max(0, min(20, int(s.get("count") or 1)))
                    obj = by_name.get(s.get("name"))
                    if obj is None and len(plate.objects) == 1:
                        obj = plate.objects[0]
                        # 单对象文件（STL）用页面上的显示名，别把内部文件名带进成品
                        if s.get("name"):
                            obj = Object3MF(object_id=obj.object_id, name=s["name"],
                                            mesh=obj.mesh, plate=obj.plate,
                                            settings=obj.settings)
                    if obj is None or n <= 0:
                        continue
                    try:
                        slot = max(1, min(4, int(s.get("color") or 1)))
                    except (TypeError, ValueError):
                        slot = 1
                    if not job.get("multicolor"):
                        slot = 1
                    ov = _support_override(s, job.get("advanced") or {})
                    objects.extend([obj] * n)
                    slots.extend([slot] * n)
                    obj_settings.extend([ov] * n)
            else:
                for _ in range(max(1, int(m.get("copies") or 1))):
                    objects.extend(plate.objects)
                    slots.extend([1] * len(plate.objects))
                    obj_settings.extend([None] * len(plate.objects))

        if not objects:
            return _fail(job, "LINK_INVALID", "没有可摆盘的对象，先补上 3MF 文件")

        bed = _job_bed(job)
        excl = _job_excludes(job)
        result = arrange(
            objects, bed, spacing=settings.spacing_mm,
            allow_rotate=settings.allow_rotate,
            excludes=excl, margin=settings.margin_mm,
            center=settings.center,
        )
        job["placements"] = result.to_dict()

        if not result.ok:
            job["state"] = "parsed"
            save(job)
            return _fail(job, result.error_code or "PLATE_FULL", result.message)

        merged = job_dir(job["id"]) / "merged.3mf"
        build_merged_3mf(objects, result, merged, extruders=slots,
                         object_settings=obj_settings)
        svg = render_svg(result, bed, job_dir(job["id"]) / "preview.svg",
                         excludes=excl, objects=objects)
        job["slots"] = slots
        job = _set(job, "arranged", message=result.message,
                   merged=str(merged), preview=str(svg))
        if job.get("auto_chain"):
            # 一键模式：摆完直接切片 + 上传，不用再点“发送”
            _executor.submit(slice_upload_stage, load(job["id"]))
        return job


def job_palette(job: dict) -> dict[int, str]:
    """完整的四槽色板（默认值 + 用户设置）。"""
    pal = dict(DEFAULT_PALETTE)
    for k, v in (job.get("palette") or {}).items():
        try:
            i = int(k)
        except (TypeError, ValueError):
            continue
        if 1 <= i <= 4 and isinstance(v, str) and v.strip():
            pal[i] = v.strip()
    return pal


def _adv_overrides(job: dict) -> dict:
    """把页面上的高级参数翻成 Orca 覆盖项，只放行白名单里的键。"""
    out: dict = {}
    for k, v in (job.get("advanced") or {}).items():
        if k not in ADVANCED_ALLOW or v in (None, "", "auto", "default"):
            continue
        if k in ARRAY_KEYS:
            out[k] = [str(v), str(v)]
        else:
            out[k] = str(v)
    return out


def _job_colors(job: dict) -> list[str] | None:
    """按用到的最大槽位返回颜色表；单色（或没勾多色）时返回 None。"""
    if not job.get("multicolor"):
        return None
    slots = job.get("slots") or []
    top = 1
    for s in slots:
        try:
            top = max(top, int(s or 1))
        except (TypeError, ValueError):
            pass
    if top <= 1:
        return None
    pal = dict(DEFAULT_PALETTE)
    for k, v in (job.get("palette") or {}).items():
        try:
            i = int(k)
        except (TypeError, ValueError):
            continue
        if 1 <= i <= 4 and isinstance(v, str) and v.strip():
            pal[i] = v.strip()
    return [pal[i] for i in range(1, top + 1)]


def _count_supports(output: Path) -> dict:
    """统计这一盘切出来多少支撑：用 gcode 里的 ; FEATURE: 标记。"""
    import collections
    import zipfile

    try:
        z = zipfile.ZipFile(output)
    except Exception:  # noqa: BLE001
        return {}
    names = [n for n in z.namelist() if n.endswith("plate_1.gcode")]
    if not names:
        return {}
    try:
        g = z.read(names[0]).decode("utf-8", "ignore")
    except Exception:  # noqa: BLE001
        return {}
    c = collections.Counter(l.strip() for l in g.splitlines() if l.startswith("; FEATURE:"))
    return {"lines": int(c.get("; FEATURE: Support", 0)),
            "interface": int(c.get("; FEATURE: Support interface", 0))}


def slice_upload_stage(job: dict) -> dict:
    """切片 → 上传 → 通知。"""
    with _job_lock(job["id"]):
        merged = job.get("merged")
        if not merged or not Path(merged).exists():
            return _fail(job, "SLICE_FAILED", "没有 merged.3mf，先执行摆盘")

        presets = load_presets(settings.profiles_dir)
        preset = presets.get(job.get("preset") or "pla_basic_020")
        if preset is None:
            return _fail(job, "SLICE_FAILED", f"预设 {job.get('preset')} 不存在")

        job = _set(job, "slicing", error_code=None, message="")
        res = slice_project(Path(merged), job_dir(job["id"]), preset,
                            settings.slicer_exe, settings.profiles_dir,
                            settings.slicer_timeout_s,
                            preset_key=job.get("preset") or "pla_basic_020",
                            extra_overrides=_adv_overrides(job),
                            colors=_job_colors(job))
        if not res.ok:
            return _fail(job, res.error_code or "SLICE_FAILED",
                         res.log_tail or "切片失败")

        stats = _count_supports(Path(res.output))
        stats["wanted"] = any(
            str(s.get("support") or "") == "on"
            for m in (job.get("models") or [])
            for s in (m.get("object_selection") or []))
        stats["checked_at"] = time.time()
        job["slice"] = {
            "print_time_s": res.print_time_s,
            "print_time": res.print_time_hms,
            "filament_g": res.filament_g,
            "filaments": res.filaments,
            "output": str(res.output),
            "support": stats,
        }

        from .printers_store import resolve as resolve_printer
        device = resolve_printer(job.get("printer_id"))
        access_code = device.get("access_code") or ""
        printer_host = device.get("host") or settings.printer_host
        if not access_code:
            job["upload"] = {"ok": False, "error_code": "PRINTER_UNREACHABLE",
                             "message": "没有配置访问码，切片完成但没上传"}
            _set(job, "failed", error_code="PRINTER_UNREACHABLE",
                 message=f"切片完成，但设备「{device.get('name')}」还没有访问码，无法上传")
            notify(settings.ha_webhook, {
                "event": "slice_ok_no_upload", "job": job["id"],
                "file": Path(res.output).name, "print_time": res.print_time_hms,
            })
            return job

        job = _set(job, "uploading")
        stamp = time.strftime("%m%d_%H%M")
        pcs = len((job.get("placements") or {}).get("placements") or [])
        mins = int(round((res.print_time_s or 0) / 60.0))
        grams = int(round(res.filament_g or 0))
        # 文件名带件数/时长/克数，Handy 里一眼能看出这盘是什么规模
        remote = f"plate_{stamp}_{pcs}pc_{mins}m_{grams}g"
        up = upload_to_printer(Path(res.output), printer_host,
                               access_code, remote)
        job["upload"] = {"ok": up.ok, "remote": up.remote, "size": up.size,
                         "error_code": up.error_code, "message": up.message}

        if not up.ok:
            notify(settings.ha_webhook, {"event": "upload_failed", "job": job["id"],
                                         "message": up.message})
            return _fail(job, up.error_code or "SD_ERROR", up.message)

        notify(settings.ha_webhook, {
            "event": "upload_ok", "job": job["id"], "file": up.remote,
            "print_time": res.print_time_hms, "filament_g": res.filament_g,
        })
        return _set(job, "done", message=f"已上传到 SD 卡：{up.remote}")


# ---------------------------------------------------------------- 对外调度

def _guard(job: dict, fn) -> dict:
    """worker 兜底：异常一律落 failed，避免 job 卡在中间态。"""
    try:
        return fn(job)
    except Exception as e:  # noqa: BLE001
        cur = load(job["id"]) or job
        return _fail(cur, "INTERNAL", f"{type(e).__name__}: {e}")


def submit(job_id: str, stage: str) -> dict:
    """把某个阶段推进到单线程队列，返回当前 job 快照。"""
    job = load(job_id)
    if job is None:
        raise KeyError(job_id)
    fn = {"resolve": resolve_stage, "arrange": arrange_stage,
          "slice": slice_upload_stage}.get(stage)
    if fn is None:
        raise ValueError(f"未知阶段 {stage}")
    _executor.submit(_guard, job, fn)
    return job


def submit_and_wait(job_id: str, stage: str, timeout: float = 300) -> dict:
    """摆盘这类需要立刻给结果的阶段，用同步方式。"""
    job = load(job_id)
    if job is None:
        raise KeyError(job_id)
    fn = {"resolve": resolve_stage, "arrange": arrange_stage,
          "slice": slice_upload_stage}[stage]
    fut = _executor.submit(_guard, job, fn)
    fut.result(timeout=timeout)
    return load(job_id) or job


# ---------------------------------------------------------------- 清理

def list_history(limit: int = 40) -> list[dict]:
    """历史记录：扫 jobs 目录里的 job.json，按时间倒序。"""
    root = settings.jobs_dir
    items: list[dict] = []
    if not root.exists():
        return items
    for d in root.iterdir():
        if not d.is_dir():
            continue
        job = load(d.name)
        if not job:
            continue
        models = job.get("models") or []
        if not models:
            continue
        sl = job.get("slice") or {}
        up = job.get("upload") or {}
        first = models[0]
        title = first.get("title") or first.get("display") or Path(first.get("file") or "").stem
        files_ok = all(m.get("file") and Path(m["file"]).exists() for m in models)
        pieces = len((job.get("placements") or {}).get("placements") or [])
        items.append({
            "id": job["id"],
            "created_at": job.get("created_at", 0),
            "state": job.get("state"),
            "pieces": pieces,
            "print_time": sl.get("print_time"),
            "filament_g": sl.get("filament_g"),
            "remote": up.get("remote"),
            "title": title or "未命名",
            "preview": (d / "preview.svg").exists(),
            "can_reuse": bool(files_ok),
            "multicolor": bool(job.get("multicolor")),
            "error_code": job.get("error_code"),
        })
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return items[:limit]


def create_from_library(ids: list[str], preset: str, printer_id: str | None = None) -> dict:
    """直接在模型库里选好文件建任务，等价于上传后进入选件页。"""
    from . import library as libmod

    items = []
    for fid in ids:
        meta = libmod.get(fid)
        if not meta or meta.get("deleted"):
            raise ValueError("模型不存在或已删除：" + str(fid))
        path = libmod.file_of(fid)
        if path is None or not Path(path).exists():
            raise ValueError("模型文件已删除：" + (meta.get("name") or str(fid)))
        items.append((fid, meta.get("name") or Path(path).stem, Path(path)))
    if not items:
        raise ValueError("没有选中任何模型")

    job = create([], preset, printer_id)
    job["models"] = [{"ok": False} for _ in items]
    save(job)
    for i, (fid, name, path) in enumerate(items):
        job = attach_file(job, i, path, display_name=name, library_id=fid)
    return _set(job, "parsed", message="已载入 %d 个模型，可直接选件" % len(items))


def reuse_job(job_id: str, printer_id: str | None = None) -> dict:
    """用历史任务的文件与选件重建一个新任务，直接回到选件页。"""
    old = load(job_id)
    if old is None:
        raise KeyError(job_id)
    models = old.get("models") or []
    if not models:
        raise ValueError("这条历史没有可复用的模型")
    for m in models:
        f = m.get("file")
        if not f or not Path(f).exists():
            shown = m.get("display") or Path(f or "").name or "未知文件"
            raise ValueError(f"模型文件已删除：{shown}")
    job = create([], old.get("preset") or "pla_basic_020", printer_id)
    job["models"] = [dict(m, ok=True) for m in models]
    job["multicolor"] = bool(old.get("multicolor"))
    job["palette"] = old.get("palette") or {}
    job["advanced"] = old.get("advanced") or {}
    job["reused_from"] = job_id
    save(job)
    return _set(job, "parsed", message="已载入历史任务，可直接调整后重新摆盘")


def cleanup_old(keep_days: int | None = None) -> int:
    keep = keep_days if keep_days is not None else settings.keep_days
    cutoff = time.time() - keep * 86400
    removed = 0
    root = settings.jobs_dir
    if not root.exists():
        return 0
    for d in root.iterdir():
        if not d.is_dir():
            continue
        f = d / "job.json"
        if not f.exists():
            continue
        try:
            job = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if job.get("created_at", 0) < cutoff and job.get("state") in TERMINAL:
            for p in sorted(d.rglob("*"), reverse=True):
                try:
                    p.unlink() if p.is_file() else p.rmdir()
                except OSError:
                    pass
            try:
                d.rmdir()
            except OSError:
                pass
            removed += 1
    return removed
