"""自动摆盘：把多个对象的底面投影装进盘面，生成俯视预览。

第一期用轴对齐包围盒 + 矩形装箱（rectpack），按真实轮廓紧密排布放到后续。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import rectpack
from rectpack import newPacker, SORT_AREA

from .threemf_reader import Object3MF

# 错误码（与方案 9 节对齐）
E_MODEL_TOO_LARGE = "MODEL_TOO_LARGE"
E_PLATE_FULL = "PLATE_FULL"


@dataclass
class Placement:
    index: int           # 对应传入列表的下标
    name: str
    x: float             # 包围盒左下角（盘坐标，mm）
    y: float
    w: float             # 旋转后的宽
    d: float             # 旋转后的深
    height: float
    rotated: bool


@dataclass
class ArrangeResult:
    ok: bool
    placements: list[Placement] = field(default_factory=list)
    unplaced: list[str] = field(default_factory=list)
    usage: float = 0.0
    zone_area: float = 0.0
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "error_code": self.error_code,
            "message": self.message,
            "usage": round(self.usage, 3),
            "placements": [
                {
                    "index": p.index, "name": p.name,
                    "x": round(p.x, 2), "y": round(p.y, 2),
                    "w": round(p.w, 2), "d": round(p.d, 2),
                    "height": round(p.height, 2), "rotated": p.rotated,
                }
                for p in self.placements
            ],
            "unplaced": self.unplaced,
        }


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a, b
    return not (ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0)


def center_offset(placements: list[Placement], bed: tuple[float, float, float],
                  margin: float,
                  excludes: list[tuple[float, float, float, float]] | None) -> tuple[float, float]:
    """算一个整体平移量，让所有件的包围盒尽量落在盘中心。

    约束：平移后不出留白边界、不压禁放区。件多到占满盘时自然退化为贴边。
    """
    if not placements:
        return 0.0, 0.0
    w, d = bed[0], bed[1]
    x0 = min(p.x for p in placements)
    x1 = max(p.x + p.w for p in placements)
    y0 = min(p.y for p in placements)
    y1 = max(p.y + p.d for p in placements)

    tx = w / 2 - (x0 + x1) / 2
    ty = d / 2 - (y0 + y1) / 2

    lo_x, hi_x = margin - x0, w - margin - x1
    tx = lo_x if hi_x < lo_x else max(lo_x, min(tx, hi_x))
    lo_y, hi_y = margin - y0, d - margin - y1
    ty = lo_y if hi_y < lo_y else max(lo_y, min(ty, hi_y))

    def _hits(ax: float, ay: float) -> bool:
        for p in placements:
            r = (p.x + ax, p.y + ay, p.x + ax + p.w, p.y + ay + p.d)
            for ex in excludes or []:
                if _rects_overlap(r, ex):
                    return True
        return False

    if _hits(tx, ty):
        for _ in range(60):          # 逐步向原位收缩，直到避开禁放区
            tx *= 0.85
            ty *= 0.85
            if not _hits(tx, ty):
                break
        else:
            tx = ty = 0.0
    return tx, ty


def split_bed(bed: tuple[float, float, float],
              excludes: list[tuple[float, float, float, float]] | None,
              margin: float) -> list[tuple[float, float, float, float]]:
    """把盘面减去禁放区，切成若干可用矩形 (x0,y0,x1,y1)。

    做法：从整盘开始，依次用每个禁放区做四向切分（guillotine），
    复用了最简单的策略，禁放区一般只有 1–2 个。
    """
    w, d = bed[0], bed[1]
    rects = [(margin, margin, w - margin, d - margin)]
    for ex in excludes or []:
        out: list[tuple[float, float, float, float]] = []
        for r in rects:
            if not _rects_overlap(r, ex):
                out.append(r)
                continue
            x0, y0, x1, y1 = r
            ex0, ey0, ex1, ey1 = ex
            if ey0 > y0:                       # 下方
                out.append((x0, y0, x1, min(ey0, y1)))
            if ey1 < y1:                       # 上方
                out.append((x0, max(ey1, y0), x1, y1))
            band_y0, band_y1 = max(y0, ey0), min(y1, ey1)
            if ex0 > x0:                       # 左条
                out.append((x0, band_y0, min(ex0, x1), band_y1))
            if ex1 < x1:                       # 右条
                out.append((max(ex1, x0), band_y0, x1, band_y1))
        rects = [r for r in out if (r[2] - r[0]) > 1 and (r[3] - r[1]) > 1]
    return rects


def arrange(objects: list[Object3MF], bed: tuple[float, float, float],
            spacing: float = 6.0, allow_rotate: bool = True,
            excludes: list[tuple[float, float, float, float]] | None = None,
            margin: float = 8.0,
            copies: dict[int, int] | None = None,
            center: bool = True) -> ArrangeResult:
    copies = copies or {}
    bed_w, bed_d, bed_h = bed
    zones = split_bed(bed, excludes, margin)
    zone_area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in zones)
    if not zones:
        return ArrangeResult(ok=False, error_code=E_PLATE_FULL,
                             message="盘面没有可用区域（禁放区覆盖了整盘）")

    # 展开数量 + 单件尺寸校验
    items: list[tuple[int, Object3MF, float, float]] = []   # (原下标, 对象, w, d)
    for i, obj in enumerate(objects):
        w, d = obj.footprint_box
        n = max(1, copies.get(i, 1))
        for _ in range(n):
            items.append((i, obj, w, d))

    need_rot = []
    for i, obj, w, d in items:
        if obj.height > bed_h + 1e-6:
            return ArrangeResult(
                ok=False, error_code=E_MODEL_TOO_LARGE,
                message=f"「{obj.name}」高度 {obj.height:.1f}mm 超过 {bed_h:.0f}mm")
        fits_plain = w <= bed_w - 2 * margin and d <= bed_d - 2 * margin
        fits_rot = allow_rotate and d <= bed_w - 2 * margin and w <= bed_d - 2 * margin
        if not fits_plain and not fits_rot:
            over_w = max(0.0, min(w, d) - (bed_w - 2 * margin))
            over_d = max(0.0, min(w, d) - (bed_d - 2 * margin))
            need_rot.append(
                f"「{obj.name}」{w:.1f}×{d:.1f}mm 放不下：横向超 {over_w:.1f}mm、纵向超 {over_d:.1f}mm")
    if need_rot:
        return ArrangeResult(ok=False, error_code=E_MODEL_TOO_LARGE, message="；".join(need_rot))

    def _pack_once(sort_algo, bin_algo, rotation):
        """跑一次装箱，返回 {rid: (bid,x,y,w,h)}。"""
        packer = newPacker(rotation=rotation, sort_algo=sort_algo, bin_algo=bin_algo)
        for bi, r in enumerate(zones):
            packer.add_bin(r[2] - r[0], r[3] - r[1], bid=bi)
        for ri, (_i, _obj, w, d) in enumerate(items):
            packer.add_rect(w + spacing, d + spacing, rid=ri)
        packer.pack()
        out = {}
        for bid, x, y, w, h, rid in packer.rect_list():
            out[rid] = (bid, x, y, w, h)
        return out

    # 多策略择优：排序 × 装箱策略 × 是否旋转，取“放得下最多 + 占用率最高”
    sorts = [(n, getattr(rectpack, n)) for n in
             ("SORT_AREA", "SORT_PERI", "SORT_DIFF", "SORT_LSIDE", "SORT_SSIDE", "SORT_NONE")
             if hasattr(rectpack, n)]
    bins = []
    for _n in ("Global", "BBF", "BFF", "BNF"):
        try:
            bins.append((_n, getattr(rectpack.PackingBin, _n)))
        except Exception:  # noqa: BLE001
            continue
    rotations = [True, False] if allow_rotate else [False]

    placed = None
    best_key = None
    best_label = ""
    for sname, salgo in sorts:
        for bname, balgo in bins:
            for rot in rotations:
                try:
                    cand = _pack_once(salgo, balgo, rot)
                except Exception:  # noqa: BLE001
                    continue
                if not cand:
                    continue
                miss = len(items) - len(cand)
                used = sum(v[3] * v[4] for v in cand.values())
                key = (miss, -used)
                if best_key is None or key < best_key:
                    best_key, placed = key, cand
                    best_label = f"{sname}/{bname}/rot={int(rot)}"
    if placed is None:
        placed = {}

    unplaced = [f"{items[ri][1].name}" for ri in range(len(items)) if ri not in placed]
    if unplaced:
        used_area = sum(p[3] * p[4] for p in placed.values())
        return ArrangeResult(
            ok=False, error_code=E_PLATE_FULL, unplaced=unplaced,
            usage=used_area / zone_area if zone_area else 0.0, zone_area=zone_area,
            message=f"{len(unplaced)} 件放不下，盘面占用率 {used_area / zone_area:.0%}。"
                    f"建议减少数量或删掉最大的模型")

    placements: list[Placement] = []
    used_area = 0.0
    for ri, (i, obj, orig_w, orig_d) in enumerate(items):
        bid, x, y, w, h = placed[ri]
        zone = zones[bid]
        px = zone[0] + x + spacing / 2
        py = zone[1] + y + spacing / 2
        rotated = (w > h) != (orig_w > orig_d)
        placements.append(Placement(
            index=i, name=obj.name, x=px, y=py,
            w=(orig_d if rotated else orig_w), d=(orig_w if rotated else orig_d),
            height=obj.height, rotated=rotated,
        ))
        used_area += orig_w * orig_d

    if center:
        dx, dy = center_offset(placements, bed, margin, excludes)
        for p in placements:
            p.x += dx
            p.y += dy

    return ArrangeResult(
        ok=True, placements=placements, usage=used_area / zone_area if zone_area else 0.0,
        zone_area=zone_area,
        message=f"{len(placements)} 件已摆好，占用率 {used_area / zone_area:.0%}"
                f"（{best_label}{'·居中' if center else ''}）",
    )


# ---------------------------------------------------------------- SVG 预览

def render_svg(result: ArrangeResult, bed: tuple[float, float, float],
               out_path: Path | str,
               excludes: list[tuple[float, float, float, float]] | None = None,
               objects: list[Object3MF] | None = None) -> Path:
    """生成俯视 SVG。盘坐标 y 向下，SVG 直接用同一方向。"""
    bed_w, bed_d = bed[0], bed[1]
    pad = 16
    scale = 1.0
    svg_w, svg_h = bed_w * scale + pad * 2, bed_d * scale + pad * 2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w:.0f}" height="{svg_h:.0f}" '
        f'viewBox="0 0 {svg_w:.0f} {svg_h:.0f}">',
        '<rect width="100%" height="100%" fill="#11161d"/>',
        f'<rect x="{pad}" y="{pad}" width="{bed_w * scale}" height="{bed_d * scale}" '
        f'fill="#1b2530" stroke="#3a4a5c" stroke-width="1"/>',
    ]
    for ex in excludes or []:
        parts.append(
            f'<rect x="{pad + ex[0] * scale}" y="{pad + ex[1] * scale}" '
            f'width="{(ex[2] - ex[0]) * scale}" height="{(ex[3] - ex[1]) * scale}" '
            f'fill="#3a1f1f" stroke="#7a3b3b" stroke-dasharray="4 3"/>'
        )

    palette = ["#4a9eff", "#59d98b", "#ffb84a", "#ff7a7a", "#b98cff", "#48d6d6", "#f07ab8"]

    for n, p in enumerate(result.placements, 1):
        color = palette[p.index % len(palette)]
        parts.append(
            f'<g><rect x="{pad + p.x * scale}" y="{pad + p.y * scale}" '
            f'width="{p.w * scale}" height="{p.d * scale}" '
            f'fill="{color}33" stroke="{color}" stroke-width="1.5" rx="2"/>'
            f'<text x="{pad + (p.x + p.w / 2) * scale}" y="{pad + (p.y + p.d / 2) * scale}" '
            f'fill="{color}" font-size="11" font-family="system-ui" text-anchor="middle" '
            f'dominant-baseline="middle">{n}</text></g>'
        )

    info = result.message.replace("&", "&amp;").replace("<", "&lt;")
    parts.append(
        f'<text x="{pad}" y="{pad - 4}" fill="#8fa3b8" font-size="11" '
        f'font-family="system-ui">{info}</text>'
    )
    parts.append("</svg>")

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return path
