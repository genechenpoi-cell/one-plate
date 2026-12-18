"""HA Webhook 通知。失败只记录，不影响主流程。"""
from __future__ import annotations

import json
import logging

import requests

log = logging.getLogger("notifier")


def notify(webhook_url: str, payload: dict, timeout: int = 8) -> bool:
    if not webhook_url:
        log.info("未配置 HA_WEBHOOK_URL，跳过通知：%s", payload.get("event"))
        return False
    try:
        r = requests.post(webhook_url, json=payload, timeout=timeout)
        ok = 200 <= r.status_code < 300
        if not ok:
            log.warning("通知返回 %s：%s", r.status_code, r.text[:200])
        return ok
    except requests.RequestException as e:
        log.warning("通知失败：%s", e)
        return False


def build_message(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)
