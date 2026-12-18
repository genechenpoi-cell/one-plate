# one-plate

**一盘搞定。**

把官网下载的一堆 3MF/STL 放到一张床上：自动摆位、逐件判断要不要支撑、用 OrcaSlicer 切片，再把成品直接推进拓竹打印机的 SD 卡。全程手机浏览器操作，同一局域网内即可，不用装 App。

<p align="center">
  <img src="docs/screens/3-arrange.png" width="320" alt="3D 摆盘预览，红点标悬空" />
</p>

<p align="center">
  <img src="docs/screens/1-upload.png" width="176" alt="上传与预设" />&nbsp;&nbsp;
  <img src="docs/screens/2-pick.png" width="176" alt="选件与按件支撑" />&nbsp;&nbsp;
  <img src="docs/screens/4-devices.png" width="176" alt="局域网设备发现" />
</p>

<p align="center"><em>上传 → 选件（逐件支撑评级）→ 3D 摆盘（红点即悬空）→ 局域网发现打印机。</em></p>

[English](README.md)

## 功能

- **多模型拼一盘** —— 一次传多个 3MF/STL，或从本地模型库挑；逐件选打不打、改份数、选 AMS 颜色、勾支撑。
- **自动摆位** —— 包围盒 + rectpack 打包，可设间距、留白、旋转、居中，并避开禁放区（比如左下角切刀位）。
- **按件支撑评级** —— 每件给「不用支撑 / 可不勾 / 建议勾 / 必须勾」，理由写清楚：大面积悬空、细桥、或「小底面顶大悬空」这种最容易炒粉的件。有风险的件缩略图右下角标红点或黄点。
- **按件支撑开关** —— 不勾 = 显式关掉（`enable_support=0`）；勾 = 该件按 60° 阈值开支撑。切片完会回报实际生成了多少条支撑线，勾了不等于一定有。
- **3D 预览** —— WebGL 盘面视图，单指拖动旋转、双指缩放；单件还有可旋转的小窗。
- **切片 + 推送** —— 调 OrcaSlicer 命令行，预设打平后传入（含多色 AMS 槽），再用隐式 FTPS 传到 SD 卡并校验文件大小。
- **机型 × 材料 × 质量 × 板型** —— P1S / A1 / A1 mini × PLA Basic / PLA Matte / PETG HF / ABS × 0.20 / 0.16 mm × 纹理 PEI / 光滑 PEI / 低温板 / 工程板 / 高温板。床尺寸和禁放区跟着机型走。
- **局域网发现与多设备** —— 扫网段 990 端口找打印机，界面上添加设备，每个任务单独选一台。访问码只存在 `.env`。
- **中英双语、纯手机端** —— 右上角一键切换，默认中文；单页 H5，iOS Safari 直接可用。
- **模型库与历史** —— 传过的件留本地可复用，切过的盘留在历史里随时再来一单。

## 环境要求

| 项目 | 说明 |
| --- | --- |
| Windows 10/11 | 主要在这上面开发和测试，Linux / macOS 理论可用 |
| Python 3.12 | 也可以用 `runtime/` 下的便携运行时 |
| [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer) 2.5+ | **需要自己装**，预设包里要含你的机型 |
| 拓竹打印机 | 需开启局域网模式并拿到访问码；P1S 有真机验证，A1 / A1 mini 目前验证到「能切片」 |

## 快速开始

```powershell
git clone https://github.com/genechenpoi-cell/one-plate.git
cd one-plate

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

copy config.example.yaml config.yaml     # 改：打印机 IP、OrcaSlicer 路径
copy .env.example .env                   # 填：PRINTER_ACCESS_CODE

python -m uvicorn app.main:app --host 0.0.0.0 --port 8848
```

电脑上开 `http://127.0.0.1:8848`，手机（同一 WiFi）开 `http://<你电脑的IP>:8848`。

附带的脚本：

- `scripts\start.ps1` —— 前台启动服务
- `scripts\install_auto_start.ps1` —— 开机自启
- `scripts\add_firewall_rule.ps1` —— 放行 8848 端口（需管理员）

## 配置

`config.yaml`（已被 git 忽略）从 `config.example.yaml` 复制：

| 键 | 含义 |
| --- | --- |
| `printer.host` | 打印机内网 IP |
| `printer.name` / `printer.series` | 机型名，用来校验切片输出 |
| `printer.ftps_port` | FTPS 端口，拓竹是 990 |
| `bed.size` | 床尺寸 mm，预设里没写机型时兜底 |
| `bed.exclude_zones` | `[x0, y0, x1, y1]`，模型禁止占用的矩形 |
| `arrange.*` | 间距、留白、是否旋转、是否居中 |
| `slicer.exe` | `orca-slicer.exe` 的完整路径 |
| `server.bind_host` / `bind_port` | HTTP 监听地址 |
| `printers`（可选） | `{id, name, model, host}` 列表；界面里添加的设备存在 `data/printers.json`，优先级更高 |

`.env`（已被 git 忽略）：

| 变量 | 含义 |
| --- | --- |
| `PRINTER_ACCESS_CODE` | 第一台设备的访问码 |
| `PRINTER_ACCESS_CODE_<ID>` | 第 2、3… 台的访问码（`ID` 转大写，非字母数字换 `_`） |
| `PRINTER_HOST` / `SLICER_EXE` | 覆盖上面两项机器相关配置 |
| `MAKERWORLD_TOKEN` / `MAKERWORLD_COOKIE` | 可选，用于解析 MakerWorld 链接 |
| `APP_TOKEN` | 可选，给 API 加 token 校验 |
| `HA_WEBHOOK_URL` | 可选，把任务事件推到 Home Assistant |

## 已知限制

- 只支持拓竹的 FTPS（隐式 TLS、用户 `bblp`），其他牌子不行。
- 支撑评级是几何启发式，不是切片模拟 —— 它告诉你该看哪儿，不能替代切片预览。
- 发现功能是扫 990 端口的 TCP 探测；跨网段或被防火墙挡住的打印机扫不到。
- MakerWorld 链接解析是尽力而为，站点一改可能失效；手动传 3MF 永远可用。
- `data/`（任务、模型库、设备清单）故意不入库，请自行备份。

## 许可

MIT，见 [LICENSE](LICENSE)。

本项目把 OrcaSlicer 当外部进程调用，OrcaSlicer 本身是 AGPL-3.0，并未打包或再分发。Bambu Lab、P1S、A1、MakerWorld 是各自权利人的商标，本项目与其无关联。
