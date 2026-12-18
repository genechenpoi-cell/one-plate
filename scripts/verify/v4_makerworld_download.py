#!/usr/bin/env python3
"""V4：从 makerworld.com.cn 取模型页面，尝试拿到 3MF 下载地址。

这一版故意不硬编码下载 API：先抓页面，把可用的字段和候选链接打印出来，
确认接口形状后再固化到 app/makerworld.py。国内站对无 UA 的请求直接 403。

用法：
  python v4_makerworld_download.py --url "https://makerworld.com.cn/zh/models/123456"
  python v4_makerworld_download.py --url "..." --token "从浏览器复制的 Cookie/Token" --save
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _util import ROOT, ensure_dir, fail, hr, info, load_env, ok

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")

MODEL_ID_PATTERNS = [
    r"/models/(\d+)",
    r"/zh/models/(\d+)",
    r"designId=(\d+)",
]


def parse_model_id(url: str) -> str | None:
    for p in MODEL_ID_PATTERNS:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


def main() -> int:
    env = load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token", default=env.get("MAKERWORLD_TOKEN", ""))
    ap.add_argument("--save", action="store_true", help="把页面和 3MF 存到 data/cache")
    args = ap.parse_args()

    mid = parse_model_id(args.url)
    if not mid:
        fail("链接里解析不出模型 ID（LINK_INVALID 场景）")
        return 2
    ok(f"模型 ID: {mid}")

    try:
        import requests
    except ImportError:
        fail("需要 requests：pip install requests")
        return 2

    headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
    if args.token:
        if args.token.lower().startswith("bearer"):
            headers["Authorization"] = args.token
        else:
            headers["Cookie"] = args.token
        info("已带上登录凭证")

    page = f"https://makerworld.com.cn/zh/models/{mid}"
    hr(f"GET {page}")
    try:
        r = requests.get(page, headers=headers, timeout=30)
    except Exception as e:  # noqa: BLE001
        fail(f"请求失败：{e}")
        return 1

    info(f"HTTP {r.status_code}，{len(r.content)} 字节")
    if r.status_code in (401, 403):
        fail("被拒（DOWNLOAD_AUTH / 风控场景）。需要浏览器里的完整 Cookie，或改用真实浏览器抓")
        return 1
    if r.status_code != 200:
        fail(f"非 200：{r.status_code}")
        return 1

    html = r.text
    if args.save:
        cache = ensure_dir(ROOT / "data" / "cache")
        (cache / f"model_{mid}.html").write_text(html, encoding="utf-8")
        ok(f"页面已存档 {cache / f'model_{mid}.html'}")

    hr("页面里找到的候选信息")
    for name, pat in {
        "designId": r'"designId"\s*:\s*"?(\d+)',
        "instanceId": r'"instanceId"\s*:\s*"?(\d+)',
        "profileId": r'"profileId"\s*:\s*"?(\d+)',
        "title": r'<title>(.*?)</title>',
    }.items():
        m = re.search(pat, html, re.S)
        print(f"  {name}: {m.group(1)[:60] if m else '未找到'}")

    st = re.search(r'__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    if st:
        try:
            data = json.loads(st.group(1))
            ok("解析到 __NEXT_DATA__，顶层 keys: " + ", ".join(list(data.keys())[:8]))
            if args.save:
                cache = ensure_dir(ROOT / "data" / "cache")
                (cache / f"model_{mid}.next.json").write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            fail(f"__NEXT_DATA__ 解析失败：{e}")

    links = sorted(set(re.findall(r'https?://[^"\'\s<>]+?\.3mf[^"\'\s<>]*', html)))
    if links:
        ok(f"页面里直接出现 {len(links)} 个 .3mf 链接")
        for l in links[:5]:
            print("   ", l[:140])
    else:
        info("页面里没有直接的 .3mf 链接 —— 下载地址由前端接口/加密参数生成，需要抓包确认")

    print("\n下一步：把上面打印的内容发我，据此固化 makerworld.py 的真实接口。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
