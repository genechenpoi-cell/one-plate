"""3MF 读取：从 3MF 里抽出盘、对象、网格、变换、耗材槽位。

只用标准库 + numpy，不依赖 trimesh，避免 3MF 里的非标准条目干扰解析。

3MF 结构（Bambu/Orca 导出）：
  [Content_Types].xml
  _rels/.rels
  3D/3dmodel.model                 主模型（build 里列 item，resources 里列 object）
  3D/Objects/*.model               子模型（被主模型 component 引用）
  Metadata/model_settings.config   盘与对象的对应、对象级设置
  Metadata/project_settings.config 耗材、层高、喷嘴
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from lxml import etree

NS = {
    "core": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
    "p": "http://schemas.microsoft.com/3dmanufacturing/production/2015/06",
}


@dataclass
class Mesh:
    vertices: np.ndarray          # (N,3) float64，已应用变换
    triangles: np.ndarray         # (M,3) int32

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    @property
    def size(self) -> np.ndarray:
        lo, hi = self.bounds
        return hi - lo


@dataclass
class Object3MF:
    object_id: str
    name: str
    mesh: Mesh
    plate: int | None = None
    settings: dict = field(default_factory=dict)

    @property
    def footprint_box(self) -> tuple[float, float]:
        """底面投影的轴对齐包围盒宽深（mm）。"""
        lo, hi = self.mesh.bounds
        return float(hi[0] - lo[0]), float(hi[1] - lo[1])

    @property
    def height(self) -> float:
        lo, hi = self.mesh.bounds
        return float(hi[2] - lo[2])


@dataclass
class Plate3MF:
    index: int
    objects: list[Object3MF] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"盘 {self.index}"


@dataclass
class Project3MF:
    path: Path
    plates: list[Plate3MF] = field(default_factory=list)
    filaments: list[dict] = field(default_factory=list)
    layer_height: float | None = None
    nozzle_diameter: float | None = None

    def all_objects(self) -> list[Object3MF]:
        return [o for p in self.plates for o in p.objects]


# ---------------------------------------------------------------- 变换矩阵

def _matrix_from_3mf(t: str | None) -> np.ndarray:
    """3MF 的 transform 是 4x3 行主序：p' = p * M（行向量约定）。返回 4x4。"""
    m = np.eye(4)
    if not t:
        return m
    vals = [float(x) for x in t.split()]
    if len(vals) != 12:
        return m
    m[0, 0], m[0, 1], m[0, 2] = vals[0], vals[1], vals[2]
    m[1, 0], m[1, 1], m[1, 2] = vals[3], vals[4], vals[5]
    m[2, 0], m[2, 1], m[2, 2] = vals[6], vals[7], vals[8]
    m[3, 0], m[3, 1], m[3, 2] = vals[9], vals[10], vals[11]
    return m


def _apply(vertices: np.ndarray, m: np.ndarray) -> np.ndarray:
    homogeneous = np.hstack([vertices, np.ones((vertices.shape[0], 1))])
    return (homogeneous @ m)[:, :3]


# ---------------------------------------------------------------- 解析单文件

def _parse_mesh_element(obj_el) -> Mesh | None:
    mesh_el = obj_el.find("core:mesh", NS)
    if mesh_el is None:
        return None
    verts_el = mesh_el.find("core:vertices", NS)
    tris_el = mesh_el.find("core:triangles", NS)
    if verts_el is None or tris_el is None:
        return None
    verts = np.array(
        [[float(v.get("x")), float(v.get("y")), float(v.get("z"))] for v in verts_el],
        dtype=np.float64,
    )
    tris = np.array(
        [[int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))] for t in tris_el],
        dtype=np.int32,
    )
    if verts.size == 0 or tris.size == 0:
        return None
    return Mesh(vertices=verts, triangles=tris)


def _load_model_index(z: zipfile.ZipFile) -> dict[str, etree._Element]:
    """object_id -> object element，来自 3D/3dmodel.model 与 3D/Objects/*.model。"""
    index: dict[str, etree._Element] = {}
    for name in z.namelist():
        if not name.endswith(".model"):
            continue
        try:
            root = etree.fromstring(z.read(name))
        except etree.XMLSyntaxError:
            continue
        for obj in root.iterfind(".//core:resources/core:object", NS):
            oid = obj.get("id")
            if oid and oid not in index:
                index[oid] = obj
    return index


def _resolve_object(oid: str, index: dict, stack: tuple = ()) -> Mesh | None:
    """把 object 展开成世界网格：直接 mesh，或递归 component。"""
    if oid in stack or oid not in index:
        return None
    obj = index[oid]
    direct = _parse_mesh_element(obj)
    if direct is not None:
        return direct

    parts: list[tuple[Mesh, np.ndarray]] = []
    for comp in obj.iterfind(".//core:components/core:component", NS):
        cid = comp.get("objectid")
        m = _matrix_from_3mf(comp.get("transform"))
        sub = _resolve_object(cid, index, stack + (oid,))
        if sub is not None:
            parts.append((sub, m))
    if not parts:
        return None

    vertices, triangles = [], []
    offset = 0
    for sub, m in parts:
        vertices.append(_apply(sub.vertices, m))
        triangles.append(sub.triangles + offset)
        offset += sub.vertices.shape[0]
    return Mesh(vertices=np.vstack(vertices), triangles=np.vstack(triangles))


# ---------------------------------------------------------------- Bambu 元数据

def _parse_model_settings(z: zipfile.ZipFile) -> tuple[dict[str, dict], dict[int, list[str]]]:
    """返回 (object_id -> settings, plate_index -> [object_id])。"""
    if "Metadata/model_settings.config" not in z.namelist():
        return {}, {}
    root = etree.fromstring(z.read("Metadata/model_settings.config"))
    obj_settings: dict[str, dict] = {}
    plate_map: dict[int, list[str]] = {}

    for obj in root.iterfind("object"):
        oid = obj.get("id")
        if oid is None:
            continue
        settings: dict = {}
        for md in obj.iterfind("metadata"):
            settings[md.get("key")] = md.get("value")
        obj_settings[oid] = settings

    for plate in root.iterfind("plate"):
        idx = int(plate.get("plater_id") or plate.get("id") or 0)
        ids = []
        for inst in plate.iterfind("model_instance"):
            for md in inst.iterfind("metadata"):
                if md.get("key") == "object_id":
                    ids.append(md.get("value"))
        plate_map[idx] = ids
    return obj_settings, plate_map


def _parse_project_settings(z: zipfile.ZipFile) -> dict:
    if "Metadata/project_settings.config" not in z.namelist():
        return {}
    try:
        import json
        return json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _filaments_from_settings(cfg: dict) -> list[dict]:
    out = []
    types = cfg.get("filament_type") or []
    colors = cfg.get("filament_colour") or []
    for i, t in enumerate(types if isinstance(types, list) else [types]):
        out.append({
            "slot": i + 1,
            "type": str(t),
            "color": colors[i] if i < len(colors) else "#FFFFFF",
        })
    return out


# ---------------------------------------------------------------- 对外入口

def read_3mf(path: str | Path) -> Project3MF:
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        index = _load_model_index(z)
        obj_settings, plate_map = _parse_model_settings(z)
        cfg = _parse_project_settings(z)

        # build 里的 item 决定"出现在盘上"的对象及其世界变换
        main_model = None
        for name in ("3D/3dmodel.model",):
            if name in z.namelist():
                main_model = etree.fromstring(z.read(name))
        if main_model is None:
            raise ValueError(f"{path} 缺少 3D/3dmodel.model")

        instances: list[tuple[str, np.ndarray]] = []
        for item in main_model.iterfind(".//core:build/core:item", NS):
            oid = item.get("objectid")
            if oid:
                instances.append((oid, _matrix_from_3mf(item.get("transform"))))

        objects: list[Object3MF] = []
        for oid, build_m in instances:
            mesh = _resolve_object(oid, index)
            if mesh is None:
                continue
            mesh = Mesh(vertices=_apply(mesh.vertices, build_m), triangles=mesh.triangles)
            el = index.get(oid)
            name = el.get("name") if el is not None and el.get("name") else f"object_{oid}"
            objects.append(Object3MF(
                object_id=oid, name=name, mesh=mesh,
                settings=obj_settings.get(oid, {}),
            ))

    # 盘归属：model_settings 里有映射就用，否则全部归到盘 1
    if plate_map:
        plate_count = max(plate_map.keys()) if plate_map else 1
        plates = [Plate3MF(index=i) for i in range(1, plate_count + 1)]
        by_id = {}
        for i, p in enumerate(plates):
            by_id[i + 1] = p
        for pidx, ids in plate_map.items():
            plate = by_id.get(pidx) or Plate3MF(index=pidx)
            if pidx not in by_id:
                plates.append(plate)
                by_id[pidx] = plate
            for oid in ids:
                for obj in objects:
                    if obj.object_id == oid:
                        obj.plate = pidx
                        plate.objects.append(obj)
        # 没归盘的对象挂到盘 1
        unassigned = [o for o in objects if o.plate is None]
        if unassigned:
            plates[0].objects.extend(unassigned)
            for o in unassigned:
                o.plate = plates[0].index
    else:
        plates = [Plate3MF(index=1, objects=objects)]
        for o in objects:
            o.plate = 1

    layer_height = None
    raw_lh = cfg.get("layer_height")
    if raw_lh:
        try:
            layer_height = float(raw_lh)
        except (TypeError, ValueError):
            pass
    nozzle = cfg.get("nozzle_diameter")
    nozzle_diameter = None
    if isinstance(nozzle, list) and nozzle:
        try:
            nozzle_diameter = float(nozzle[0])
        except ValueError:
            pass
    elif nozzle:
        try:
            nozzle_diameter = float(nozzle)
        except ValueError:
            pass

    return Project3MF(
        path=path,
        plates=plates,
        filaments=_filaments_from_settings(cfg),
        layer_height=layer_height,
        nozzle_diameter=nozzle_diameter,
    )


# ---------------------------------------------------------------- 其它格式

MESH_SUFFIXES = (".stl", ".obj", ".ply", ".3mf")


def _read_mesh_project(path: Path) -> Project3MF:
    """把 STL/OBJ 等单网格文件合成一个"单盘单对象"的工程。

    trimesh 载入后统一成一份网格（OBJ 多部件用 force=mesh 合并），
    名字取文件名，尺寸按文件里自带的单位（STL 一般就是 mm）。
    """
    import trimesh

    loaded = trimesh.load(str(path), force="mesh")
    if isinstance(loaded, trimesh.Scene):
        loaded = loaded.dump(concatenate=True)
    if loaded is None or getattr(loaded, "vertices", None) is None or len(loaded.vertices) == 0:
        raise ValueError(f"{path.name} 里没有可用的网格")
    verts = np.asarray(loaded.vertices, dtype=np.float64).reshape(-1, 3)
    faces = np.asarray(loaded.faces, dtype=np.int32).reshape(-1, 3)
    mesh = Mesh(vertices=verts, triangles=faces)
    obj = Object3MF(object_id="1", name=path.stem, mesh=mesh, plate=1, settings={})
    plate = Plate3MF(index=1, objects=[obj])
    return Project3MF(path=path, plates=[plate], filaments=[],
                      layer_height=None, nozzle_diameter=None)


def read_any(path: str | Path) -> Project3MF:
    """按扩展名分派：.3mf 走 3MF 解析，STL/OBJ/PLY 走 trimesh。"""
    path = Path(path)
    if path.suffix.lower() == ".3mf":
        return read_3mf(path)
    return _read_mesh_project(path)


def summarize(project: Project3MF) -> str:
    lines = [f"{project.path.name}：{len(project.plates)} 个盘，{len(project.all_objects())} 个对象"]
    for plate in project.plates:
        lines.append(f"  {plate.name}：{len(plate.objects)} 个")
        for o in plate.objects:
            w, d = o.footprint_box
            lines.append(f"    - {o.name}  {w:.1f}×{d:.1f}×{o.height:.1f} mm")
    if project.filaments:
        lines.append("  耗材：" + "，".join(f"{f['slot']}={f['type']}" for f in project.filaments))
    if project.layer_height:
        lines.append(f"  层高 {project.layer_height} mm，喷嘴 {project.nozzle_diameter or '?'} mm")
    return "\n".join(lines)
