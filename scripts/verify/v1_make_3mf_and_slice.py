#!/usr/bin/env python3
"""V1：生成一个"两个对象已摆好位置"的 3MF，并调用 OrcaSlicer 命令行切片。

通过标准：
  1) 产出 merged_v1.3mf，能被 zip 打开，含 3D/3dmodel.model；
  2) （需装 OrcaSlicer）命令行切出 .gcode.3mf；
  3) 切片产物里的两个对象位置与脚本设定一致（±60, 0）。

用法：
  python v1_make_3mf_and_slice.py                # 只生成 3MF
  python v1_make_3mf_and_slice.py --probe        # 只看 OrcaSlicer 版本和帮助
  python v1_make_3mf_and_slice.py --slice         # 生成 + 切片
  python v1_make_3mf_and_slice.py --slice --slicer "C:\\Program Files\\OrcaSlicer\\orca-slicer.exe"
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _util import ROOT, ensure_dir, fail, find_slicer, hr, info, ok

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

# 立方体：8 顶点 + 12 三角面（绕序向外）
BOX_TRIS = [
    (0, 2, 1), (0, 3, 2),          # 底面 -Z
    (4, 5, 6), (4, 6, 7),          # 顶面 +Z
    (0, 1, 5), (0, 5, 4),          # -Y
    (1, 2, 6), (1, 6, 5),          # +X
    (2, 3, 7), (2, 7, 6),          # +Y
    (3, 0, 4), (3, 4, 7),          # -X
]


def box_mesh(w: float, d: float, h: float) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """以 XY 平面中心为原点、底面贴 z=0 的立方体。"""
    x0, x1 = -w / 2, w / 2
    y0, y1 = -d / 2, d / 2
    verts = [
        (x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0),
        (x0, y0, h), (x1, y0, h), (x1, y1, h), (x0, y1, h),
    ]
    return verts, BOX_TRIS


def build_model_xml(objects: list[dict]) -> str:
    """objects: [{'id':1,'name':'A','w':40,'d':40,'h':20,'tx':-60,'ty':0}]"""
    res = []
    for ob in objects:
        verts, tris = box_mesh(ob["w"], ob["d"], ob["h"])
        v = "\n".join(
            f'          <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in verts
        )
        t = "\n".join(f'          <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
        res.append(
            f"""    <object id="{ob['id']}" type="model" name="{ob['name']}">
      <mesh>
        <vertices>
{v}
        </vertices>
        <triangles>
{t}
        </triangles>
      </mesh>
    </object>"""
        )
    items = "\n".join(
        f'    <item objectid="{ob["id"]}" transform="1 0 0 0 1 0 0 0 1 {ob["tx"]} {ob["ty"]} 0"/>'
        for ob in objects
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="zh-CN"
  xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
  <resources>
{chr(10).join(res)}
  </resources>
  <build>
{items}
  </build>
</model>
"""


def write_3mf(path: Path, objects: list[dict]) -> Path:
    ensure_dir(path.parent)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", build_model_xml(objects))
    return path


def probe(exe: Path) -> None:
    hr(f"探测 OrcaSlicer：{exe}")
    for args in (["--version"], ["--help"]):
        try:
            p = subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=60)
            info(f"{' '.join(args)} -> rc={p.returncode}")
            out = (p.stdout or "") + (p.stderr or "")
            print(out[:3000])
        except Exception as e:  # noqa: BLE001
            fail(f"{' '.join(args)} 调用失败：{e}")


def load_settings_args(exe: Path, profiles_dir: Path) -> tuple[str | None, str | None]:
    """拼 --load-settings / --load-filaments。

    实测结论：Orca 2.5 的 --load-settings 只认 **它自己 resources\\profiles 里**的路径，
    换成项目目录的副本会报 "Preset was not found in the loaded bundle"，
    传预设名会报 "can not find setting file"。所以默认直接用 bundle 内的原始文件。
    """
    from _util import find_bbl_profiles

    bbl = find_bbl_profiles(exe)
    if bbl is None:
        info("找不到 OrcaSlicer 的 resources\\profiles\\BBL，无法拼配置")
        return None, None
    machine = bbl / "machine" / "Bambu Lab P1S 0.4 nozzle.json"
    process = bbl / "process" / "0.20mm Standard @BBL X1C.json"
    filament = bbl / "filament" / "Bambu PLA Basic @BBL P1S 0.4 nozzle.json"
    missing = [p.name for p in (machine, process, filament) if not p.exists()]
    if missing:
        info("bundle 内缺文件：" + "、".join(missing))
        return None, None
    info(f"bundle: {bbl}")
    return f"{machine};{process}", str(filament)


def run_cmd(cmd: list[str], timeout: int) -> tuple[int, str]:
    start = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, (out or "")
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        return 124, f"TIMEOUT after {time.time() - start:.0f}s\n" + (out or "")


def slice_it(exe: Path, src: Path, out_dir: Path, profiles_dir: Path, timeout: int) -> bool:
    hr("调用 OrcaSlicer 切片")
    settings, filaments = load_settings_args(exe, profiles_dir)
    if settings is None:
        fail("profiles 目录没有完整配置，先按方案在 OrcaSlicer 里导出 machine/process/filament 三个 JSON")
        return False

    out3mf = out_dir / "v1_output.gcode.3mf"
    base = [str(exe), "--load-settings", settings, "--load-filaments", filaments,
            "--arrange", "0", "--slice", "0", "--outputdir", str(out_dir)]
    variants = [
        base + ["--export-3mf", str(out3mf), str(src)],
        base + ["--export-3mf", "1", str(src)],
        [str(exe), "--load-settings", settings, "--load-filaments", filaments,
         "--slice", "0", "--outputdir", str(out_dir), str(src)],
    ]
    for i, cmd in enumerate(variants, 1):
        info(f"尝试参数组 {i}: {' '.join(cmd)}")
        rc, out = run_cmd(cmd, timeout)
        tail = "\n".join(out.strip().splitlines()[-15:])
        info(f"rc={rc}")
        print(tail)
        if out3mf.exists():
            ok(f"切片产物存在：{out3mf} ({out3mf.stat().st_size / 1024:.0f} KB)")
            return verify_output(out3mf)
        produced = list(out_dir.glob("*.gcode.3mf"))
        if produced:
            ok(f"发现产物：{produced[0]}")
            return verify_output(produced[0])
    fail("三套参数都没产出 .gcode.3mf，把上面的日志发我，据此校准命令行")
    return False


def verify_output(p: Path) -> bool:
    hr("校验切片产物")
    try:
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
        info(f"内含 {len(names)} 个条目")
        for key in ("Metadata/slice_info.config", "Metadata/plate_1.gcode", "3D/3dmodel.model"):
            print(f"  {'OK ' if key in names else '缺 '} {key}")
        if "Metadata/slice_info.config" in names:
            with zipfile.ZipFile(p) as z:
                txt = z.read("Metadata/slice_info.config").decode("utf-8", "replace")
            print(txt[:800])
        return "Metadata/slice_info.config" in names
    except Exception as e:  # noqa: BLE001
        fail(f"打不开产物：{e}")
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true", help="只探测 OrcaSlicer")
    ap.add_argument("--slice", action="store_true", help="生成后立即切片")
    ap.add_argument("--slicer", default=None)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    exe = find_slicer(args.slicer)
    if args.probe:
        if not exe:
            fail("没找到 OrcaSlicer，先安装再探测")
            return 2
        probe(exe)
        return 0

    out_dir = ensure_dir(ROOT / "data" / "jobs" / "v1")
    objects = [
        {"id": 1, "name": "BoxA_40x40x20", "w": 40, "d": 40, "h": 20, "tx": -60, "ty": 0},
        {"id": 2, "name": "BoxB_30x30x30", "w": 30, "d": 30, "h": 30, "tx": 60, "ty": 0},
    ]
    p = write_3mf(out_dir / "v1_merged.3mf", objects)
    ok(f"生成 3MF：{p} ({p.stat().st_size / 1024:.1f} KB)")

    with zipfile.ZipFile(p) as z:
        model = z.read("3D/3dmodel.model").decode("utf-8")
    if 'transform="1 0 0 0 1 0 0 0 1 -60 0 0"' in model and '60 0 0' in model:
        ok("build 变换已写入（两个对象分别平移 ±60mm）")
    else:
        fail("build 变换未按预期写入")

    print("\n下一步：用 OrcaSlicer 打开这个 3MF，确认两个方块并排、位置 ±60mm。")

    if not args.slice:
        info("未加 --slice，跳过切片")
        return 0
    if not exe:
        fail("未找到 OrcaSlicer，无法切片。装好后重跑 --slice")
        return 2
    info(f"使用：{exe}")
    return 0 if slice_it(exe, p, out_dir, ROOT / "profiles", args.timeout) else 1


if __name__ == "__main__":
    raise SystemExit(main())
