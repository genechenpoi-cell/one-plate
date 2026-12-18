"""MakerWorld 登录态：用服务端的持久化浏览器做登录与换签名直链。

为什么这样做：
  · 中国站下载 3MF 强制登录，接口要求登录 Cookie；
  · 在 H5 域名下读不到 makerworld.com.cn 的 Cookie（跨域 + HttpOnly），
    所以登录只能在服务端浏览器里做一次，登录态留在 profile 目录里复用；
  · 换直链时用浏览器导航访问接口（Cloudflare 挑战能自动过），
    不读取、不导出任何 Cookie 内容。

登录判定：不看界面文案（页面未渲染完会误判），直接用接口探针——
未登录时该接口返回 {"code":1,"error":"请登录后下载模型。"}，已登录返回带签名 url 的 JSON。

profile：data\\mw_browser    标记：data\\mw_browser\\logged_in.json
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .config import settings

_LOCK = threading.Lock()
_STATE = {"running": False, "message": "", "started": 0.0, "ok": False}

UA_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0")

LOGIN_TIMEOUT_S = 420
# 探针实例：实测存在的公开模型打印配置，用它区分「未登录 / 已登录」
PROBE_INSTANCE = 3145183


def profile_dir() -> Path:
    d = settings.root / "data" / "mw_browser"
    d.mkdir(parents=True, exist_ok=True)
    return d


def flag_path() -> Path:
    return profile_dir() / "logged_in.json"


def is_logged_in() -> bool:
    f = flag_path()
    if not f.exists():
        return False
    try:
        return bool(json.loads(f.read_text(encoding="utf-8")).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def login_state() -> dict:
    return dict(_STATE)


def _write_flag(ok: bool, note: str = "") -> None:
    flag_path().write_text(
        json.dumps({"ok": ok, "at": time.time(), "note": note}, ensure_ascii=False),
        encoding="utf-8")


def _launch(p, headless: bool):
    return p.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir()),
        channel="msedge",
        headless=headless,
        locale="zh-CN",
        viewport={"width": 1280, "height": 920},
        args=["--disable-blink-features=AutomationControlled",
              "--disable-infobars"],
        user_agent=UA_WIN,
    )


def _api_url(base_url: str, instance_id: int) -> str:
    return (f"{base_url.rstrip('/')}/api/v1/design-service/instance/"
            f"{instance_id}/f3mf?type=download")


def _read_api(page, api: str, tries: int = 6, gap: float = 2.0) -> str:
    """打开接口地址并读出响应正文（让浏览器自己处理 Cloudflare 挑战）。"""
    page.goto(api, timeout=45000, wait_until="domcontentloaded")
    txt = ""
    for _ in range(tries):
        txt = page.evaluate("document.body ? document.body.innerText : ''") or ""
        if '"url"' in txt or "请登录" in txt:
            return txt
        time.sleep(gap)
    return txt


def _probe_logged_in(ctx) -> bool | None:
    """接口探针：True=已登录，False=未登录，None=判断不了。"""
    api = _api_url(settings.base_url, PROBE_INSTANCE)
    page = None
    try:
        page = ctx.new_page()
        txt = _read_api(page, api)
        if '"url"' in txt:
            return True
        if "请登录" in txt:
            return False
    except Exception:  # noqa: BLE001
        return None
    finally:
        if page is not None:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
    return None


def start_login(timeout_s: int = LOGIN_TIMEOUT_S) -> dict:
    """在服务端拉起一个可见窗口，让用户完成登录。异步执行。"""
    with _LOCK:
        if _STATE["running"]:
            return {"ok": True, "started": True,
                    "message": "登录窗口已经打开了，去那个 Edge 窗口完成登录"}
        _STATE.update(running=True, ok=False, started=time.time(),
                      message="正在打开登录窗口…")
    threading.Thread(target=_login_worker, args=(timeout_s,), daemon=True).start()
    return {"ok": True, "started": True,
            "message": "登录窗口已打开：屏幕上的 Edge，登完会自动保存"}


def _login_worker(timeout_s: int) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # noqa: BLE001
        _STATE.update(running=False, message=f"Playwright 不可用：{type(e).__name__}")
        _write_flag(False, "playwright missing")
        return

    ok = False
    note = ""
    try:
        with sync_playwright() as p:
            ctx = _launch(p, headless=False)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(f"{settings.base_url}/zh", timeout=60000,
                      wait_until="domcontentloaded")
            time.sleep(2)
            try:
                page.locator("button:has-text('登录')").first.click(timeout=6000)
            except Exception:  # noqa: BLE001
                pass  # 已经登录或按钮不在预期位置

            deadline = time.time() + timeout_s
            while time.time() < deadline:
                verdict = _probe_logged_in(ctx)
                if verdict is True:
                    ok = True
                    note = "接口探针通过"
                    break
                time.sleep(4)
            if not ok:
                note = note or "等待登录超时"
            ctx.close()
    except Exception as e:  # noqa: BLE001
        note = f"{type(e).__name__}: {e}"
    finally:
        _write_flag(ok, note)
        _STATE.update(running=False, ok=ok,
                      message="登录成功，已保存" if ok else f"没等到登录（{note}）")


def get_download_json(instance_id: int, base_url: str,
                      timeout_ms: int = 50000) -> dict:
    """用已登录的 profile 打开下载接口，拿到 {"url": 签名直链}。"""
    if not is_logged_in():
        return {"ok": False, "error_code": "DOWNLOAD_AUTH",
                "message": "还没登录 MakerWorld：首页点「点这里登录 MakerWorld」，在弹出的窗口里登一次"}

    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error_code": "DOWNLOAD_AUTH",
                "message": f"Playwright 不可用：{type(e).__name__}"}

    api = (f"{base_url.rstrip('/')}/api/v1/design-service/instance/"
           f"{instance_id}/f3mf?type=download")
    text = ""
    try:
        with sync_playwright() as p:
            ctx = _launch(p, headless=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                # 先过一次首页拿 Cloudflare clearance，再打开接口
                page.goto(f"{base_url.rstrip('/')}/zh", timeout=timeout_ms,
                          wait_until="domcontentloaded")
                time.sleep(1.5)
                text = _read_api(page, api, tries=8, gap=2.0)
            finally:
                ctx.close()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": f"浏览器换直链失败：{type(e).__name__}"}

    if "请稍候" in text[:400] or "Just a moment" in text[:400]:
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": "被 Cloudflare 挑战拦住，稍后重试"}

    try:
        j = json.loads(text)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error_code": "DOWNLOAD_BLOCKED",
                "message": f"接口返回不可解析（{text[:80]}）"}

    if not j.get("url"):
        msg = j.get("error") or "接口没有返回下载地址"
        code = "DOWNLOAD_AUTH" if "登录" in str(msg) else "DOWNLOAD_BLOCKED"
        if code == "DOWNLOAD_AUTH":
            _write_flag(False, "登录态已失效")
        return {"ok": False, "error_code": code, "message": msg}

    return {"ok": True, "url": j["url"], "name": j.get("name") or ""}
