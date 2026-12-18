"""从 OrcaSlicer 自带的真模型里抽单件，导出成可直接上传的单对象 3MF。

素材：resources\\handy_models\\OrcaSliced.3mf（三只猫，75×75 底面）
目的：给摆盘做真实模型的 demo 与 3D 预览素材
"""
import sys, zipfile
sys.path.insert(0, r"E:\one-plate")

from pathlib import Path
import numpy as np

from app.threemf_reader import read_3mf
from app.threemf_writer import CONTENT_TYPES, RELS, _object_xml

SRC = Path(r"E:\software\OrcaSlicer\resources\handy_models\OrcaSliced.3mf")
OUT = Path(r"E:\one-plate\models")
OUT.mkdir(parents=True, exist_ok=True)

project = read_3mf(SRC)
objs = project.all_objects()
print("源模型对象：", [(o.name, [round(float(x), 1) for x in o.mesh.size]) for o in objs])

labels = ["tall", "mid", "small"]
for i, label in enumerate(labels):
    if i >= len(objs):
        continue
    obj = objs[i]
    v = obj.mesh.vertices.copy()
    t = obj.mesh.triangles.copy()
    lo, hi = v.min(axis=0), v.max(axis=0)
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    v[:, 0] -= cx
    v[:, 1] -= cy
    v[:, 2] -= lo[2]

    w, d, h = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
    name = f"OrcaCat_{label}_{w:.0f}x{d:.0f}x{h:.0f}"
    path = OUT / f"orca_cat_{label}.3mf"

    model_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="zh-CN"
  xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
  <resources>
{_object_xml(1, name, v, t)}
  </resources>
  <build>
    <item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>
  </build>
</model>
"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", model_xml)
    print(f"已导出 {path.name}  {w:.1f} x {d:.1f} x {h:.1f} mm  顶点 {len(v)}  三角 {len(t)}")
