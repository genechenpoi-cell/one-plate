"""生成合并后的 3MF：所有对象按摆盘结果写进 build 变换，整盘用同一预设。

对象处理方式：
  1. 把每个对象的网格平移到「底面中心在原点、z 从 0 开始」；
  2. build item 上用 transform 做（可选 90° 旋转）+ 平移，落到摆盘位置。

3MF 的 transform 是 4x3、行向量约定：p' = p * M。
"""
from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np

from .arranger import ArrangeResult
from .threemf_reader import Object3MF

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
"""

RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel-1"
    Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


def _fmt_transform(rotated: bool, tx: float, ty: float) -> str:
    if rotated:
        # 绕 Z 轴转 90°（行向量约定）
        m = (0, 1, 0, -1, 0, 0, 0, 0, 1)
    else:
        m = (1, 0, 0, 0, 1, 0, 0, 0, 1)
    return " ".join(f"{v:g}" for v in (*m, round(tx, 4), round(ty, 4), 0))


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def _object_xml(object_id: int, name: str, vertices: np.ndarray, triangles: np.ndarray) -> str:
    v_lines = "\n".join(
        f'          <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in vertices
    )
    t_lines = "\n".join(
        f'          <triangle v1="{int(a)}" v2="{int(b)}" v3="{int(c)}"/>' for a, b, c in triangles
    )
    safe_name = (name or f"object_{object_id}").replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    return f"""    <object id="{object_id}" type="model" name="{safe_name}">
      <mesh>
        <vertices>
{v_lines}
        </vertices>
        <triangles>
{t_lines}
        </triangles>
      </mesh>
    </object>"""


def build_merged_3mf(objects: list[Object3MF], result: ArrangeResult, out_path: Path,
                     extruders: list[int] | None = None,
                     object_settings: list[dict] | None = None) -> Path:
    """objects 与 result.placements 的 index 对应（同一批对象）。

    extruders：每个对象（按 objects 下标）用的耗材槽位，1 起；None 或全 1 时按单色处理。
    槽位通过 Metadata/model_settings.config 的 object/extruder 交给切片器。

    object_settings：按对象的额外参数覆盖（同样写在 object 节点下），用于"单件开/关支撑"。
    实测 Orca 认 object 级 enable_support：全局 0 + 单件 1 只在该件上长支撑。
    """
    if not result.ok:
        raise ValueError(f"摆盘未通过，不能生成 3MF：{result.error_code} {result.message}")

    slots = list(extruders or [])
    resources: list[str] = []
    items: list[str] = []
    settings: list[str] = []
    for n, p in enumerate(result.placements, start=1):
        obj = objects[p.index]
        verts = obj.mesh.vertices.copy()
        lo = verts.min(axis=0)
        hi = verts.max(axis=0)
        center_x = (lo[0] + hi[0]) / 2
        center_y = (lo[1] + hi[1]) / 2
        verts[:, 0] -= center_x
        verts[:, 1] -= center_y
        verts[:, 2] -= lo[2]          # 底面落到 z=0

        resources.append(_object_xml(n, obj.name, verts, obj.mesh.triangles))
        tx = p.x + p.w / 2
        ty = p.y + p.d / 2
        items.append(
            f'    <item objectid="{n}" transform="{_fmt_transform(p.rotated, tx, ty)}"/>'
        )
        slot = 1
        if p.index < len(slots):
            try:
                slot = max(1, int(slots[p.index] or 1))
            except (TypeError, ValueError):
                slot = 1
        extra = ""
        if object_settings and p.index < len(object_settings) and object_settings[p.index]:
            for k, v in object_settings[p.index].items():
                extra += f'\n    <metadata key="{_esc(str(k))}" value="{_esc(str(v))}"/>'
        settings.append(
            f'  <object id="{n}">\n'
            f'    <metadata key="name" value="{_esc(obj.name)}"/>\n'
            f'    <metadata key="extruder" value="{slot}"/>{extra}\n'
            f'  </object>'
        )

    model_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="zh-CN"
  xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
  <resources>
{chr(10).join(resources)}
  </resources>
  <build>
{chr(10).join(items)}
  </build>
</model>
"""
    model_settings = None
    def _slot(i: int) -> int:
        if i >= len(slots):
            return 1
        try:
            return max(1, int(slots[i] or 1))
        except (TypeError, ValueError):
            return 1

    has_obj_setting = bool(object_settings) and any(bool(x) for x in object_settings)
    if has_obj_setting or any(_slot(p.index) > 1 for p in result.placements):
        model_settings = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n'
                          + "\n".join(settings) + "\n</config>\n")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", model_xml)
        if model_settings:
            z.writestr("Metadata/model_settings.config", model_settings)
    return out_path
