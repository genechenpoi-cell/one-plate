"""多设备清单持久化：data/printers.json + .env 里的访问码。

- 清单只存 id / name / model / host，访问码永远不进清单；
- 第 1 台沿用 PRINTER_ACCESS_CODE，其余用 PRINTER_ACCESS_CODE_<ID>；
- 写完立刻同步内存里的 settings.printers，不用重启服务。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import ROOT, settings

STORE = ROOT / "data" / "printers.json"
ENV_FILE = ROOT / ".env"


def env_key(pid: str) -> str:
    return "PRINTER_ACCESS_CODE_" + re.sub(r"[^A-Za-z0-9]", "_", pid).upper()


def devices() -> list[dict]:
    return settings.printers or []


def resolve(pid: str | None) -> dict:
    for d in devices():
        if d.get("id") == pid:
            return d
    if devices():
        return devices()[0]
    return {"id": "default", "name": "P1S", "model": "P1S",
            "host": settings.printer_host, "access_code": settings.access_code}


def save(items: list[dict]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    data = {"printers": [
        {"id": d.get("id"), "name": d.get("name"), "model": d.get("model"),
         "host": d.get("host")}
        for d in items
    ]}
    STORE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    settings.printers = [dict(d) for d in items]


def set_access_code(pid: str, code: str) -> bool:
    """把访问码写进 .env（同 key 覆盖，没有就追加）。返回是否写入。"""
    code = (code or "").strip()
    if not code:
        return False
    key = env_key(pid)
    lines: list[str] = []
    replaced = False
    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith(key + "="):
            lines[i] = f"{key}={code}"
            replaced = True
            break
    if not replaced:
        lines.append(f"{key}={code}")
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    for d in settings.printers:
        if d.get("id") == pid:
            d["access_code"] = code
    return True


def upsert(name: str, model: str, host: str, pid: str | None = None,
           access_code: str = "") -> dict:
    items = [dict(d) for d in devices()]
    host = host.strip()
    if not host:
        raise ValueError("host 不能为空")
    slug = re.sub(r"[^a-z0-9]+", "-", (pid or name or host).lower()).strip("-") or host.replace(".", "-")
    target = None
    for d in items:
        if pid and d.get("id") == pid:
            target = d
            break
        if d.get("host") == host:
            target = d
            break
    if target is None:
        target = {"id": slug, "name": name or host, "model": model or "P1S",
                  "host": host, "access_code": ""}
        items.append(target)
    else:
        target["name"] = name or target.get("name") or host
        target["model"] = model or target.get("model") or "P1S"
        target["host"] = host
    if access_code:
        target["access_code"] = access_code.strip()
        set_access_code(target["id"], access_code)
    else:
        target.setdefault("access_code", "")
    save(items)
    return resolve(target["id"])
