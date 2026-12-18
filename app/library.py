"""模型库：所有上传过的原始文件单独归档。

为什么单独存一份：任务目录会随任务清理/重建，而用户希望"上传过的模型都能回看、
能再拿来摆盘"，所以把原文件落到 data/library/<id>/，任务只引用这个路径。
删除模型 = 删掉库里的文件；历史任务仍保留当时的成品预览，但无法再拿来二次摆盘。
"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path

from .config import settings
from .threemf_reader import read_any

LIB_ROOT = settings.root / "data" / "library"
SUFFIXES = (".3mf", ".stl", ".obj", ".ply")


def lib_root() -> Path:
    return LIB_ROOT


def _dir(fid: str) -> Path:
    return LIB_ROOT / fid


def _meta_path(fid: str) -> Path:
    return _dir(fid) / "meta.json"


def _write(meta: dict) -> None:
    d = _dir(meta["id"])
    d.mkdir(parents=True, exist_ok=True)
    target = _meta_path(meta["id"])
    tmp = target.with_name("meta.json." + uuid.uuid4().hex[:6] + ".tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def _objects_of(path: Path) -> list[dict]:
    try:
        project = read_any(path)
    except Exception:  # noqa: BLE001
        return []
    out: list[dict] = []
    for p in project.plates:
        for o in p.objects:
            w, d = o.footprint_box
            out.append({"name": o.name, "w": round(w, 1), "d": round(d, 1),
                        "h": round(o.height, 1)})
    return out


def add(src: Path, display: str, job_id: str = "") -> dict:
    """把一个上传文件收进模型库，返回 meta（其中 path 指向库内副本）。"""
    src = Path(src)
    suffix = src.suffix.lower()
    if suffix not in SUFFIXES:
        raise ValueError(f"不支持的格式 {suffix}")
    fid = uuid.uuid4().hex[:10]
    d = _dir(fid)
    d.mkdir(parents=True, exist_ok=True)
    target = d / f"model{suffix}"
    shutil.copyfile(src, target)
    meta = {
        "id": fid,
        "name": display or src.stem,
        "file": str(target),
        "ext": suffix,
        "size": target.stat().st_size,
        "created_at": time.time(),
        "deleted": False,
        "deleted_at": None,
        "jobs": [job_id] if job_id else [],
        "objects": _objects_of(target),
    }
    _write(meta)
    return meta


def get(fid: str) -> dict | None:
    f = _meta_path(fid)
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def list_all(include_deleted: bool = False, limit: int = 100) -> list[dict]:
    items: list[dict] = []
    if not LIB_ROOT.exists():
        return items
    for d in LIB_ROOT.iterdir():
        if not d.is_dir():
            continue
        meta = get(d.name)
        if meta is None:
            continue
        if meta.get("deleted") and not include_deleted:
            continue
        items.append(meta)
    items.sort(key=lambda m: m.get("created_at", 0), reverse=True)
    return items[:limit]


def file_of(fid: str) -> Path | None:
    meta = get(fid)
    if not meta or meta.get("deleted"):
        return None
    p = Path(meta.get("file") or "")
    return p if p.exists() else None


SUPPORT_VER = 4   # 评级算法/输出字段变了就 +1，旧缓存自动失效


def support_of(fid: str) -> dict | None:
    """按需算一次"这件要不要支撑"，结果缓存在 meta.json 里。"""
    meta = get(fid)
    if meta is None:
        return None
    cached = meta.get("support")
    if isinstance(cached, dict) and cached.get("objects") and cached.get("ver") == SUPPORT_VER:
        return cached
    p = file_of(fid)
    if p is None:
        return cached if isinstance(cached, dict) else None
    from .support_eval import evaluate
    try:
        res = evaluate(p)
    except Exception as e:  # noqa: BLE001
        res = {"level": "ok", "objects": [], "error": str(e)}
    res["ver"] = SUPPORT_VER
    meta["support"] = res
    _write(meta)
    return res


def refresh_support(fid: str) -> dict | None:
    meta = get(fid)
    if meta is None:
        return None
    meta.pop("support", None)
    _write(meta)
    return support_of(fid)



def delete(fid: str) -> bool:
    meta = get(fid)
    if meta is None:
        return False
    if meta.get("deleted"):
        return True
    p = Path(meta.get("file") or "")
    try:
        if p.exists():
            p.unlink()
    except OSError:
        pass
    meta["deleted"] = True
    meta["deleted_at"] = time.time()
    _write(meta)
    return True
