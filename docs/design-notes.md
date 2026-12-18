# P1S 多模型一盘搞定 —— 搭建方案（落地修订版）

> 与原方案的差异见文末「修订记录」。原文保留在 `docs/搭建方案.md`。

## 0. 环境实测结论（2026-12-17）

| 项 | 方案假设 | 实测 | 处理 |
|---|---|---|---|
| 服务器机器 | 家里 Windows 电脑 | 书房台式机 `<your-pc>`，MAC `<redacted-mac>`（与 HA 唤醒配置一致） | 确认 |
| 部署盘 | `D:\p1s-plate-hub` | **本机没有 D 盘**，只有 C（剩 22GB）和 E（剩 369GB） | 改 `E:\p1s-plate-hub` |
| 打印机 IP | `192.168.1.50` | `192.168.1.100`（990/8883/3000/3002 全开） | 改配置 |
| 局域网网段 | 192.168.1.x | `192.168.1.0/24`，本机 `192.168.1.101`，HA `192.168.1.102` | 防火墙规则按 192.168.1.0/24 |
| Python | 3.12 | 系统未装 Python；`python` 命中的是豆包沙箱内置 3.14 | 装独立 3.12（建议 embeddable 到 `runtime\python312`） |
| OrcaSlicer | 已装 | **未安装** | 需安装 |
| Tailscale | 已装 | **未安装** | 需安装 + 登录 |
| NSSM | 待装 | 未安装 | 第一期末尾再装 |
| 端口 8848 | 待确认 | 空闲 | 可用 |
| HA 长期令牌 | 可用 | `/api/states` 返回 **401** | 令牌已失效，需在 HA 里重新生成 |

## 1. 目录

```
E:\p1s-plate-hub\
├─ app\               # FastAPI 服务
├─ web\               # H5 单页
├─ profiles\          # OrcaSlicer 导出的 machine/process/filament JSON
├─ data\
│  ├─ jobs\           # 每个任务一个目录
│  └─ cache\          # 下载缓存
├─ scripts\verify\    # V1–V4 验证脚本
├─ docs\
├─ config.yaml
├─ .env               # 访问码等敏感信息
└─ requirements.txt
```

## 2. V1–V4 验证

| 编号 | 脚本 | 命令 | 通过标准 |
|---|---|---|---|
| V1 | `v1_make_3mf_and_slice.py` | `python v1_make_3mf_and_slice.py --slice` | 产出 `.gcode.3mf`，两个方块位置 ±60mm |
| V2 | `v2_ftps_upload.py` | `python v2_ftps_upload.py --dry-run` | 连上 990，LIST 出根目录 |
| V3 | `v3_handy_check.md` | 手动 | Handy 能看到文件并开始打印 |
| V4 | `v4_makerworld_download.py` | `python v4_makerworld_download.py --url <链接>` | 拿到 3MF 或至少摸清接口形状 |

## 3. 修订记录

1. **部署路径**：`D:\` 不存在 → `E:\p1s-plate-hub`。
2. **打印机地址**：`192.168.1.50` → `192.168.1.100`；网段改 `192.168.1.0/24`。
3. **Python**：系统没有可用 Python，沙箱自带的 3.14 不能做常驻服务 → 装独立 3.12 embeddable。
4. **前端 CDN**：方案写「Vue 3 从 CDN 加载」，Tailscale 内网 + 国内网络下 CDN 可能不稳，改成 Vue 单文件本地内置。
5. **V2 的 FTPS**：`ftplib.FTP_TLS` 不直接支持 session 复用，脚本里用自写 TLS 通道实现，比子类化 ftplib 更可控。
6. **HA 令牌**：401，通知链路要等新令牌。
