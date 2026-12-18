"""按几何估算每个对象要不要开支撑。

判据（不用面积拍脑袋，用"这块悬空能不能搭到东西"）：
1. 只挑朝下且接近水平的面：法线 z 分量 < -0.62（约与水平夹角 < 38°）。
   45° 左右的倒斜面通常能打出来（V 齿长条实测打成了），不算危险面。
2. 从面上往下看 2mm 内有没有材料：有 → 只是凹槽，不算悬空；
   没有 → 真悬空，落差一路算到床面。
3. 真悬空投影的最大连通块跨度：>25mm 必须支撑，14~25mm 临界。
4. 单层（3mm 一层）悬空面积兜底：>1200mm² 也判必须，抓"密集网孔"。

阈值用真实崩盘校准：网孔筒（跨距 48/63mm、45mm 高度处）崩了；V 齿长条（3mm）没崩。
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from .threemf_reader import read_any

DROP_MIN = 2.0        # 落差小于这个的算凹槽，不当作悬空
NZ_STEEP = -0.62      # 法线 z 分量小于它才算"接近水平朝下"
SPAN_NEED = 25.0
SPAN_WARN = 14.0
SPAN_SOFT = 10.0      # 跨度到这儿 + 悬在半空 = 薄拱桥，至少判临界
Z_SOFT = 8.0        # 悬空高度到这儿才值得警惕（贴床的孔自己能跨）
AREA_NEED = 1200.0
AREA_WARN = 600.0
# 小脚大悬挑：底部贴床面积占 xy 包围的比例低于这个，且件本身不小、又有真悬空，
# 就必须开支撑（否则首层压不住，喷嘴一拉就翘）。铲刀把手实测 193mm2 / 4275mm2 = 4.5%。
FOOT_RATIO = 0.15
FOOT_AREA_MAX = 500.0
FOOT_MIN_HANG = 60.0
LAYER_BIN = 3.0

LEVELS = {"ok": 0, "warn": 1, "need": 2}


def _analyze(mesh) -> dict:
    V = np.asarray(mesh.vertices, dtype=np.float64)
    T = np.asarray(mesh.triangles, dtype=np.int64)
    if V.size == 0 or T.size == 0:
        return {"level": "ok", "span": 0.0, "overhang_mm2": 0.0, "at_z": 0.0,
                "note": "空网格"}

    tri = V[T]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1)
    area = ln / 2.0
    nz = np.where(ln > 1e-9, n[:, 2] / np.maximum(ln, 1e-9), 1.0)
    zmin = float(V[:, 2].min())
    zc = tri[:, :, 2].mean(axis=1) - zmin
    bb = V.max(axis=0) - V.min(axis=0)
    # 贴床面积：法线朝下且几乎贴着床底那一层
    bed = (nz < -0.85) & (zc < 0.35)
    bed_mm2 = float(area[bed].sum())
    foot_ratio = bed_mm2 / max(1.0, float(bb[0] * bb[1]))

    # 贴床 5mm 内的孔/槽不算：桥接是从床面起跨的，Orca 能铺 brim 也能接住
    over = (nz < NZ_STEEP) & (zc > 5.0)
    if int(over.sum()) == 0:
        return {"level": "ok", "span": 0.0, "overhang_mm2": 0.0, "at_z": 0.0,
                "bed_mm2": round(bed_mm2, 0), "foot_ratio": round(foot_ratio, 3),
                "wh": "%.0fx%.0fx%.0f" % tuple(bb),
                "note": "没有接近水平的朝下面"}

    P = tri[over][:, :, :2].mean(axis=1)
    A = area[over]
    H = zc[over]

    # ---- 1mm 格子记录"每格最高点"，用来向下探
    origin = V[:, :2].min(axis=0)
    size = V[:, :2].max(axis=0) - origin
    shape = (int(size[0]) + 4, int(size[1]) + 4)
    g = 1.0
    ix = np.clip(np.floor((V[:, 0] - origin[0]) / g).astype(int) + 1, 0, shape[0] - 1)
    iy = np.clip(np.floor((V[:, 1] - origin[1]) / g).astype(int) + 1, 0, shape[1] - 1)
    zmax = np.full(shape, -np.inf)
    np.maximum.at(zmax, (ix, iy), V[:, 2])

    pix = np.clip(np.floor((P[:, 0] - origin[0]) / g).astype(int) + 1, 1, shape[0] - 2)
    piy = np.clip(np.floor((P[:, 1] - origin[1]) / g).astype(int) + 1, 1, shape[1] - 2)

    drop = np.zeros(len(P))
    for i in range(len(P)):
        z_self = H[i] + zmin
        best = -np.inf
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                v = zmax[pix[i] + dx, piy[i] + dy]
                if v < z_self - 0.3 and v > best:
                    best = v
        drop[i] = (z_self - best) if best > -np.inf else (H[i] + 0.0)
        # best 找不到 → 下方直到床面都是空的

    real = drop > DROP_MIN
    if int(real.sum()) == 0:
        return {"level": "ok", "span": 0.0, "overhang_mm2": 0.0, "at_z": 0.0,
                "bed_mm2": round(bed_mm2, 0), "foot_ratio": round(foot_ratio, 3),
                "wh": "%.0fx%.0fx%.0f" % tuple(bb),
                "note": "朝下面底下都有材料（凹槽/斜坡）"}

    Pr, Ar, Hr = P[real], A[real], H[real]

    # ---- 按 3mm 高度分层的悬空面积
    top = float(Hr.max())
    nbins = int(top // LAYER_BIN) + 1
    bins = np.clip((Hr // LAYER_BIN).astype(int), 0, nbins - 1)
    hist = np.zeros(nbins)
    np.add.at(hist, bins, Ar)
    max_layer = float(hist.max())
    max_layer_z = float(int(np.argmax(hist)) * LAYER_BIN)

    # ---- 投影最大连通块：同时累计块内真实悬空面积，避免"细边跨很远"被误判
    g2 = 3.0
    ij = np.floor(Pr / g2).astype(int)
    cell_area: dict[tuple[int, int], float] = {}
    for i in range(len(Pr)):
        k = (int(ij[i, 0]), int(ij[i, 1]))
        cell_area[k] = cell_area.get(k, 0.0) + float(Ar[i])

    seen = set()
    span = (0.0, 0.0)
    block_area = 0.0
    for c in cell_area:
        if c in seen:
            continue
        stack = [c]
        comp = []
        seen.add(c)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (cur[0] + dx, cur[1] + dy)
                    if nb in cell_area and nb not in seen:
                        seen.add(nb)
                        stack.append(nb)
        xs = [p[0] for p in comp]
        ys = [p[1] for p in comp]
        cand = ((max(xs) - min(xs) + 1) * g2, (max(ys) - min(ys) + 1) * g2)
        a_blk = sum(cell_area[p] for p in comp)
        # 取"面积最大"的那块作为代表块
        if a_blk > block_area:
            block_area = a_blk
            span = cand

    longest = max(span)
    density = block_area / max(1.0, span[0] * span[1])
    small_foot = (foot_ratio < FOOT_RATIO and bed_mm2 < FOOT_AREA_MAX
                  and bb[0] * bb[1] >= 1500
                  and longest >= 8 and float(Ar.sum()) >= FOOT_MIN_HANG)
    if small_foot:
        # 脚太小压不住整件：支撑是必须的，首层还得加 raft/brim
        level, tip = "need", "bed"
    elif (block_area >= AREA_NEED and longest >= 20) or block_area >= 2 * AREA_NEED:
        level, tip = "need", "support"
    elif block_area >= AREA_WARN or (block_area >= AREA_WARN / 2 and longest >= SPAN_WARN):
        level, tip = "warn", "support"
    elif longest >= SPAN_SOFT and max_layer_z >= Z_SOFT:
        # 面积不大、跨度够、又悬在半空：典型"薄壁拱桥"（铲刀把手那种）。
        # 这种件支撑没处落脚，正解是关侧吹 + 桥接降速。
        level, tip = "warn", "bridge"
    else:
        level, tip = "ok", None

    # 悬空面质心抽样，给 3D 预览画红点用，最多 320 个
    step = max(1, int(np.ceil(len(Pr) / 320.0)))
    pts = np.column_stack([Pr[::step], (Hr[::step] + zmin)])
    points = [[round(float(x), 2), round(float(y), 2), round(float(z), 2)]
              for x, y, z in pts]

    return {
        "level": level,
        "tip": tip,
        "points": points,
        "span": round(longest, 1),
        "block_mm2": round(block_area, 0),
        "density": round(density, 2),
        "overhang_mm2": round(float(Ar.sum()), 0),
        "bed_mm2": round(bed_mm2, 0),
        "foot_ratio": round(foot_ratio, 3),
        "max_layer_mm2": round(max_layer, 0),
        "at_z": round(max_layer_z, 1),
        "wh": "%.0fx%.0fx%.0f" % tuple(bb),
        "note": "",
    }


def evaluate(path: str | Path) -> dict:
    """对一个 3mf/stl/obj 给出整体等级 + 逐对象等级。"""
    project = read_any(Path(path))
    objs = []
    worst = "ok"
    for o in project.all_objects():
        try:
            r = _analyze(o.mesh)
        except Exception as e:  # noqa: BLE001
            r = {"level": "ok", "span": 0.0, "overhang_mm2": 0.0, "at_z": 0.0,
                 "note": f"分析失败 {e}"}
        r["name"] = o.name
        objs.append(r)
        if LEVELS.get(r["level"], 0) > LEVELS.get(worst, 0):
            worst = r["level"]
    return {"level": worst, "objects": objs, "checked_at": time.time()}


def label(level: str, tip: str | None = None) -> str:
    if level == "warn" and tip == "bridge":
        return "临界：薄拱桥，建议关侧吹+桥接降速"
    if level == "need" and tip == "bed":
        return "必须开支撑：底面太小"
    return {"need": "必须开支撑", "warn": "临界，建议开", "ok": "免支撑"}.get(level, "未分析")
