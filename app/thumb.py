"""每个 3MF 对象的等轴视图缩略图（PNG）。

逐像素 z-buffer 光栅化（numpy），加背面剔除与三角形微外扩，避免缝隙和排序错乱。
"""
from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image


def _iso(v: np.ndarray) -> np.ndarray:
    """3D -> 2D 等轴投影（水平转 45 度，俯视 30 度）。"""
    x, y, z = v[:, 0], v[:, 1], v[:, 2]
    ang = math.radians(30.0)
    px = (x - y) * math.cos(ang)
    py = (x + y) * math.sin(ang) - z
    return np.stack([px, py], axis=1)


def _to_png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render_object_png(vertices: np.ndarray, triangles: np.ndarray,
                      size: int = 176, max_tris: int = 20000,
                      pad: float = 9.0,
                      bg=(22, 27, 34),
                      tint=(150, 208, 236)) -> bytes:
    v = np.asarray(vertices, dtype=np.float64)
    t = np.asarray(triangles, dtype=np.int64)
    if len(v) == 0 or len(t) == 0:
        return _to_png(Image.new("RGB", (size, size), bg))

    if len(t) > max_tris:
        try:
            from .scene import _simplify
            v2, t2 = _simplify(v, t, max_tris)
            v, t = np.asarray(v2, dtype=np.float64), np.asarray(t2, dtype=np.int64)
        except Exception:
            pass

    tri = v[t]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    fnlen = np.linalg.norm(fn, axis=1)
    if not np.any(fnlen > 0):
        return _to_png(Image.new("RGB", (size, size), bg))
    fn = fn / np.maximum(fnlen[:, None], 1e-12)

    view = np.array([1.0, 1.0, -1.0])
    view /= np.linalg.norm(view)
    keep = np.where(fn @ view < -0.02)[0]      # 只画朝向相机的面
    if len(keep) > 0:
        t, fn, tri = t[keep], fn[keep], tri[keep]

    d2 = _iso(v)[t]
    x0, y0 = d2[..., 0].min(), d2[..., 1].min()
    x1, y1 = d2[..., 0].max(), d2[..., 1].max()
    w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    scale = (size - 2 * pad) / max(w, h)
    ox = pad + (size - 2 * pad - w * scale) / 2.0
    oy = pad + (size - 2 * pad - h * scale) / 2.0

    P = np.empty_like(d2)
    P[..., 0] = ox + (d2[..., 0] - x0) * scale
    P[..., 1] = oy + (d2[..., 1] - y0) * scale

    # 面片常不共享顶点，投影后相邻三角形间有亚像素缝，按重心外扩一点填平
    cen = P.mean(axis=1, keepdims=True)
    vec = P - cen
    nv = np.maximum(np.linalg.norm(vec, axis=2, keepdims=True), 1e-6)
    P = P + vec / nv * 0.7

    depth = tri[:, :, 2] - 0.30 * tri[:, :, 0] - 0.30 * tri[:, :, 1]

    try:
        from .scene import _normals
        vn = np.asarray(_normals(v, t), dtype=np.float64)
        smooth = vn[t].mean(axis=1)
        sl = np.linalg.norm(smooth, axis=1)
        smooth = smooth / np.maximum(sl[:, None], 1e-12)
    except Exception:
        smooth = fn

    light = np.array([-0.30, -0.42, 0.86])
    light /= np.linalg.norm(light)
    lam = 0.40 + 0.60 * np.clip(smooth @ light, 0, 1) ** 0.85
    base = np.array(tint, dtype=np.float64)
    cols = np.clip(base[None, :] * lam[:, None] + 22.0, 0, 255)

    img = np.zeros((size, size, 3), dtype=np.float64)
    img[:, :] = bg
    zbuf = np.full((size, size), -np.inf, dtype=np.float64)

    for k in range(len(t)):
        a, b, c = P[k]
        za, zb, zc = depth[k]
        xlo = max(0, int(math.floor(min(a[0], b[0], c[0]))))
        xhi = min(size - 1, int(math.ceil(max(a[0], b[0], c[0]))))
        ylo = max(0, int(math.floor(min(a[1], b[1], c[1]))))
        yhi = min(size - 1, int(math.ceil(max(a[1], b[1], c[1]))))
        if xhi < xlo or yhi < ylo:
            continue
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-12:
            continue
        ys, xs = np.mgrid[ylo:yhi + 1, xlo:xhi + 1]
        xs = xs.astype(np.float64) + 0.5
        ys = ys.astype(np.float64) + 0.5
        w0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / den
        w1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / den
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -0.05) & (w1 >= -0.05) & (w2 >= -0.05)
        if not inside.any():
            continue
        zval = w0 * za + w1 * zb + w2 * zc
        sub = zbuf[ylo:yhi + 1, xlo:xhi + 1]
        win = inside & (zval > sub)
        if not win.any():
            continue
        sub[win] = zval[win]
        block = img[ylo:yhi + 1, xlo:xhi + 1]
        block[win] = cols[k]

    return _to_png(Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)))