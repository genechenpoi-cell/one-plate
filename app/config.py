"""配置加载：config.yaml + .env，带默认值。"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


@dataclass
class Settings:
    root: Path = ROOT
    base_url: str = "https://makerworld.com.cn"
    printer_host: str = "192.168.1.100"  # 示例值，实际请用 config.yaml / .env 覆盖
    printer_ftps_port: int = 990
    bed: tuple[float, float, float] = (256.0, 256.0, 256.0)
    exclude_zones: list[tuple[float, float, float, float]] = field(
        default_factory=lambda: [(0.0, 0.0, 18.0, 28.0)]  # P1S 左前缘禁放区
    )
    spacing_mm: float = 6.0
    allow_rotate: bool = True
    margin_mm: float = 8.0
    center: bool = True
    slicer_exe: Path = Path(r"C:\Program Files\OrcaSlicer\orca-slicer.exe")  # 示例值，实际请用 config.yaml / .env 覆盖
    slicer_timeout_s: int = 600
    bind_host: str = "0.0.0.0"
    bind_port: int = 8848
    jobs_dir: Path = ROOT / "data" / "jobs"
    cache_dir: Path = ROOT / "data" / "cache"
    profiles_dir: Path = ROOT / "profiles"
    keep_days: int = 7
    access_code: str = ""
    makerworld_token: str = ""
    makerworld_cookie: str = ""
    ha_webhook: str = ""
    app_token: str = ""
    printers: list[dict] = field(default_factory=list)
    default_printer_id: str = "default"

    def bed_tuple(self) -> tuple[float, float, float]:
        return self.bed


def load_settings(config_path: Path | None = None) -> Settings:
    config_path = config_path or (ROOT / "config.yaml")
    raw: dict = {}
    if config_path.exists():
        with config_path.open(encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    env = _env(ROOT / ".env")
    s = Settings(root=ROOT)

    mw = raw.get("makerworld") or {}
    s.base_url = mw.get("base_url", s.base_url)
    s.cache_dir = ROOT / mw.get("cache_dir", "data/cache")

    pr = raw.get("printer") or {}
    s.printer_host = str(pr.get("host", s.printer_host))
    s.printer_ftps_port = int(pr.get("ftps_port", s.printer_ftps_port))

    bed = raw.get("bed") or {}
    if bed.get("size"):
        s.bed = tuple(float(v) for v in bed["size"])  # type: ignore[assignment]
    excl = bed.get("exclude_zones")
    if excl:
        s.exclude_zones = [tuple(float(v) for v in e) for e in excl]  # type: ignore[misc]

    ar = raw.get("arrange") or {}
    s.spacing_mm = float(ar.get("spacing_mm", s.spacing_mm))
    s.allow_rotate = bool(ar.get("allow_rotate", s.allow_rotate))
    s.margin_mm = float(ar.get("margin_mm", s.margin_mm))
    s.center = bool(ar.get("center", s.center))

    sl = raw.get("slicer") or {}
    if sl.get("exe"):
        s.slicer_exe = Path(sl["exe"])
    s.slicer_timeout_s = int(sl.get("timeout_s", s.slicer_timeout_s))
    s.profiles_dir = ROOT / sl.get("profiles_dir", "profiles")

    sv = raw.get("server") or {}
    s.bind_host = sv.get("bind_host", s.bind_host)
    s.bind_port = int(sv.get("bind_port", s.bind_port))

    jb = raw.get("jobs") or {}
    s.jobs_dir = ROOT / jb.get("work_dir", "data/jobs")
    s.keep_days = int(jb.get("keep_days", s.keep_days))

    # --- 环境变量覆盖（开源部署时不必改 config.yaml）---
    s.printer_host = env.get("PRINTER_HOST", s.printer_host)
    if env.get("SLICER_EXE"):
        s.slicer_exe = Path(env["SLICER_EXE"])

    s.access_code = env.get("PRINTER_ACCESS_CODE", "")

    # --- 多设备 ---
    # 优先级：data/printers.json（页面上加的设备）> config.yaml 的 printers 段 > printer 单设备段。
    # 访问码永远只在 .env 里：第 1 台用 PRINTER_ACCESS_CODE，
    # 其余用 PRINTER_ACCESS_CODE_<ID 大写，非字母数字换成下划线>。
    devices: list[dict] = []
    store = ROOT / "data" / "printers.json"
    if store.exists():
        try:
            devices = json.loads(store.read_text(encoding="utf-8")).get("printers") or []
        except Exception:  # noqa: BLE001
            devices = []
    if not devices:
        devices = list(raw.get("printers") or [])
    if not devices:
        devices = [{
            "id": "default",
            "name": str(pr.get("name") or "P1S"),
            "model": str(pr.get("series") or "P1S"),
            "host": s.printer_host,
        }]

    out_devices: list[dict] = []
    for i, d in enumerate(devices):
        pid = str(d.get("id") or f"printer{i + 1}")
        env_key = "PRINTER_ACCESS_CODE_" + re.sub(r"[^A-Za-z0-9]", "_", pid).upper()
        code = env.get(env_key, "")
        if not code and i == 0:
            code = env.get("PRINTER_ACCESS_CODE", "")
        out_devices.append({
            "id": pid,
            "name": str(d.get("name") or d.get("model") or pid),
            "model": str(d.get("model") or "P1S"),
            "host": str(d.get("host") or s.printer_host),
            "access_code": code,
        })
    s.printers = out_devices
    s.default_printer_id = str(raw.get("default_printer") or out_devices[0]["id"])

    s.makerworld_token = env.get("MAKERWORLD_TOKEN", "")
    s.makerworld_cookie = env.get("MAKERWORLD_COOKIE", "") or s.makerworld_token
    s.ha_webhook = env.get("HA_WEBHOOK_URL", "")
    s.app_token = env.get("APP_TOKEN", "")
    return s


settings = load_settings()
