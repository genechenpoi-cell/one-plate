"""把摆好盘的 3MF 转成前端 3D 预览用的网格包。

输出约定（前端 WebGL 直接吃）：
- 每个对象一套 positions / normals / indices，base64 打包
- 顶点用「底面中心为原点、z=0 在底」的局部坐标，前端加 pos 平移到盘内位置
- 法线在顶点上平均，前端做朗伯明暗
"""
from __future__ import annotations

import base64
from pathlib import Path

import numpy as np

from .threemf_reader import read_3mf

PALETTE = ["#4a9eff", "#59d98b", "#ffb84a", "#ff7a7a", "#b98cff", "#48d6d6", "#f07ab8"]


def _b64f(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype=np.float32).tobytes()).decode()


def _b64u(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype=np.uint32).tobytes()).decode()


def _b64u16(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype=np.uint16).tobytes()).decode()


def _normals(v: np.ndarray, t: np.ndarray) -> np.ndarray:
    tri = v[t]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.maximum(ln, 1e-12)
    vn = np.zeros((len(v), 3), dtype=np.float64)
    for k in range(3):
        for c in range(3):
            vn[:, c] += np.bincount(t[:, k], weights=n[:, c], minlength=len(v))
    ln2 = np.linalg.norm(vn, axis=1, keepdims=True)
    return vn / np.maximum(ln2, 1e-12)


def _simplify(v: np.ndarray, t: np.ndarray, target_tris: int) -> tuple[np.ndarray, np.ndarray]:
    """二次误差简化；库不可用时原样返回（前端仍能渲染，只是数据大）。"""
    if len(t) <= target_tris:
        return v, t
    try:
        from fast_simplification import simplify

        red = max(0.01, 1.0 - float(target_tris) / float(len(t)))
        v2, t2 = simplify(v.astype(np.float32), t.astype(np.int32),
                          target_reduction=red, agg=7.0)
        if len(v2) > 0 and len(t2) > 0:
            return np.asarray(v2, dtype=np.float64), np.asarray(t2, dtype=np.int64)
    except Exception:  # noqa: BLE001
        pass
    return v, t


def solid_volume(v: np.ndarray, t: np.ndarray) -> float:
    """有符号四面体体积求和，单位 mm³（闭合网格才准）。"""
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    return float(abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0)


def build_scene(merged_3mf: Path, bed, exclude=None, target_tris: int = 18000,
                palette: dict | None = None) -> dict:
    project = read_3mf(Path(merged_3mf))
    objects = project.all_objects()  # build 顺序与摆盘顺序一致

    out = []
    total = 0
    for i, obj in enumerate(objects):
        v = np.asarray(obj.mesh.vertices, dtype=np.float64)
        t = np.asarray(obj.mesh.triangles, dtype=np.int64)
        if len(v) == 0 or len(t) == 0:
            continue
        lo, hi = v.min(axis=0), v.max(axis=0)
        dims = hi - lo
        center = np.array([(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2]])
        vol = solid_volume(v, t)
        v_local = v - center

        v2, t2 = _simplify(v_local, t, target_tris)
        n2 = _normals(np.asarray(v2, dtype=np.float64), np.asarray(t2, dtype=np.int64))

        slot = 1
        try:
            slot = int(obj.settings.get("extruder") or 1)
        except (TypeError, ValueError):
            slot = 1
        color = (palette or {}).get(slot) or PALETTE[i % len(PALETTE)]

        u16 = len(v2) <= 65535
        out.append({
            "i": i + 1,
            "name": obj.name,
            "color": color,
            "slot": slot,
            "dims": [round(float(x), 2) for x in dims],
            "pos": [round(float(x), 2) for x in center],
            "volume_cm3": round(vol / 1000.0, 2),
            "verts": int(len(v2)),
            "tris": int(len(t2)),
            "tv": _b64f(v2),
            "tn": _b64f(n2),
            "ti": (_b64u16(t2) if u16 else _b64u(t2)),
            "idx_bytes": 2 if u16 else 4,
        })
        total += len(t2)

    return {
        "bed": [float(x) for x in bed],
        "exclude": [[float(y) for y in e] for e in (exclude or [])],
        "objects": out,
        "total_tris": total,
    }


def overhang_of(merged_3mf: Path) -> list[dict]:
    """逐对象算悬空点（世界坐标，和 3D 预览里的坐标一致）。"""
    from .support_eval import _analyze

    project = read_3mf(Path(merged_3mf))
    out: list[dict] = []
    for i, obj in enumerate(project.all_objects()):
        try:
            r = _analyze(obj.mesh)
        except Exception as e:  # noqa: BLE001
            out.append({"i": i + 1, "name": obj.name, "level": "ok", "tip": None,
                        "span": 0.0, "at_z": 0.0, "points": [], "note": str(e)})
            continue
        out.append({
            "i": i + 1,
            "name": obj.name,
            "level": r.get("level", "ok"),
            "tip": r.get("tip"),
            "span": r.get("span", 0.0),
            "at_z": r.get("at_z", 0.0),
            "block_mm2": r.get("block_mm2", 0.0),
            "points": r.get("points") or [],
        })
    return out
