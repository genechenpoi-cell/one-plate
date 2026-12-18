"""直链池：浏览器那边换来的 MakerWorld 签名直链，短时有效。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .config import settings

MAX_AGE = 330
_LOCK = threading.Lock()


def _file() -> Path:
    return Path(settings.root) / "data" / "links.json"


def load_all() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def put(items: list[dict]) -> int:
    """items: [{"instance_id": 3145183, "url": "...", "name": "..."}]"""
    n = 0
    with _LOCK:
        d = load_all()
        for it in items:
            try:
                iid = str(int(it["instance_id"]))
            except Exception:  # noqa: BLE001
                continue
            url = (it.get("url") or "").strip()
            if not url:
                continue
            d[iid] = {"url": url, "name": it.get("name") or "", "at": time.time()}
            n += 1
        if n:
            _file().parent.mkdir(parents=True, exist_ok=True)
            _file().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return n


def get(instance_id: int, max_age: int = MAX_AGE) -> dict | None:
    with _LOCK:
        e = load_all().get(str(instance_id))
    if not e:
        return None
    if time.time() - float(e.get("at") or 0) > max_age:
        return None
    return e
