"""FTPS 上传到 P1S SD 卡。

P1S 的两个硬要求，不满足直接失败：
  1. 隐式 TLS，端口 990，用户名固定 bblp，密码是局域网访问码；
  2. 数据通道必须复用控制通道的 TLS 会话（session reuse），否则服务器拒绝。
"""
from __future__ import annotations

import re
import socket
import ssl
from dataclasses import dataclass
from pathlib import Path


class FTPError(RuntimeError):
    pass


@dataclass
class UploadResult:
    ok: bool
    remote: str | None = None
    size: int | None = None
    error_code: str | None = None
    message: str = ""


SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_\-.]")


def safe_filename(name: str, max_len: int = 80) -> str:
    """打印机和 Handy 对中文名支持不稳，只留 ASCII 安全字符。"""
    base = SAFE_NAME_RE.sub("_", name)
    base = re.sub(r"_+", "_", base).strip("_")
    if not base.lower().endswith(".gcode.3mf"):
        base = base + ".gcode.3mf"
    return base[:max_len]


class BambuFTPS:
    def __init__(self, host: str, port: int = 990, user: str = "bblp",
                 password: str = "", timeout: float = 30.0):
        if not password:
            raise FTPError("访问码为空")
        self.host, self.port, self.user = host, port, user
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
        self.session = self.ctrl.session
        self._f = self.ctrl.makefile("rb")
        self._expect("220")
        self._login(password)

    # ------------------------------------------------------------ 协议基础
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
            raise FTPError(f"期望 {code}，实际：{' | '.join(lines[:3])}")
        return lines

    def cmd(self, command: str, expect: str) -> list[str]:
        self.ctrl.sendall((command + "\r\n").encode("utf-8"))
        return self._expect(expect)

    def _login(self, password: str) -> None:
        self.cmd(f"USER {self.user}", "331")
        self.cmd(f"PASS {password}", "230")
        self.cmd("PBSZ 0", "200")
        self.cmd("PROT P", "200")

    def _pasv(self) -> tuple[str, int]:
        lines = self.cmd("PASV", "227")
        m = re.search(r"(\d+),(\d+),(\d+),(\d+),(\d+),(\d+)", lines[-1])
        if not m:
            raise FTPError(f"PASV 解析失败：{lines[-1]}")
        g = m.groups()
        return ".".join(g[:4]), int(g[4]) * 256 + int(g[5])

    def _data_socket(self) -> ssl.SSLSocket:
        ip, port = self._pasv()
        raw = socket.create_connection((ip, port), timeout=self.timeout)
        try:
            return self.ctx.wrap_socket(raw, server_hostname=self.host, session=self.session)
        except TypeError:
            return self.ctx.wrap_socket(raw, server_hostname=self.host)

    def listing(self, path: str = "/") -> list[str]:
        self.cmd("TYPE A", "200")
        ds = self._data_socket()
        self.cmd(f"LIST {path}", "150")
        chunks = []
        while True:
            b = ds.recv(65536)
            if not b:
                break
            chunks.append(b)
        ds.close()
        self._expect("226")
        return [l for l in b"".join(chunks).decode("utf-8", "replace").splitlines() if l.strip()]

    def upload(self, local: Path, remote: str) -> int:
        payload = local.read_bytes()
        self.cmd("TYPE I", "200")
        ds = self._data_socket()
        self.cmd(f"STOR {remote}", "150")
        ds.sendall(payload)
        ds.close()
        self._expect("226")
        return len(payload)

    def size_of(self, remote: str) -> int | None:
        try:
            lines = self.cmd(f"SIZE {remote}", "213")
            return int(lines[-1].split()[-1])
        except FTPError:
            return None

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


# ---------------------------------------------------------------- 对外接口

def upload_to_printer(local: Path, host: str, access_code: str,
                      remote_name: str | None = None,
                      port: int = 990, timeout: float = 60.0) -> UploadResult:
    remote = safe_filename(remote_name or local.name)
    client = None
    try:
        client = BambuFTPS(host, port, "bblp", access_code, timeout)
        sent = client.upload(local, remote)
        size = client.size_of(remote)
        if size is None:
            found = any(remote in line for line in client.listing("/"))
            if found:
                return UploadResult(ok=True, remote=remote, size=sent,
                                    message="已上传（通过 LIST 确认存在）")
            return UploadResult(ok=False, error_code="SD_ERROR", remote=remote,
                                message="上传后列表里找不到该文件")
        if size == sent:
            return UploadResult(ok=True, remote=remote, size=size,
                                message=f"已上传 {size} 字节，大小校验一致")
        return UploadResult(ok=False, error_code="SD_ERROR", remote=remote,
                            message=f"大小不一致：本地 {sent}，远端 {size}")
    except ConnectionRefusedError:
        return UploadResult(ok=False, error_code="PRINTER_UNREACHABLE",
                            message="连接被拒绝，检查打印机是否开机、IP 是否变化")
    except (socket.timeout, ssl.SSLError, OSError) as e:
        return UploadResult(ok=False, error_code="PRINTER_UNREACHABLE",
                            message=f"连接失败：{type(e).__name__} {e}")
    except FTPError as e:
        return UploadResult(ok=False, error_code="SD_ERROR", message=str(e))
    finally:
        if client is not None:
            client.close()


def check_printer(host: str, access_code: str, port: int = 990) -> tuple[bool, str]:
    """给 /api/health 用的轻量探活：只连 990 端口，不登录。"""
    try:
        s = socket.create_connection((host, port), timeout=3)
        s.close()
        return True, "FTPS 端口可达"
    except OSError as e:
        return False, f"连不上 {host}:{port}（{type(e).__name__}）"
