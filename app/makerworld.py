"""MakerWorld 链接解析与 3MF 下载。

链路（2026-12-17 实测确认）：
  1. 模型页 `https://makerworld.com.cn/zh/models/<id>`
     —— curl_cffi 模拟 Chrome 的 TLS/HTTP2 指纹即可直接 200，绕过 Cloudflare 的 JS 挑战。
  2. 页面内嵌 JSON 的 `instances[]` 列出该模型所有打印配置，
     每项带 id / title / weight（克）/ extention.modelInfo.f3mf.size。
  3. `GET /api/v1/design-service/instance/<instanceId>/f3mf?type=download`
     —— 必须带登录 Cookie，否则返回 {"code":1,"error":"请登录后下载模型。"}
     成功时返回 {"name": "<文件名>.3mf", "url": "<带签名的 CDN 直链>"}
  4. 签名直链有效期约 5 分钟，直接 GET 即可下载，不需要 Cookie；
     返回内容是合法 3MF（ZIP，PK\\x03\\x04 开头）。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from curl_cffi import requests as creq

IMPERSONATE = "chrome"

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")

MODEL_ID_PATTERNS = [
    r"/models/(\d+)",
    r"/zh/models/(\d+)",
    r"designId=(\d+)",
]

# 短链（Handy 分享）会跳转到标准链接
SHORT_LINK_HOSTS = ("bbl.mw.cn", "mw.cn", "makerworld.com.cn/s/")

CF_MARKS = ("请稍候", "Just a moment", "cf-browser-verification")


@dataclass
class LinkInfo:
    ok: bool
    model_id: str | None = None
    url: str | None = None
    error_code: str | None = None
    message: str = ""


def parse_model_id(url: str) -> str | None:
    for p in MODEL_ID_PATTERNS:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


def _session(cookie: str = "") -> creq.Session:
    s = creq.Session(impersonate=IMPERSONATE)
    s.headers.update({"Accept-Language": "zh-CN,zh;q=0.9", "User-Agent": UA})
    if cookie:
        s.headers["Cookie"] = cookie.strip()
    return s


def _is_cf_challenge(text: str) -> bool:
    if not text:
        return False
    head = text[:600]
    return any(m in head for m in CF_MARKS)


def resolve_link(url: str, cookie: str = "", timeout: int = 20) -> LinkInfo:
    url = url.strip()
    if not url:
        return LinkInfo(ok=False, error_code="LINK_INVALID", message="空链接")
    mid = parse_model_id(url)
    if mid:
        return LinkInfo(ok=True, model_id=mid, url=url)

    # 可能是短链，跟随跳转
    if any(h in url for h in SHORT_LINK_HOSTS) or "http" in url:
        try:
            s = _session(cookie)
            r = s.get(url, timeout=timeout, allow_redirects=True)
            if _is_cf_challenge(r.text):
                return LinkInfo(ok=False, error_code="DOWNLOAD_BLOCKED",
                                message="短链被平台风控拦截（Cloudflare 挑战）")
            final = str(r.url)
            mid = parse_model_id(final)
            if mid:
                return LinkInfo(ok=True, model_id=mid, url=final)
            m = re.search(r'"designId"\s*:\s*"?(\d+)', r.text)
            if m:
                return LinkInfo(ok=True, model_id=m.group(1), url=final or url)
        except Exception as e:  # noqa: BLE001
            return LinkInfo(ok=False, error_code="DOWNLOAD_BLOCKED",
                            message=f"短链解析失败：{type(e).__name__}")
    return LinkInfo(ok=False, error_code="LINK_INVALID",
                    message="解析不出模型 ID，请贴完整模型页链接")


def model_page_url(model_id: str, base_url: str) -> str:
    return f"{base_url.rstrip('/')}/zh/models/{model_id}"


def fetch_page(model_id: str, base_url: str, cookie: str = "",
               timeout: int = 30) -> tuple[str | None, str]:
    """抓模型页 HTML。返回 (html, 错误信息)。"""
    try:
        s = _session(cookie)
        r = s.get(model_page_url(model_id, base_url), timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return None, f"请求失败：{type(e).__name__}"
    if r.status_code == 404:
        return None, "模型不存在（404）"
    if _is_cf_challenge(r.text):
        return None, "被 Cloudflare 挑战拦截"
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    return r.text, ""


def extract_instances(html: str) -> list[dict]:
    """从页面内嵌 JSON 里取出所有打印配置。"""
    i = html.find('"instances":[')
    if i < 0:
        return []
    start = html.find("[", i)
    try:
        arr, _ = json.JSONDecoder().raw_decode(html[start:])
    except Exception:  # noqa: BLE001
        return []
    out: list[dict] = []
    for it in arr if isinstance(arr, list) else []:
        if not isinstance(it, dict):
            continue
        ext = it.get("extention") or {}
        mi = ext.get("modelInfo") or {}
        f3 = mi.get("f3mf") or {}
        out.append({
            "instance_id": it.get("id"),
            "profile_id": it.get("profileId"),
            "title": (it.get("title") or "").strip(),
            "weight_g": it.get("weight"),
            "size": f3.get("size"),
            "is_default": bool(it.get("isDefault")),
            "status": it.get("status"),
        })
    return out


def default_instance(html: str) -> int | None:
    m = re.search(r'"defaultInstanceId"\s*:\s*(\d+)', html)
    return int(m.group(1)) if m else None


def _page_title(html: str) -> str:
    m = re.search(r"<title>(.*?)</title>", html, re.S)
    return m.group(1).strip()[:80] if m else ""


def probe_model(model_id: str, base_url: str, cookie: str = "",
                timeout: int = 30) -> dict:
    """抓页面并返回元信息 + 可用打印配置。"""
    html, err = fetch_page(model_id, base_url, cookie, timeout)
    if html is None:
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED", "message": err}
    return {
        "ok": True,
        "model_id": model_id,
        "url": model_page_url(model_id, base_url),
        "title": _page_title(html),
        "instances": extract_instances(html),
        "default_instance_id": default_instance(html),
    }


def get_download_url(instance_id: int, base_url: str, cookie: str,
                     timeout: int = 30) -> dict:
    """调接口换签名直链。必须带登录 Cookie。"""
    api = f"{base_url.rstrip('/')}/api/v1/design-service/instance/{instance_id}/f3mf?type=download"
    try:
        s = _session(cookie)
        r = s.get(api, timeout=timeout, headers={"Referer": f"{base_url.rstrip('/')}/zh/"})
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": f"接口请求失败：{type(e).__name__}"}

    text = r.text
    if _is_cf_challenge(text):
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": "接口被 Cloudflare 挑战拦截（换 Cookie 或稍后重试）"}
    if r.status_code in (401, 403):
        try:
            j = json.loads(text)
            msg = j.get("error") or "登录态无效"
        except Exception:  # noqa: BLE001
            msg = "登录态无效或已过期"
        return {"ok": False, "error_code": "DOWNLOAD_AUTH", "message": msg}
    if r.status_code != 200:
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": f"HTTP {r.status_code}"}
    try:
        j = json.loads(text)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED", "message": "接口返回不是 JSON"}
    if not j.get("url"):
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": "接口没有返回下载地址"}
    return {"ok": True, "url": j["url"], "name": j.get("name") or ""}


def download_3mf(model_id: str, base_url: str, cookie: str, cache_dir: Path,
                 timeout: int = 90, instance_id: int | None = None) -> dict:
    """下载 3MF 到 cache。成功返回 {ok, path, ...}。"""
    cache_dir.mkdir(parents=True, exist_ok=True)

    probe = probe_model(model_id, base_url, cookie)
    if not probe.get("ok"):
        return {"ok": False, "error_code": probe.get("error_code", "DOWNLOAD_BLOCKED"),
                "message": probe.get("message", "抓不到模型页")}

    instances = probe.get("instances") or []
    if not instances:
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": "页面里没有找到打印配置"}

    chosen = None
    if instance_id:
        chosen = next((x for x in instances if x.get("instance_id") == instance_id), None)
    if chosen is None:
        chosen = next((x for x in instances if x.get("is_default")), None)
    if chosen is None:
        did = probe.get("default_instance_id")
        chosen = next((x for x in instances if x.get("instance_id") == did), None)
    if chosen is None:
        chosen = instances[0]

    iid = chosen.get("instance_id")
    cached = cache_dir / f"model_{model_id}_{iid}.3mf"
    if cached.exists() and cached.stat().st_size > 0:
        return {"ok": True, "path": str(cached), "cached": True, "instance": chosen,
                "title": probe.get("title")}

    if cookie:
        link = get_download_url(iid, base_url, cookie)
    else:
        from . import links as link_pool
        e = link_pool.get(iid)
        if e:
            link = {"ok": True, "url": e["url"], "name": e.get("name") or ""}
        else:
            return {"ok": False, "error_code": "NEED_LINK", "instance": dict(chosen),
                    "message": f"缺直链（配置 {iid}）：在你的浏览器里换一次"}
    if not link.get("ok"):
        link["instance"] = chosen
        return link

    try:
        r = _session().get(link["url"], timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": f"直链下载失败：{type(e).__name__}"}

    body = r.content
    if r.status_code != 200 or not body.startswith(b"PK"):
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": f"直链返回异常（HTTP {r.status_code}，{len(body)} 字节）"}

    expect = chosen.get("size")
    if expect and len(body) != int(expect):
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": f"大小不符：期望 {expect}，实得 {len(body)}"}

    cached.write_bytes(body)
    return {
        "ok": True,
        "path": str(cached),
        "cached": False,
        "instance": chosen,
        "title": probe.get("title"),
        "size": len(body),
        "remote_name": link.get("name"),
    }


def throttle(seconds: float, last_ts: list[float]) -> None:
    """控制请求频率，降低风控概率。"""
    import time as _time
    now = _time.time()
    if last_ts and now - last_ts[0] < seconds:
        _time.sleep(seconds - (now - last_ts[0]))
    last_ts[:] = [_time.time()]
