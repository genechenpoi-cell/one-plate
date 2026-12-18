#!/usr/bin/env python3
r"""V2：用 Python 通过隐式 FTPS（990）上传文件到 P1S SD 卡，并校验大小。

关键点：P1S 要求数据通道复用控制通道的 TLS 会话，否则 425 或直接断开。
这里用 TLS1.2 + session 复用（Python 3.12 的 ssl.wrap_socket 支持 session 参数）。

用法：
  python v2_ftps_upload.py --dry-run          # 只连接 + LIST 根目录
  python v2_ftps_upload.py --file E:\one-plate\data\jobs\v1\v1_output.gcode.3mf
"""
from __future__ import annotations

import argparse
import re
import socket
import ssl
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _util import ROOT, fail, hr, info, load_env, ok


class FTPError(RuntimeError):
    pass


class BambuFTPS:
    def __init__(self, host: str, port: int, user: str, password: str, timeout: float = 30.0):
        self.host, self.port = host, port
        self.timeout = timeout
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        try:
            self.ctx.set_ciphers("DEFAULT@SECLEVEL=1")
        except ssl.SSLError:
            pass
        raw = socket.create_connection((host, port), timeout=timeout)
        self.ctrl = self.ctx.wrap_socket(raw, server_hostname=host)
        self.session = self.ctrl.session  # 供数据通道复用
        self._f = self.ctrl.makefile("rb")
        self._expect("220")

    # ---------- 基础 ----------
    def _readline(self) -> str:
        line = self._f.readline()
        if not line:
            raise FTPError("控制通道已关闭")
        return line.decode("utf-8", "replace").rstrip("\r\n")

    def _expect(self, code: str) -> list[str]:
        line = self._readline()
        lines = [line]
        if line[:3].isdigit() and line[3:4] == "-":
            base = line[:3]
            while True:
                n = self._readline()
                lines.append(n)
                if n.startswith(base + " ") or not n[:3].isdigit():
                    break
        if not line.startswith(code):
            raise FTPError(f"期望 {code}，实际: {' | '.join(lines[:3])}")
        return lines

    def cmd(self, command: str, expect: str) -> list[str]:
        self.ctrl.sendall((command + "\r\n").encode("utf-8"))
        return self._expect(expect)

    def login(self, user: str, password: str) -> None:
        self._expect("220")
        self.cmd(f"USER {user}", "331")
        self.cmd(f"PASS {password}", "230")
        self.cmd("PBSZ 0", "200")
        self.cmd("PROT P", "200")
        ok("登录与 PROT P 已通过")

    def _pasv(self) -> tuple[str, int]:
        lines = self.cmd("PASV", "227")
        m = re.search(r"(\d+),(\d+),(\d+),(\d+),(\d+),(\d+)", lines[-1])
        if not m:
            raise FTPError(f"解析 PASV 失败: {lines[-1]}")
        g = m.groups()
        return ".".join(g[:4]), int(g[4]) * 256 + int(g[5])

    def _data_socket(self) -> ssl.SSLSocket:
        ip, port = self._pasv()
        raw = socket.create_connection((ip, port), timeout=self.timeout)
        try:
            return self.ctx.wrap_socket(raw, server_hostname=self.host, session=self.session)
        except TypeError:  # 老版本没有 session 关键字
            return self.ctx.wrap_socket(raw, server_hostname=self.host)

    def _read_data(self, sock: ssl.SSLSocket) -> bytes:
        chunks = []
        while True:
            b = sock.recv(65536)
            if not b:
                break
            chunks.append(b)
        sock.close()
        return b"".join(chunks)

    # ---------- 业务 ----------
    def listing(self, path: str = "/") -> list[str]:
        ds = self._data_socket()
        self.cmd(f"TYPE A", "200")
        self.cmd(f"LIST {path}", "150")
        data = self._read_data(ds)
        self._expect("226")
        return [l for l in data.decode("utf-8", "replace").splitlines() if l.strip()]

    def size_of(self, remote: str) -> int | None:
        try:
            lines = self.cmd(f"SIZE {remote}", "213")
            return int(lines[-1].split()[-1])
        except FTPError:
            return None

    def upload(self, local: Path, remote: str) -> int:
        payload = local.read_bytes()
        self.cmd("TYPE I", "200")
        info("发送 STOR …")
        self.cmd(f"STOR {remote}", "150")
        ds = self._data_socket_with_session_after_stor()
        ds.sendall(payload)
        ds.close()
        self._expect("226")
        info(f"已写入 {len(payload)} 字节")
        return len(payload)

    def _data_socket_with_session_after_stor(self) -> ssl.SSLSocket:
        # STOR 之后服务器已在 PASV 端口等数据；此时建连并复用会话
        ip, port = self._last_pasv
        raw = socket.create_connection((ip, port), timeout=self.timeout)
        try:
            return self.ctx.wrap_socket(raw, server_hostname=self.host, session=self.session)
        except TypeError:
            return self.ctx.wrap_socket(raw, server_hostname=self.host)

    def close(self) -> None:
        try:
            self.cmd("QUIT", "221")
        except Exception:  # noqa: BLE001
            pass
        for s in (self._f, self.ctrl):
            try:
                s.close()
            except Exception:  # noqa: BLE001
                pass


def main() -> int:
    env = load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.1.100")
    ap.add_argument("--port", type=int, default=990)
    ap.add_argument("--code", default=env.get("PRINTER_ACCESS_CODE", ""))
    ap.add_argument("--file", default=None, help="要上传的本地文件")
    ap.add_argument("--remote", default=None, help="SD 卡上的文件名")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not args.code:
        hr("缺少访问码")
        fail("没读到 PRINTER_ACCESS_CODE。在打印机屏幕：设置 → 网络 → 局域网访问码，填进 E:\\one-plate\\.env")
        return 2

    hr(f"连接 {args.host}:{args.port}")
    ftp = BambuFTPS(args.host, args.port, "bblp", args.code)
    try:
        ftp.login("bblp", args.code)
        listing = ftp.listing("/")
        ok(f"根目录 {len(listing)} 条")
        for line in listing[:20]:
            print("   ", line)
        if args.dry_run or not args.file:
            info("dry-run 结束")
            return 0

        local = Path(args.file)
        if not local.exists():
            fail(f"本地文件不存在: {local}")
            return 2
        remote = args.remote or local.name
        sent = ftp.upload(local, remote)
        size = ftp.size_of(remote)
        if size is None:
            listing2 = ftp.listing("/")
            matched = any(remote in l for l in listing2)
            ok(f"重新 LIST 找到文件: {matched}")
            return 0 if matched else 1
        if size == sent:
            ok(f"大小一致：{size} 字节")
            return 0
        fail(f"大小不一致：本地 {sent}，远端 {size}")
        return 1
    except Exception as e:  # noqa: BLE001
        fail(f"{type(e).__name__}: {e}")
        return 1
    finally:
        ftp.close()


if __name__ == "__main__":
    raise SystemExit(main())
