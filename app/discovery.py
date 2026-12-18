"""局域网找拓竹打印机：扫 990 端口 + TLS banner 识别。

P1S 固件的 SSDP（239.255.255.250:1990）和 mDNS `_bambu._tcp` 实测都不广播，
所以只能硬扫：对网段内每个 IP 连 990，握手后读首行 banner（`220 BBL-Pxxx FTP Server`）。
254 个地址 / 64 并发 / 每个 0.45s，通常 2~4 秒出结果。
"""
from __future__ import annotations

import re
import socket
import ssl
import subprocess
from concurrent.futures import ThreadPoolExecutor

PORT = 990


def probe(host: str, timeout: float = 0.45) -> str | None:
    """990 端口连通且是拓竹 FTPS 时返回 banner，否则 None。"""
    try:
        raw = socket.create_connection((host, PORT), timeout=timeout)
    except OSError:
        return None
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        try:
            ctx.set_ciphers("DEFAULT@SECLEVEL=1")
        except ssl.SSLError:
            pass
        raw.settimeout(1.2)
        sock = ctx.wrap_socket(raw, server_hostname=host)
        data = sock.recv(160)
        sock.close()
        banner = data.decode("utf-8", "ignore").strip()
    except Exception:  # noqa: BLE001
        try:
            raw.close()
        except OSError:
            pass
        return None
    return banner[:80] if "BBL" in banner else None


def model_code(banner: str) -> str:
    m = re.search(r"BBL-([A-Z]\d{3,4})", banner or "")
    return m.group(1) if m else ""


def detect_subnet(hint: str = "") -> str:
    """优先用 hint（通常是已配置打印机的 IP）的前三段，否则从 ipconfig 里挑本机网段。"""
    if hint and hint.count(".") >= 2:
        return ".".join(hint.split(".")[:3])
    try:
        out = subprocess.run(["ipconfig"], capture_output=True, text=True,
                             encoding="oem", errors="ignore", timeout=8).stdout
        for ip in re.findall(r"(\d+\.\d+\.\d+)\.\d+", out):
            if ip.startswith(("0.0.0", "127.0.0", "169.254")):
                continue
            return ip
    except Exception:  # noqa: BLE001
        pass
    return "192.168.0"


def scan(subnet: str, timeout: float = 0.45, workers: int = 64) -> list[dict]:
    hosts = [f"{subnet}.{i}" for i in range(1, 255)]
    found: list[dict] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for host, banner in zip(hosts, ex.map(lambda h: probe(h, timeout), hosts)):
            if banner:
                found.append({"host": host, "banner": banner,
                              "model_code": model_code(banner)})
    return found
