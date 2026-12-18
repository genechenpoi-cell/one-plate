#!/usr/bin/env python3
"""验证脚本共用的小工具：读 .env、找 OrcaSlicer、打印结果。只用标准库。"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_env(path: Path | None = None) -> dict[str, str]:
    path = path or (ROOT / ".env")
    data: dict[str, str] = {}
    if not path.exists():
        return data
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    return data


def find_slicer(explicit: str | None = None) -> Path | None:
    candidates = [
        explicit,
        r"E:\software\OrcaSlicer\orca-slicer.exe",
        r"C:\Program Files\OrcaSlicer\orca-slicer.exe",
        r"C:\Program Files\OrcaSlicer\OrcaSlicer.exe",
        shutil.which("orca-slicer"),
        shutil.which("orca-slicer-console"),
    ]
    for c in candidates:
        if c and Path(c).exists():
            return Path(c)
    return None


def find_bbl_profiles(exe: Path | None) -> Path | None:
    """OrcaSlicer 自带的 BBL 配置目录（--load-settings 只认这个 bundle 内的路径）。"""
    if not exe:
        return None
    for cand in (
        exe.parent / "resources" / "profiles" / "BBL",
        exe.parent.parent / "resources" / "profiles" / "BBL",
    ):
        if cand.exists():
            return cand
    return None


def hr(title: str) -> None:
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def ok(msg: str) -> None:
    print(f"[PASS] {msg}")


def fail(msg: str) -> None:
    print(f"[FAIL] {msg}")


def info(msg: str) -> None:
    print(f"[INFO] {msg}")


def ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p
