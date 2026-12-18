"""FastAPI 入口与路由。

启动：E:\\one-plate\\runtime\\python312\\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8848
（在 E:\\one-plate 目录下执行）
"""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import Body, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import discovery
from . import jobs as jobmod
from . import printers_store
from . import library as libmod
from .config import settings
from .printer_ftps import check_printer
from .scene import build_scene
from .slicer import load_presets, preset_meta

app = FastAPI(title="one-plate", version="0.1.0")


# ---------------------------------------------------------------- 鉴权

def _auth(token: str | None, query_token: str | None) -> None:
    """配置了 APP_TOKEN 才校验；空值表示局域网内不校验（便于首次调试）。"""
    if not settings.app_token:
        return
    if (token or "") == settings.app_token or (query_token or "") == settings.app_token:
        return
    raise HTTPException(status_code=401, detail="APP_TOKEN 不正确")


# ---------------------------------------------------------------- 基础

MESH_SUFFIX = (".3mf", ".stl", ".obj")


@app.get("/api/health")
def health() -> dict:
    printer_ok, printer_msg = check_printer(settings.printer_host, settings.access_code)
    return {
        "service": "ok",
        "version": app.version,
        "printer": {"host": settings.printer_host, "reachable": printer_ok, "message": printer_msg},
        "slicer": {"exe": str(settings.slicer_exe), "exists": settings.slicer_exe.exists()},
        "access_code_configured": bool(settings.access_code),
    }


# ---------------------------------------------------------------- 多设备

@app.get("/api/printers")
def printers_list(x_app_token: str | None = Header(default=None),
                  t: str | None = Query(default=None)) -> dict:
    """已配置的设备 + 990 端口在线状态（并发探活，2 秒超时）。"""
    _auth(x_app_token, t)
    items = [dict(d) for d in (settings.printers or [])]
    from concurrent.futures import ThreadPoolExecutor
    from .printer_ftps import check_printer

    def _probe(d: dict) -> dict:
        ok, msg = check_printer(d.get("host") or "", "", settings.printer_ftps_port)
        return {"reachable": ok, "message": msg}

    with ThreadPoolExecutor(max_workers=4) as ex:
        probes = list(ex.map(_probe, items))
    for d, pr_info in zip(items, probes):
        d.update({"reachable": pr_info["reachable"], "reach_msg": pr_info["message"]})
        d["has_code"] = bool(d.get("access_code"))
        d.pop("access_code", None)
    return {"printers": items, "default": settings.default_printer_id}


@app.post("/api/printers/discover")
def printers_discover(payload: dict = Body(default={}),
                      x_app_token: str | None = Header(default=None),
                      t: str | None = Query(default=None)) -> dict:
    """扫当前网段的 990 端口，返回所有 banner 带 BBL 的设备。"""
    _auth(x_app_token, t)
    hint = str(payload.get("subnet") or "")
    if not hint:
        known = [d.get("host") for d in (settings.printers or []) if d.get("host")]
        hint = known[0] if known else ""
    subnet = discovery.detect_subnet(hint)
    found = discovery.scan(subnet)
    have = {d.get("host") for d in (settings.printers or [])}
    for f in found:
        f["configured"] = f["host"] in have
    return {"subnet": subnet, "found": found}


@app.post("/api/printers")
def printers_upsert(payload: dict = Body(...),
                    x_app_token: str | None = Header(default=None),
                    t: str | None = Query(default=None)) -> dict:
    """新增 / 更新一台设备；访问码写进 .env，不进清单。"""
    _auth(x_app_token, t)
    host = str(payload.get("host") or "").strip()
    if not host:
        raise HTTPException(status_code=400, detail="host 不能为空")
    pid = str(payload.get("id") or "") or None
    if pid == "default":
        pid = None
    try:
        dev = printers_store.upsert(
            name=str(payload.get("name") or ""),
            model=str(payload.get("model") or "P1S"),
            host=host, pid=pid,
            access_code=str(payload.get("access_code") or ""),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    public = {k: v for k, v in dev.items() if k != "access_code"}
    public["has_code"] = bool(dev.get("access_code"))
    return {"ok": True, "printer": public}


@app.get("/api/presets")
def presets(x_app_token: str | None = Header(default=None),
            t: str | None = Query(default=None)) -> dict:
    """预设矩阵：完整组合列表 + 机型/材料/质量/板型四组元数据。

    前端按 机型×材料×质量×板型 四个下拉拼 key；后端多给一份 meta 只为了让
    下拉能联动（A1 mini 没有 ABS 这类差异靠 meta.machines[].materials 表达）。
    """
    _auth(x_app_token, t)
    data = load_presets(settings.profiles_dir)
    meta = preset_meta(settings.profiles_dir)
    return {
        "presets": [
            {"id": k, "label": v.get("label", k), "material": v.get("material"),
             "layer_height": v.get("layer_height"),
             "machine": v.get("machine_key"), "mat": v.get("material_key"),
             "quality": v.get("quality_key"), "plate": v.get("plate_key"),
             "bed": v.get("bed")}
            for k, v in data.items() if "__" in k
        ],
        **meta,
    }


# ---------------------------------------------------------------- 任务

@app.post("/api/jobs")
def create_job(payload: dict = Body(...),
               x_app_token: str | None = Header(default=None),
               t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    links = [str(x).strip() for x in (payload.get("links") or []) if str(x).strip()]
    if not links:
        raise HTTPException(status_code=400, detail="links 为空")
    if len(links) > 12:
        raise HTTPException(status_code=400, detail="一次最多 12 个链接")
    preset = payload.get("preset") or "pla_basic_020"
    job = jobmod.create(links, preset)
    jobmod.submit(job["id"], "resolve")
    return {"id": job["id"], "state": job["state"]}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, x_app_token: str | None = Header(default=None),
            t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return job


@app.post("/api/jobs/upload")
def upload_job(files: list[UploadFile] = File(...),
               preset: str = Query(default="pla_basic_020"),
               printer_id: str | None = Query(default=None),
               auto: bool = Query(default=True),
               x_app_token: str | None = Header(default=None),
               t: str | None = Query(default=None)) -> dict:
    """不贴链接，直接传 3MF：建任务 → 自动排版 → 切片 → 传 SD 卡。"""
    _auth(x_app_token, t)
    if not files:
        raise HTTPException(status_code=400, detail="没有文件")
    job = jobmod.create([], preset, printer_id)
    job["models"] = [{"link": "", "ok": False} for _ in files]
    job["auto_chain"] = bool(auto)
    jobmod.save(job)

    src = jobmod.job_dir(job["id"]) / "src"
    src.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(files):
        fname = f.filename or ""
        suffix = Path(fname).suffix.lower()
        if suffix not in MESH_SUFFIX:
            raise HTTPException(status_code=400, detail="只接受 .3mf / .stl / .obj 文件")
        target = src / f"model_{i}{suffix}"
        with target.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        try:
            meta = libmod.add(target, Path(fname).stem, job["id"])
            saved, lib_id = Path(meta["file"]), meta["id"]
            target.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            saved, lib_id = target, None
        job = jobmod.attach_file(job, i, saved, display_name=Path(fname).stem,
                                 library_id=lib_id)

    job["state"] = "arranging"
    job["message"] = "文件已收到，正在排版…"
    jobmod.save(job)
    jobmod.submit(job["id"], "arrange")
    _warm_thumbs(job["id"])
    return jobmod.load(job["id"])


@app.post("/api/jobs/{job_id}/files")
def upload_files(job_id: str, index: int = Query(...),
                 files: list[UploadFile] = File(...),
                 x_app_token: str | None = Header(default=None),
                 t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if index < 0 or index >= len(job["models"]):
        raise HTTPException(status_code=400, detail="index 越界")

    src = jobmod.job_dir(job_id) / "src"
    src.mkdir(parents=True, exist_ok=True)
    saved = None
    for f in files:
        fname = f.filename or ""
        suffix = Path(fname).suffix.lower()
        if suffix not in MESH_SUFFIX:
            raise HTTPException(status_code=400, detail="只接受 .3mf / .stl / .obj 文件")
        target = src / f"model_{index}{suffix}"
        with target.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        shown = Path(fname).stem
        try:
            meta = libmod.add(target, shown, job_id)
            saved, lib_id = Path(meta["file"]), meta["id"]
            target.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            saved, lib_id = target, None
    if saved is None:
        raise HTTPException(status_code=400, detail="没有收到文件")
    job = jobmod.attach_file(job, index, saved, display_name=shown, library_id=lib_id)
    return {"ok": True, "file": str(saved), "model": job["models"][index]}


@app.put("/api/jobs/{job_id}/selection")
def set_selection(job_id: str, payload: dict = Body(...),
                  x_app_token: str | None = Header(default=None),
                  t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    for sel in payload.get("models") or []:
        i = int(sel.get("index", -1))
        if 0 <= i < len(job["models"]):
            if sel.get("selected_plate") is not None:
                job["models"][i]["selected_plate"] = int(sel["selected_plate"])
            if sel.get("copies") is not None:
                job["models"][i]["copies"] = max(1, min(20, int(sel["copies"])))
    jobmod.save(job)
    return {"ok": True}


@app.put("/api/jobs/{job_id}/objects")
def set_objects(job_id: str, payload: dict = Body(...),
                x_app_token: str | None = Header(default=None),
                t: str | None = Query(default=None)) -> dict:
    """按件设置数量 / 是否入选。selection: [{name,count,enabled,w,d,h}]"""
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    idx = int(payload.get("index", -1))
    if idx < 0 or idx >= len(job["models"]):
        raise HTTPException(status_code=400, detail="index 越界")
    sel = []
    for s in payload.get("selection") or []:
        name = str(s.get("name") or "")
        if not name:
            continue
        try:
            cnt = int(s.get("count") if s.get("count") is not None else 1)
        except Exception:  # noqa: BLE001
            cnt = 1
        try:
            slot = max(1, min(4, int(s.get("color") or 1)))
        except (TypeError, ValueError):
            slot = 1
        sup = str(s.get("support") or "auto").lower()
        if sup not in ("on", "off", "auto"):
            sup = "auto"
        sel.append({"name": name, "count": max(0, min(20, cnt)),
                    "enabled": bool(s.get("enabled", True)), "color": slot,
                    "support": sup,
                    "w": s.get("w"), "d": s.get("d"), "h": s.get("h")})
    job["models"][idx]["object_selection"] = sel
    jobmod.save(job)
    return {"ok": True, "count": len(sel)}


@app.put("/api/jobs/{job_id}/advanced")
def set_advanced(job_id: str, payload: dict = Body(...),
                 x_app_token: str | None = Header(default=None),
                 t: str | None = Query(default=None)) -> dict:
    """高级切片参数与 AMS 色板：只落库，切片时按白名单叠加到预设上。"""
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    adv = payload.get("advanced")
    if isinstance(adv, dict):
        clean = {}
        for k, v in adv.items():
            k = str(k)
            if k not in jobmod.ADVANCED_ALLOW:
                continue
            if v in (None, "", "auto", "default"):
                continue
            clean[k] = str(v)
        job["advanced"] = clean
    if "multicolor" in payload:
        job["multicolor"] = bool(payload.get("multicolor"))
    pal = payload.get("palette")
    if isinstance(pal, dict):
        cur = job.setdefault("palette", {})
        for k, v in pal.items():
            try:
                i = int(k)
            except (TypeError, ValueError):
                continue
            if 1 <= i <= 4 and isinstance(v, str) and v.strip():
                cur[str(i)] = v.strip()
    jobmod.save(job)
    return {"ok": True, "advanced": job.get("advanced") or {},
            "palette": job.get("palette") or {}}


@app.post("/api/jobs/{job_id}/arrange")
def do_arrange(job_id: str, x_app_token: str | None = Header(default=None),
               t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    try:
        job = jobmod.submit_and_wait(job_id, "arrange", timeout=180)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"摆盘异常：{type(e).__name__}: {e}")
    return {
        "ok": job["state"] in ("arranged",),
        "state": job["state"],
        "placements": job.get("placements", {}),
        "error_code": job.get("error_code"),
        "message": job.get("message"),
        "preview": f"/api/jobs/{job_id}/preview.svg" if job.get("preview") else None,
    }


_PROJ_CACHE: dict[tuple[str, float], object] = {}


def _thumb_path(job_id: str, model: int, name: str, size: int) -> Path:
    safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in name)
    return jobmod.job_dir(job_id) / "thumbs" / f"m{model}_{safe}_{size}.png"


def _load_project(src: Path):
    from .threemf_reader import read_any
    key = (str(src), src.stat().st_mtime)
    project = _PROJ_CACHE.get(key)
    if project is None:
        project = read_any(src)
        if len(_PROJ_CACHE) > 6:
            _PROJ_CACHE.clear()
        _PROJ_CACHE[key] = project
    return project


def _build_thumb(job_id: str, model: int, name: str, size: int) -> Path | None:
    """生成（并缓存到磁盘）单个对象的缩略图。"""
    out = _thumb_path(job_id, model, name, size)
    if out.exists() and out.stat().st_size > 0:
        return out

    job = jobmod.load(job_id)
    if not job or model >= len(job["models"]):
        return None
    src = job["models"][model].get("file")
    if not src:
        return None

    from .thumb import render_object_png
    project = _load_project(Path(src))
    plate_idx = int(job["models"][model].get("selected_plate") or 1)
    plate = next((x for x in project.plates if x.index == plate_idx),
                 project.plates[0] if project.plates else None)
    obj = None
    if plate is not None:
        obj = next((o for o in plate.objects if o.name == name), None)
        if obj is None and len(plate.objects) == 1:
            obj = plate.objects[0]
    if obj is None:
        return None

    png = render_object_png(obj.mesh.vertices, obj.mesh.triangles, size=max(size, 128))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png)
    return out


def _warm_thumbs(job_id: str) -> None:
    """后台把所有对象的缩略图先生成好，前端打开就该是现成的。"""
    import threading

    def run():
        try:
            job = jobmod.load(job_id)
            if not job:
                return
            for i, m in enumerate(job["models"]):
                if not m.get("file"):
                    continue
                for s in (m.get("object_selection") or []):
                    try:
                        _build_thumb(job_id, i, s["name"], 112)
                    except Exception:  # noqa: BLE001
                        pass
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=run, daemon=True).start()


@app.get("/api/jobs/{job_id}/thumb")
def object_thumb(job_id: str,
                 model: int = Query(..., ge=0),
                 name: str = Query(...),
                 size: int = Query(default=112, ge=48, le=512),
                 x_app_token: str | None = Header(default=None),
                 t: str | None = Query(default=None)):
    """单个对象的等轴视图缩略图（PNG），选件列表用。"""
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if model >= len(job["models"]):
        raise HTTPException(status_code=400, detail="index 越界")
    out = _build_thumb(job_id, model, name, size)
    if out is None:
        raise HTTPException(status_code=404, detail="找不到这个对象")
    from fastapi.responses import Response
    return Response(content=out.read_bytes(), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=1800"})


@app.get("/api/jobs/{job_id}/object-mesh")
def object_mesh(job_id: str,
                model: int = Query(..., ge=0),
                name: str = Query(...),
                tris: int = Query(default=12000, ge=400, le=30000),
                x_app_token: str | None = Header(default=None),
                t: str | None = Query(default=None)):
    """单件网格包：选件页里那个能转的 3D 小窗用（不需要先摆盘）。"""
    import json

    import numpy as np

    from .scene import _b64f, _b64u, _b64u16, _normals, _simplify, solid_volume

    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if model >= len(job["models"]):
        raise HTTPException(status_code=400, detail="index 越界")
    src = job["models"][model].get("file")
    if not src:
        raise HTTPException(status_code=404, detail="没有源文件")

    safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in name)
    base = Path(job["models"][model]["file"]).parent
    cache = base / "meshes" / f"{safe}_{tris}.json"
    if cache.exists() and cache.stat().st_size > 0:
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass

    project = _load_project(Path(src))
    plate_idx = int(job["models"][model].get("selected_plate") or 1)
    plate = next((x for x in project.plates if x.index == plate_idx),
                 project.plates[0] if project.plates else None)
    obj = None
    if plate is not None:
        obj = next((o for o in plate.objects if o.name == name), None)
        if obj is None and len(plate.objects) == 1:
            obj = plate.objects[0]
    if obj is None:
        raise HTTPException(status_code=404, detail="找不到这个对象")

    v = np.asarray(obj.mesh.vertices, dtype=np.float64)
    tt = np.asarray(obj.mesh.triangles, dtype=np.int64)
    if len(v) == 0 or len(tt) == 0:
        raise HTTPException(status_code=404, detail="这个对象没有网格")
    lo, hi = v.min(axis=0), v.max(axis=0)
    center = np.array([(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2]])
    v2, t2 = _simplify(v - center, tt, int(tris))
    n2 = _normals(np.asarray(v2, dtype=np.float64), np.asarray(t2, dtype=np.int64))
    u16 = len(v2) <= 65535
    res = {
        "name": name,
        "dims": [round(float(x), 2) for x in (hi - lo)],
        "volume_cm3": round(solid_volume(v, tt) / 1000.0, 2),
        "verts": int(len(v2)),
        "tris": int(len(t2)),
        "tv": _b64f(v2),
        "tn": _b64f(n2),
        "ti": (_b64u16(t2) if u16 else _b64u(t2)),
        "idx_bytes": 2 if u16 else 4,
    }
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(res), encoding="utf-8")
        tmp.replace(cache)
    except Exception:  # noqa: BLE001
        pass
    return res


@app.get("/api/jobs/{job_id}/overhang")
def overhang_points(job_id: str, x_app_token: str | None = Header(default=None),
                    t: str | None = Query(default=None)) -> dict:
    """3D 预览里的悬空红点：每个对象一组世界坐标点 + 评级。

    单独一个接口，是因为它要逐件跑几何分析（几秒），不能拖慢首屏 scene。
    """
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    cached = job.get("overhang")
    if isinstance(cached, dict) and cached.get("objects"):
        return cached
    merged = job.get("merged")
    if not merged or not Path(merged).exists():
        raise HTTPException(status_code=404, detail="先摆盘才有悬空分析")
    from .scene import overhang_of
    try:
        res = {"ok": True, "objects": overhang_of(Path(merged))}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"悬空分析失败：{type(e).__name__}: {e}")
    job["overhang"] = res
    jobmod.save(job)
    return res


@app.get("/api/jobs/{job_id}/scene")
def scene(job_id: str, x_app_token: str | None = Header(default=None),
          t: str | None = Query(default=None)) -> dict:
    """3D 预览用的网格包（base64 float32 顶点/法线 + uint32 索引）。"""
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    merged = job.get("merged")
    if not merged or not Path(merged).exists():
        raise HTTPException(status_code=404, detail="先摆盘才有 3D 预览")
    try:
        return build_scene(Path(merged), jobmod._job_bed(job), jobmod._job_excludes(job),
                           palette=jobmod.job_palette(job))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"3D 预览生成失败：{type(e).__name__}: {e}")


@app.get("/api/jobs/{job_id}/preview.svg")
def preview(job_id: str, t: str | None = Query(default=None)) -> FileResponse:
    _auth(None, t)
    job = jobmod.load(job_id)
    if job is None or not job.get("preview"):
        raise HTTPException(status_code=404, detail="没有预览")
    path = Path(job["preview"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="预览文件不存在")
    return FileResponse(path, media_type="image/svg+xml")


# ---------------------------------------------------------------- 模型库 / 历史

def _lib_thumb(fid: str, name: str, size: int) -> Path | None:
    src = libmod.file_of(fid)
    if src is None:
        return None
    safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in name)
    out = libmod.lib_root() / fid / "thumbs" / f"{safe}_{size}.png"
    if out.exists() and out.stat().st_size > 0:
        return out
    from .threemf_reader import read_any
    from .thumb import render_object_png
    project = read_any(src)
    plate = project.plates[0] if project.plates else None
    obj = None
    if plate is not None:
        obj = next((o for o in plate.objects if o.name == name), None)
        if obj is None and len(plate.objects) == 1:
            obj = plate.objects[0]
    if obj is None:
        return None
    png = render_object_png(obj.mesh.vertices, obj.mesh.triangles, size=max(size, 128))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png)
    return out


@app.get("/api/library")
def library_list(x_app_token: str | None = Header(default=None),
                 t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    return {"items": libmod.list_all()}


@app.get("/api/library/{fid}/thumb")
def library_thumb(fid: str, name: str = Query(...), size: int = Query(default=112, ge=48, le=512),
                  x_app_token: str | None = Header(default=None),
                  t: str | None = Query(default=None)):
    _auth(x_app_token, t)
    out = _lib_thumb(fid, name, size)
    if out is None:
        raise HTTPException(status_code=404, detail="找不到这个模型或缩略图")
    from fastapi.responses import Response
    return Response(content=out.read_bytes(), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/library/{fid}/support")
def library_support(fid: str, recheck: bool = Query(default=False),
                    x_app_token: str | None = Header(default=None),
                    t: str | None = Query(default=None)) -> dict:
    """这个模型要不要开支撑：第一次算一遍，结果缓存在 meta.json。"""
    _auth(x_app_token, t)
    res = libmod.refresh_support(fid) if recheck else libmod.support_of(fid)
    if res is None:
        raise HTTPException(status_code=404, detail="模型不存在或文件已删除")
    from .support_eval import label
    objs = res.get("objects") or []
    lvl = res.get("level", "ok")
    tip = objs[0].get("tip") if len(objs) == 1 else ("support" if lvl == "need" else None)
    return {"ok": True, "id": fid, "level": lvl,
            "label": label(lvl, tip),
            "objects": objs}


@app.delete("/api/library/{fid}")
def library_delete(fid: str, x_app_token: str | None = Header(default=None),
                   t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    ok = libmod.delete(fid)
    if not ok:
        raise HTTPException(status_code=404, detail="模型不存在")
    return {"ok": True, "id": fid}


@app.post("/api/jobs/from-library")
def from_library(payload: dict = Body(...),
                 x_app_token: str | None = Header(default=None),
                 t: str | None = Query(default=None)) -> dict:
    """模型库里选中的文件直接建成任务，跟上传后一样进选件页。"""
    _auth(x_app_token, t)
    ids = [str(x) for x in (payload.get("ids") or []) if x]
    if not ids:
        raise HTTPException(status_code=400, detail="先选中模型")
    if len(ids) > 8:
        raise HTTPException(status_code=400, detail="一次最多选 8 个模型文件")
    preset = str(payload.get("preset") or "pla_basic_020")
    printer_id = str(payload.get("printer_id") or "") or None
    try:
        job = jobmod.create_from_library(ids, preset, printer_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "job": job}


@app.get("/api/history")
def history_list(limit: int = Query(default=40, ge=1, le=200),
                 x_app_token: str | None = Header(default=None),
                 t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    return {"items": jobmod.list_history(limit)}


@app.post("/api/jobs/{job_id}/reuse")
def reuse_history(job_id: str, printer_id: str | None = Query(default=None),
                  x_app_token: str | None = Header(default=None),
                  t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    try:
        job = jobmod.reuse_job(job_id, printer_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="历史任务不存在")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "job": job}


@app.post("/api/jobs/{job_id}/confirm")
def confirm(job_id: str, x_app_token: str | None = Header(default=None),
            t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["state"] not in ("arranged",):
        raise HTTPException(status_code=400, detail=f"当前状态 {job['state']} 不能发送")
    jobmod.submit(job_id, "slice")
    return {"ok": True, "state": "slicing"}


@app.get("/api/jobs/{job_id}/result")
def result(job_id: str, x_app_token: str | None = Header(default=None),
            t: str | None = Query(default=None)) -> JSONResponse:
    _auth(x_app_token, t)
    job = jobmod.load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return JSONResponse({
        "state": job["state"],
        "error_code": job.get("error_code"),
        "message": job.get("message"),
        "slice": job.get("slice", {}),
        "upload": job.get("upload", {}),
        "hint": "去 Handy → SD 卡 → 找到上面的文件名 → 开始打印",
    })


@app.post("/api/config/makerworld-cookie")
def set_makerworld_cookie(payload: dict = Body(...),
                          x_app_token: str | None = Header(default=None),
                          t: str | None = Query(default=None)) -> dict:
    """浏览器登录 makerworld 后，把 Cookie 请求头整串粘过来，写入 .env 并热生效。"""
    _auth(x_app_token, t)
    cookie = str((payload or {}).get("cookie") or "").strip()
    if not cookie:
        raise HTTPException(status_code=400, detail="cookie 为空")
    if len(cookie) > 8192:
        raise HTTPException(status_code=400, detail="cookie 过长")
    env_path = settings.root / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    key = "MAKERWORLD_COOKIE"
    out, found = [], False
    for line in lines:
        if line.strip().startswith(key + "="):
            out.append(f"{key}={cookie}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{key}={cookie}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    settings.makerworld_cookie = cookie
    return {"ok": True, "length": len(cookie), "pairs": cookie.count(";") + 1}


@app.post("/api/makerworld/links")
def makerworld_put_links(payload: dict = Body(...),
                         x_app_token: str | None = Header(default=None),
                         t: str | None = Query(default=None)) -> dict:
    """把你自己浏览器里换到的签名直链交给后端，后端只负责下载文件。"""
    _auth(x_app_token, t)
    from . import links as link_pool
    items = payload.get("links") or []
    return {"ok": True, "count": link_pool.put(items)}


@app.get("/api/makerworld/links")
def makerworld_get_links(x_app_token: str | None = Header(default=None),
                         t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    from . import links as link_pool
    return {"links": link_pool.load_all()}


@app.get("/api/makerworld/pending")
def makerworld_pending(x_app_token: str | None = Header(default=None),
                       t: str | None = Query(default=None)) -> dict:
    """有没有任务在等浏览器换直链。"""
    _auth(x_app_token, t)
    ids: list[int] = []
    for f in (settings.jobs_dir).glob("*/job.json"):
        try:
            import json as _json
            job = _json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if job.get("state") == "downloading":
            for iid in job.get("need_links") or []:
                if iid not in ids:
                    ids.append(iid)
    return {"count": len(ids), "instances": ids}


@app.get("/api/makerworld/status")
def makerworld_status(x_app_token: str | None = Header(default=None),
                      t: str | None = Query(default=None)) -> dict:
    _auth(x_app_token, t)
    try:
        from . import mw_browser
        st = mw_browser.login_state()
        return {
            "logged_in": mw_browser.is_logged_in(),
            "running": st.get("running", False),
            "message": st.get("message", ""),
            "cookie_configured": bool(settings.makerworld_cookie),
        }
    except Exception as e:  # noqa: BLE001
        return {"logged_in": False, "running": False,
                "message": f"模块不可用：{type(e).__name__}", "cookie_configured": False}


@app.post("/api/makerworld/login")
def makerworld_login(x_app_token: str | None = Header(default=None),
                     t: str | None = Query(default=None)) -> dict:
    """在服务端拉起一个可见的 Edge 窗口做登录，登录态存进 data\\mw_browser。"""
    _auth(x_app_token, t)
    from . import mw_browser
    return mw_browser.start_login()


# ---------------------------------------------------------------- 静态页面

WEB_DIR = settings.root / "web"
if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")


def run() -> None:  # pragma: no cover
    import uvicorn
    uvicorn.run("app.main:app", host=settings.bind_host, port=settings.bind_port, reload=False)
