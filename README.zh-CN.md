# one-plate

> 把多个 3MF/STL 凑成一盘：自动摆位、自动判支撑、手机上一键切片并推到 SD 卡。
>
> 本文是完整开发/运维手册；英文简介与安装步骤见 [README.md](README.md)。

在 iPhone 上贴多个 MakerWorld 链接 → 自动下载、摆盘、切片 → 上传到 P1S 的 SD 卡 → 在 Handy 里点开始。

服务跑在书房台式机（`<your-pc>`，本机 IP `192.168.1.101`），打印机 `192.168.1.100`。

---

## 界面

<p align="center">
  <img src="docs/screens/1-upload.png" width="176" alt="上传与预设" />&nbsp;&nbsp;
  <img src="docs/screens/2-pick.png" width="176" alt="选件与按件支撑" />&nbsp;&nbsp;
  <img src="docs/screens/3-arrange.png" width="176" alt="3D 摆盘预览" />&nbsp;&nbsp;
  <img src="docs/screens/4-devices.png" width="176" alt="局域网设备发现" />
</p>

430 × 932 手机视口实拍：① 上传 + 机型/材料/质量/板型四下拉；② 选件，逐件支撑开关与悬空提示；③ 3D 摆盘，红点标悬空并给出结论；④ 扫描局域网拓竹设备、填访问码、多设备切换。

---

## 当前状态（2026-12-18 更新）

| 环节 | 状态 | 说明 |
|---|---|---|
| 环境 | 完成 | 独立 Python 3.12.10（`runtime\python312`），OrcaSlicer 2.5.4 + 完整 BBL 预设 |
| 建任务 / 解析链接 | 完成 | curl_cffi 抓页面；被风控时改手动上传 3MF |
| 手动上传 3MF | 完成 | 上传页选文件 → ② 选件 |
| 摆盘 | 完成 | 包围盒 + rectpack，避禁放区；间距 8mm、四边留白 8mm、可旋转、居中 |
| **支撑评级** | 完成 | 每件给「不用支撑 / 可不勾 / 建议勾 / 必须勾」结论，缩略图右下角红黄绿点 |
| **按件支撑开关** | 完成 | 每行勾选框；勾 = object 级 `enable_support=1`（阈值 60°），不勾 = 显式 `enable_support=0` |
| **单件 3D 小窗** | 完成 | 点缩略图打开，单指拖动旋转、双指捏合缩放 |
| 切片 | 完成 | 切片后回报支撑条数（统计 `; FEATURE: Support`） |
| 上传 SD 卡 | 完成 | 隐式 FTPS + SIZE 校验；文件名 `plate_MMDD-HHMM_<件数>pc_<分钟>m_<克数>g` |
| 模型库 / 历史 | 完成 | 上传过的件可回看复用；历史任务可二次调整再切 |
| 开机自启 | 完成 | 启动文件夹 `one-plate.vbs` 指向 `E:\one-plate` |
| 版本管理 | 完成 | git 仓库，已开源：https://github.com/genechenpoi-cell/one-plate |

链路：选件（含支撑勾选）→ 摆盘（占用率实时算）→ 切片（时长/克数/支撑条数）→ 上传 SD 卡（大小校验）→ Handy 里点开始。

> 下面各章节保留的是每轮开发和排障的原始记录，文中出现的 `p1s_` 文件名为旧版命名（现在统一为 `plate_`），旧目录 `E:\p1s-plate-hub` 已迁移到 `E:\one-plate`。

---

## 真模型（不是方块）

`models\` 下是从 OrcaSlicer 自带素材里抽出来的单件真模型，可直接在页面里手动上传：

| 文件 | 尺寸 | 三角面 | 体积 |
|---|---|---|---|
| `orca_cat_tall.3mf` | 75.0 × 75.0 × 55.3 mm | 143912 | 93.16 cm³ |
| `orca_cat_mid.3mf` | 75.0 × 75.0 × 37.5 mm | 67648 | — |
| `orca_cat_small.3mf` | 75.2 × 75.0 × 18.5 mm | 45008 | 62.93 cm³ |

来源：`resources\handy_models\OrcaSliced.3mf`，用 `scripts\make_demo_models.py` 抽出并居中。
两件一起摆盘实测：占用率 20%；切片 7.6 秒出结果 1h47m / 65.9g（PLA 21.75 米），产物 `.gcode.3mf` 3.6MB；
3D 预览 3.6 万三角面、数据 866KB、生成 1.2 秒。截图见 `docs/screens/3-arrange.png`。

---

## 3D 预览与尺寸

- 接口：`GET /api/jobs/{id}/scene` —— 返回 base64 打包的顶点/法线/索引
- 顶点在「底面中心为原点」的局部坐标里，前端加 `pos` 平移到盘内位置
- 面数用 `fast-simplification` 二次误差简化到每件 ≤18000 面（原始 14 万面的猫降到 1.8 万，形状几乎无损）
- 索引按顶点数自动选 uint16 / uint32，手机端 WebGL1 直接吃
- 前端零依赖：手写 mat4 + 两套着色器（带光照的对象 / 纯色线框），双面渲染避免 3MF 绕序不一致时出现破面
- 比例尺：地面 10mm 一格 + 盘面 256×256 边框，右下角有每件尺寸和体积

---

## 启动

```powershell
powershell -ExecutionPolicy Bypass -File E:\one-plate\scripts\start.ps1
```
启动后手机（同一 WiFi）打开 `http://192.168.1.101:8848`。

登录自启已装好（下次登录自动后台跑）；取消就删掉：
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\one-plate.vbs`

---

## 手机上的用法

1. 打开 `http://192.168.1.101:8848`，选预设；贴 MakerWorld 链接点「解析」，或直接挑 3MF 文件点「确认上传」
2. ② 选择要打印的对象：每件可停用 / 改数量 / 选 AMS 颜色；每行「☐ 支撑」按结论手动勾
3. 点缩略图看单件 3D（可拖动旋转）；点「生成摆盘预览」看整体，切「3D 视图 / 俯视图」，还有俯视/前视/侧视/仰视/复位
4. 点「导出到打印机」，等切片（结果里会显示支撑条数）→ 自动上传 SD 卡
5. 去 Handy → SD 卡 → 找 `plate_MMDD-HHMM_<件数>pc_<分钟>m_<克数>g` → 开始打印

SD 卡文件名里带件数、预计时长、耗材克数，在 Handy 里不看详情也知道这盘有多大。勾了支撑但切片 0 条支撑时，页面会红字提示，但不挡上传。

---

## 新增（2026-12-18）：双语 / 机型矩阵 / 局域网发现

**中英切换**：右上角 `EN ⇄ 中文`，默认中文，选择记在 localStorage。实现是 `web/i18n.js`：以中文原文为 key 在运行时整页替换，中文原文缓存在 `__zh` 上，切回中文时原样还原；动态渲染的新节点由 MutationObserver 兜底。

**机型 / 材料 / 质量 / 板型**：`profiles/presets.yaml` 改成矩阵写法（`machines × materials × qualities × plates`），加载时展开成 `<机型>__<材料>__<质量>__<板型>` 的 key。

- 机型：P1S、A1、A1 mini（床尺寸分别 256 / 256 / 180，禁放区只 P1S 有）
- 材料：PLA Basic、PLA Matte、PETG HF、ABS（A1 mini 没有 ABS 预设，下拉里自动不出现）
- 质量：0.20mm 标准、0.16mm 精细
- 板型：纹理 PEI、光滑 PEI、Cool Plate、Engineering Plate、High Temp Plate

任务里会记住自己的床尺寸与禁放区，摆盘、俯视预览、3D 场景都按任务走，不再吃 `config.yaml` 的全局 `bed`。旧 key（`pla_basic_020` 等）在 yaml 的 `aliases` 里做了映射，历史任务还能复用。

**局域网发现 + 多设备**：P1S 固件实测不广播 SSDP（1990）也不广播 mDNS（`_bambu._tcp`），所以按 990 端口硬扫当前网段，TLS 握手读首行 `220 BBL-Pxxx FTP Server` 认机器，254 个地址约 2 秒出结果。页面上点「设备」→「扫描局域网打印机」，点「用它」把 IP 填进表单，补上访问码保存即可。

- 设备清单存 `data/printers.json`（不入库），只有 `id / name / model / host`
- 访问码只在 `.env`：第 1 台用 `PRINTER_ACCESS_CODE`，其余用 `PRINTER_ACCESS_CODE_<ID大写>`（非字母数字换成 `_`）
- 每个任务绑定自己的设备（`printer_id`），切片后传到对应那台的 SD 卡

## 配置

- `config.yaml`：盘面 256³、间距 8mm、边距 8mm、切片器路径（仓库里只放 `config.example.yaml`）
- `.env`：`PRINTER_ACCESS_CODE`、`APP_TOKEN`（可选）、`HA_WEBHOOK_URL`、`MAKERWORLD_TOKEN`
- `profiles\presets.yaml`：`pla_basic_020` / `pla_basic_016` / `petg_hf_020`

> 预设必须传 OrcaSlicer **自带** `resources\profiles\BBL` 里的路径，传项目里的副本会报 `Preset was not found in the loaded bundle`；`slicer.py` 已按这个规则拼路径。

---

## 错误码

| code | 含义 | 处理 |
|---|---|---|
| `LINK_INVALID` | 链接无法解析 | 检查是不是 makerworld.com.cn 的模型页 |
| `DOWNLOAD_BLOCKED` | 被平台风控 / 直链过期 | 重新取一次直链，或手动上传 3MF |
| `NEED_LINK` | 没有可用直链 | 任务会停在「等直链」，把直链补进来就继续 |
| `MODEL_TOO_LARGE` | 单件超出盘面 | 缩放或换盘 |
| `PLATE_FULL` | 装不下 | 减数量或删最大件 |
| `SLICE_FAILED` / `SLICE_TIMEOUT` | 切片失败/超时 | 看 `data\jobs\<id>\` 与日志 |
| `PRINTER_UNREACHABLE` | 没访问码或打印机离线 | 填 `.env` 的 `PRINTER_ACCESS_CODE` |
| `SD_ERROR` | 上传失败 | 检查打印机 SD 卡与网络 |

---

## 目录

```
app\        config / threemf_reader / arranger / threemf_writer /
            slicer / scene / printer_ftps / jobs / notifier / makerworld / main
web\        index.html（H5 + WebGL 3D 预览）
models\     真模型 demo（orca_cat_*.3mf）
profiles\   presets.yaml + 三件套 JSON（副本仅留档）
scripts\    start.ps1、install_auto_start.ps1、add_firewall_rule.ps1、
            make_demo_models.py、verify\V1–V4
data\jobs\  每任务 src / merged.3mf / preview.svg / output.gcode.3mf
runtime\    Python 3.12 + 下载留存的安装包
docs\       方案文档、预览截图
```

---

## 还欠的几件事

1. ~~`PRINTER_ACCESS_CODE`~~ —— 已写入 `<redacted-access-code>` 并重启生效（2026-12-17 19:47）
2. 管理员跑 `scripts\add_firewall_rule.ps1` 放行 8848（右键「以管理员身份运行」，双击无效）
3. 出门在外要访问：装 Tailscale（需管理员）
4. MakerWorld 自动下载：已打通。直链由浏览器那边换（`POST /api/makerworld/links`），后端只负责下载文件与后续切片上传
5. HA 长令牌已失效（401），要用 webhook 通知得重新生成

## 下载链路（新：浏览器换直链，后端只搬文件）

1. 贴链接点「解析」→ 后端用 curl_cffi（chrome 指纹）抓模型页，解析出 `instances[]`（每个打印配置的 id / 重量 / 文件大小）。
2. 后端要下载时先查 `data/links.json` 直链池；没有就抛 `NEED_LINK`，任务停在 `downloading` 并写入 `need_links`，最多等 5 分钟。
3. 浏览器那边（豆包内置浏览器，本身就是你已登录的 MakerWorld）打开
   `https://makerworld.com.cn/api/v1/design-service/instance/{instanceId}/f3mf?type=download`，
   取回 `{"name","url"}`，把 url 交回后端：

   ```bash
   curl -X POST http://127.0.0.1:8848/api/makerworld/links \
        -H "Content-Type: application/json" \
        -d '{"links":[{"instance_id":3145183,"url":"https://makerworld.bblmw.cn/..."}]}'
   ```

4. 后端用 curl_cffi 拉这条签名直链（不需要 Cookie，约 300 秒内有效），校验 `PK` 头与页面 `size` 一致后落盘到 `data/cache/model_{modelId}_{instanceId}.3mf`。
5. 之后就是摆盘 / 3D 预览 / 切片 / 上传 SD 卡。同一个模型第二次直接命中缓存，不用再换直链。

H5 上那条绿点是状态提示，不再有登录按钮；停在「等直链」时会变黄并显示几个配置在等。

## 一键：只传 3MF（不贴链接、不登录）

H5 ① 卡片下方新增「上传并打印」：选一个或多个 `.3mf`，提交后自动跑完
**排版 → 切片 → 上传 SD 卡**，不用再点「发送到打印机」。

- 接口：`POST /api/jobs/upload?preset=pla_basic_020&auto=true`，multipart 字段 `files`（可多个）
- 建任务后 `auto_chain=true`，`arrange_stage` 结束自动 `submit slice`，切片完成直接 FTPS 推 SD 卡
- 实测：暗隼 172.2×152.8×22.4 mm → 自动排版 → 切片 0h29m / 7.34 g → SD 卡 `p1s_1217_2117_1pc_29m_7g.gcode.3mf`（409,949 字节）
- 多文件上传会各自建一个 model 条目，按当前摆盘算法拼到同一盘
## 按件数量/移除 + 多策略摆盘

- 卡片按“件”列出：每个 3MF 里的每个对象一行，可单独勾选（取消=不上盘）和设数量（1–20）。
  接口 `PUT /api/jobs/{job_id}/objects`，body `{index, selection:[{name,count,enabled,w,d,h}]}`。
- 摆盘改成多策略择优：排序（AREA/PERI/DIFF/LSIDE/SSIDE/NONE）× 装箱（Global/BBF/BFF/BNF）× 旋转开关，
  全部跑一遍取“放不下最少 + 占用率最高”，结果里带策略名，例如 `SORT_AREA/Global/rot=1`。
- 实测（同一批 8 个对象）：8 件都 47%；件数翻倍时差距明显——
  16 件：旧 10 件/59.3% → 新 11 件/76.2%；24 件：旧 10 件/61.5% → 新 12 件/80.3%。
  注意占用率 = 所有件真实底面积之和 / 可用盘面积，件少时天然偏低，不代表排得松。

## 页面流程（2026-12-17 重排）

首页只有一件事：**选文件 → 确认上传**。上传完自动跳到「选择要打印的对象」，
每个对象左边是后端渲染的等轴缩略图（`GET /api/jobs/{id}/thumb?model=&name=&size=`），
右边勾选 + 份数（−/＋）。点「生成摆盘预览」出 3D 视图；「重新选择」回上一步改勾选/份数，
「导出到打印机」才切片并推 SD 卡。不再有贴链接、解析、登录那一套。

- 缩略图由 `app/thumb.py` 用 Pillow 逐像素 z-buffer 渲染（等轴 45°/俯视 30°，先剔除背面再按法线打光），
  首次约 0.3~0.5 s/件，结果落在 `data/jobs/<id>/thumbs/`，第二次直接读文件。
- 上传时后台线程 `_warm_thumbs()` 预生成全部 112 px 缩略图，前端再逐张排队加载，
  避免一屏并发 6 个请求把 3MF 解析挤在一起。
- `job.json` 改成原子写（写 `.tmp` 再 `os.replace`），后台线程与主线程并发读写不会拿到半截文件。

## 摆盘留白与居中（2026-12-17 晚）

原 8 mm 留白 + 从角落起排，实打那批件贴到左边 11 mm、右边 18 mm，看着像要掉出盘外。改动：

- `config.yaml`：`margin_mm` 8 → 15；`exclude_zones` 显式写 `[0, 0, 18, 28]`（P1S 左前角切刀/擦嘴机构，
  压上去会撞刀），新增开关 `center: true`。
- `app/arranger.py`：新增 `center_offset()`，装箱完成后把整组包围盒平移到盘心，
  平移量受留白边界与禁放区约束（件多占满时自然退化为贴边），`message` 带 `·居中` 标记。
- 实测同一批 8 件：留白从 L11.0/R17.6/B31.0/T25.0 → L29.7/R29.7/B35.9/T35.9，四面对称，占用率 53%。
- 16 件仍然放不下（留白 8/10/12/15 都只进 10 件左右），瓶颈是矩形装箱本身，不是留白。

## 首层不粘 / 翘边的真因与修复（2026-12-17 夜）

- 现象：网格板首层大面积断线、圆盘边缘翘、靠左壁的件第二层就翘。
- 真因：切片预设里 **盘型是 Cool Plate（低温板），床温只有 35°C**，`M140 S35`；
  而机器装的是 Textured PEI，PLA 需要 55°C 才能焊住。网格板是细格栅薄壁、接触面积小，35°C 必失败。
  （模型本身没问题：merged.3mf 里所有对象 z 都从 0 起，不悬空。）
- Orca 的 `--load-settings` 只认 bundle 内**已登记**的预设，外部路径会被拒
  （`Preset was not found in the loaded bundle` / `not an instantiated preset in its vendor manifest`），
  命令行也没有 bed-type 参数。所以只能把覆盖后的工艺写成它自己 bundle 里的 Custom 预设。
- 实现（`app/slicer.py`）：`ensure_custom_process()` 把 BBL 的 inherits 链展开成扁平配置、
  套上 `presets.yaml` 的 `overrides`，写到 `resources/profiles/Custom/process/one-plate <preset>.json`，
  并在 `Custom.json` 的 process_list 里注册；每次切片前校验，Orca 升级冲掉会自动重建。
- 覆盖参数（PLA 两档）：`curr_bed_type=Textured PEI Plate`（35→55°C）、`initial_layer_speed=30`、
  `first_layer_flow_ratio=1.03`；PETG 只改床型。
- 摆盘：`spacing_mm` 6→8，件间不再挨着；`margin_mm=15` + 居中不变。
- 实测：同一盘 8 件 → `curr_bed_type=Textured PEI Plate`、`M140 S55`、`initial_layer_speed=30`、
  `first_layer_flow_ratio=1.03`；留白 L27.7/R27.7/B33.9/T33.9，间距 8mm，切片 5h10m / 71.8g。

## 多色 / 高级参数 / 多格式上传（2026-12-18）

### 输入格式
- `.3mf`：按盘解析，逐 object 选件（缩略图 / 份数 / AMS 槽位）。
- `.stl` / `.obj`：trimesh 载入后合成"单盘单对象"，件名取上传时的文件名。
- 后端 `threemf_reader.read_any()` 按扩展名分派；文件落盘仍是 `model_i.<ext>`，显示名另行保留，
  摆盘时用它替换对象名，否则成品里会叫 model_0。
- 上传接口白名单：`.3mf` `.stl` `.obj`。

### 按件多色（AMS）
- 选件页每行右侧 4 个色块 = AMS 槽 1~4；槽位颜色在「高级参数 / AMS 颜色」里改。
- 摆盘后把槽位写进 `Metadata/model_settings.config` 的 `object/extruder`。
- 切片时按用到的最大槽位生成 N 份扁平耗材预设（`one-plate filN XXXXXX`），
  `--load-filaments` 用**分号**串起来；逗号会被当成文件名的一部分。
- 耗材预设必须先扁平化（去掉 inherits），否则报 `Vendor bundle contains invalid presets`。
- 实测 2 件双色：`project_settings.filament_colour` 两色、`slice_info` 两个 filament、gcode 里有 T0/T1。
- 代价：同一层内不同颜色的件交替打印，每层都要换料冲刷。8 件单色 5h10m/71.8g，双色约 9.5h/105g。
- Handy 不用重新选颜色：槽位映射已经在 gcode.3mf 里；但 AMS 里实际装的料要和页面选的一致，
  材质不符时机器会要求确认。

### 高级参数
- 选件页折叠区「高级参数 / AMS 颜色」：层高、填充密度、墙数、顶壳层、支撑、raft。
- 只放行 `app/jobs.py` 的 `ADVANCED_ALLOW`；数组型参数（`initial_layer_speed`、`outer_wall_speed`）自动拆成两份。
- 接口 `PUT /api/jobs/{id}/advanced`，body `{"advanced":{...},"palette":{"1":"#FFFFFF",...}}`。
- Bambu 工艺里没有 `brim_type`，只改 `brim_width` 开不了 brim，所以下拉里不放 brim。

### 返回导航
- step2 → step1：`#btnToUpload`（清空已选文件与报错）。
- step3 → step2：`#btnBack`（重新选择）。
- step4 → step3：`#btnPreviewBack`（切回后调用 `V3.resize()`）。
## 模型库 / 历史记录 / 多色开关（2026-12-18 第三批）

### 默认单色，多色要勾
- 选件页顶部有「多色（每件选 AMS 槽）」勾选框，**默认不勾**。不勾时：色块隐藏、`object_selection.color` 强制 1、切片只写 1 个耗材（`filament_colour` 单值、gcode 无 T0/T1）。打印时 Handy 里只选文件 → 开始，颜色由实机那卷料决定。
- 勾上后每行出现 AMS 1–4 色块，可按对象分别指定槽位。**「件 → 槽」在切片时写死**：`Metadata/model_settings.config` 写 `<metadata key="extruder" value="N"/>`，切片用 `--load-filaments "fil1;fil2"`（分号分隔）。Handy 里只能改槽位映射，改不了「哪件用哪色」。
- 换料代价：小件实测双色 2 件 20 分钟 → 1 小时 23 分、12g → 22g。

### 模型库（data/library/<fid>/）
- 上传文件复制进库（`model.<ext>` + `meta.json`），job 的 `models[i].file` 指向库文件并记录 `library_id`。
- 首页「模型库」：缩略图网格，点开放大（512px），右上 × 删除。
- 删除只删文件与库记录；历史仍保留预览与参数，但标「模型已删」、「再来一单」置灰。
- 接口：`GET /api/library`、`GET /api/library/{fid}/thumb?name=&size=`、`DELETE /api/library/{fid}`。

### 历史记录（GET /api/history，最多 40 条）
- 字段：`id/created_at/state/pieces/print_time/filament_g/remote/title/preview/can_reuse/multicolor/error_code`。
- 「看结果」浮层：俯视 SVG + 件数 / 打印时长 / 耗材 / SD 卡文件名 / 状态。
- 「再来一单」→ `POST /api/jobs/{id}/reuse`：复制 models / selection / preset / palette / advanced / multicolor 成新任务（`reused_from` 指回原任务），直接进选件页。
- 文件已删 → 400「模型文件已删除：xxx」。

### 兜底
- worker 未捕获异常统一走 `_guard` → `failed` + `INTERNAL`，不再卡在 arranging / slicing。
- 摆盘前检查模型文件存在，缺文件直接 `FILE_GONE` 并提示重新上传。

### 其它
- `margin_mm` 已回到 **8mm**（上一批临时提到 15），仍 `center: true`。
- 库里小于 1MB 的文件显示 KB。
### 模型库直接打印（2026-12-18 追加）
- 卡片左上角圆形勾选可多选（最多 8 个文件），选中后卡片描蓝，底部出现「打印（N 个文件）」。
- 点击打印走 `POST /api/jobs/from-library`（body `{ids, preset}`）：直接引用库文件建任务，跳过上传，进入选件页，后续流程与上传完全一致。
- 卡片非勾选区域仍是放大查看（512px），右上 × 仍是删除；删掉的模型若在选中列表里会自动移出。
- 注意：从库建的任务引用的是库文件本身，删库后该任务同样不能摆盘/切片（历史预览仍保留）。

## 支撑自动评级 + 支撑开关（2026-12-18 追加）

### 怎么判断一件要不要支撑（app/support_eval.py）
- 只挑"朝下且接近水平"的面：法线 z 分量 < -0.62（约与水平夹角 < 38°）。45° 左右的倒斜面
  通常能打（V 齿长条实测打成了），不算危险面。
- 从面上往下看 2mm 内没有材料才算真悬空；贴床 5mm 内的孔/槽不算（桥接能从床面起跨，Orca 也会铺 brim）。
- 取真实悬空投影的最大连通块（3mm 网格），按"块内实际悬空面积 + 包围盒跨度"定级：
  - 块面积 >= 1200mm² 且跨度 >= 20mm，或块面积 >= 2400mm² → **必须开支撑**
  - 块面积 >= 600mm²，或 >= 300mm² 且跨度 >= 14mm → **临界，建议开**
  - 其余 → 免支撑
- 用真实案例校准：54×55×63 网孔筒（跨度 48mm、危险层在 54mm 高度）判"必须"；
  139×9×13 的 V 齿长条、42×42×7 齿轮盘、87×75×4 平板都判"免支撑"，与实打结果一致。

### 页面
- 选件页缩略图右下角：小红点 = 必须开支撑，小黄点 = 临界，无点 = 免支撑（鼠标悬停有跨度和危险层高度）。
- 有勾选中的件需要支撑时，选件页顶部出现提示条 + 「开树状支撑」按钮：一键设
  `enable_support=1`、`support_type=tree(auto)` 并展开高级参数；支撑已开时提示条自动收起。
- 高级参数新增三项：支撑类型（树状/普通）、桥接降速（35 / 25）、侧吹风扇（关）。

### 后端
- `ADVANCED_ALLOW` 新增 `support_type`、`support_threshold_angle`、`bridge_speed`、`bridge_flow`、`auxiliary_fan`；
  `bridge_speed`、`auxiliary_fan` 按双值数组写入（P1S 只用第一项，但格式必须保留）。
- `GET /api/library/{fid}/support`（`?recheck=true` 强制重算）：第一次算完把结果缓存在
  `data/library/<fid>/meta.json` 的 `support` 字段，后面直接读缓存。

### 实测
- 悬挑测试块（20×20×40 柱 + 70mm 横臂）：关支撑 28m/10.7g → 开支撑 44m/16.1g，
  gcode 里出现 197 条 `; FEATURE: Support`，确认开关和树状类型都真的生效。
- 网孔筒那盘开支撑切片：1h11m/25.8g，但 gcode 里一条 Support 都没有 —— Orca 认为小孔自己能桥接，
  不生成支撑。所以"必须开支撑"这一档更多是我们的经验判断，Orca 不一定自动兜住：
  这类密集网孔件要同时关侧吹、把桥接速度降到 25–35。


## 按件支撑开关 + 3D 手势与悬空红点（2026-12-18 第四批）

### 单件三态支撑（真的按件，不是全局）
- 选件页点缩略图 → 单件详情：512px 大图、尺寸、评级理由（跨度/危险层高/悬空面积）、
  三态按钮「跟随全局 / 强制开 / 强制关」。
- 落库字段：`object_selection[i].support = auto|on|off`（`PUT /api/jobs/{id}/objects` 白名单）。
- 写进 3MF：`Metadata/model_settings.config` 的 object 节点下
  `<metadata key="enable_support" value="1|0"/>`。实测 Orca 认 object 级覆盖：
  全局 0 + 单件 1 → 只有那件长支撑（197 条 `FEATURE: Support`）；全局 1 + 单件 0 → 该件没有。
- **单件"强制开"会同时把该件的 support_threshold_angle 放到 60**：30° 时 Orca 认为
  小孔自己能桥接，网孔筒实测 0 条支撑；60° 才有 327 条（耗时 1h11m → 1h42m，料 25.8 → 35.6g）。
  用户若在高级参数里显式设了角度，则尊重用户。
- 侧吹风扇、桥接速度是整机参数，只能全局，不能按件。

### 3D 预览
- 手势：单指旋转、双指拖动平移 + 双指缩放、滚轮缩放、右键或 Shift+拖动平移、双击复位。
- 视角按钮：俯视 / 前视 / 侧视 / 仰视（相机降到床面以下，专看底部悬空）/ 复位。
- 点下方尺寸行可直接飞过去聚焦那一件。
- **悬空红点**：`GET /api/jobs/{id}/overhang` 逐件跑几何分析，把真悬空面质心以世界坐标返回，
  前端画成红点（关深度测试，任何角度都看得见）。结果缓存在 job 里，第二次秒开。

### 评级判据补了"薄拱桥"档
- 新增 `SPAN_SOFT=10mm`、`Z_SOFT=8mm`：跨度 ≥10mm 且悬空高度 ≥8mm，即使面积只有 80~250mm²
  也判 `warn + tip=bridge`，提示"关侧吹 + 桥接降速 35"，而不是开支撑。
- 校准案例：铲刀把手（45×95×12.7，悬空跨度 12mm、危险层 9mm、面积 81mm²）原来是 ok，
  现在是 warn-bridge，与 11 件盘实拍崩盘位置一致。
- `tip=support` 的才是"该开支撑"；`tip=bridge` 的是"支撑没处落脚，靠降速关风"。

### 缓存
- 库评级缓存带 `SUPPORT_VER`，算法改动后旧缓存自动失效重算。


### UI 收敛：建议下沉到每件（同日，替代上面的三态说明）

- 删掉了横跨整个选件面板的"开树状支撑 / 关侧吹+桥接35"提示条，太占地方也点不准。
- **侧吹风扇**做成页面顶部的总开关（勾=开，默认勾），写 `auxiliary_fan`；
  高级参数里不再重复这一项。整盘生效，不能按件。
- 桥接降速、全局支撑两个下拉退出界面（值留空走预设），薄拱的提醒只保留每件下面那行文字。
- **每件行内一个「支撑」勾选框 + 一行结论**：
  - `悬空 48mm，建议勾上`（红，必须有支撑）
  - `薄拱 12mm，勾了容易崩边，可不勾`（黄，支撑没处落脚）
  - `不用支撑`（灰）
  - `已开支撑（约多耗 40% 时间）`（绿，手勾后）
  缩略图右下角小圆点同步：绿=手开、红=必须、黄=临界、无=不用。
- 勾 = 该件强制开（enable_support=1 + tree + 角度 60）；不勾 = 该件显式关（enable_support=0）。
  弹层里也只剩两态按钮「不用支撑 / 要支撑」。
- 后端 `_ensure_selection` 默认 support 由 `auto` 改成 `off`：没勾的件一律显式关，
  不再依赖全局开关，避免"以为没勾其实全局开着"。


### 选件弹层改成能转的 3D（同日）

- 原来弹层里那张是服务端用 trimesh 渲染的静态 PNG，当然不会转。
- 新增 `GET /api/jobs/{id}/object-mesh?model=&name=&tris=`：从原始 3MF 里抽出单件网格，
  以「底面中心为原点」的局部坐标、顶点法线平均、二次误差简化到 12000 面，base64 打包；
  结果缓存在 `data/jobs/<id>/meshes/<name>_<tris>.json`，第二次打开是读缓存。
- 弹层里换成独立的 mini WebGL 窗（前端 `MV`，和 step3 的 `V3` 互不影响）：
  单指拖动旋转、双指捏合缩放、滚轮缩放，深度测试 + 双面朗伯光照（背面自动翻法线）。
- 不依赖摆盘 —— 选件阶段就能转着看。拿不到网格（例如 obj 没有三角面）会退回 512 静态缩略图。


### 评级补"小脚大悬挑"判据 + 切片后回报支撑条数（2026-12-18）

**为什么补**：铲刀把手（45x95x12.7）贴床只有 193mm2（16.6x11.7 的小块），
占 xy 包围 4275mm2 的 4.5%，原来被判成"薄拱桥，可不勾"。用户实拍崩盘位置正好是它。
旧判据只看悬空跨度/面积，漏了"脚太小压不住整件"。

**新判据（tip=bed）**：贴床面积（法线朝下且贴着 zmin 的面）/ xy 包围面积 < 15%，
且 bed < 500mm2、xy 面积 >= 1500mm2、悬空跨度 >= 8mm、悬空面积 >= 60mm2
→ `need` + `tip=bed`，label "必须开支撑：底面太小"。
返回里多带 `bed_mm2` / `foot_ratio`，前端文案直接写"底面仅 193mm2（占 5%），必须勾 + 开 raft"。
`SUPPORT_VER` 提到 4，旧缓存自动重算。

**实测校准**：这件 object_3 判定 need/bed；object_5（bed 641mm2、foot 0.579）仍 ok；
网孔筒 bed 1618mm2 / foot 0.551 仍是 need/support；196a48b2d6、f36c61f25a 全部 ok，无误报。

**切片后回报支撑**：`_count_supports()` 解析 `Metadata/plate_1.gcode` 里的
`; FEATURE: Support` / `; FEATURE: Support interface`，写进 `job.slice.support`
`{lines, interface, wanted, checked_at}`。结果面板显示"支撑 77 条（界面 31 条）"；
`wanted=true` 但 `lines=0` 时红字提示"勾了支撑但这盘一条都没长出来，文件照常可以上传"——

**只提示，不阻断**，用户仍可照常上传打印。
实测这件勾支撑切片：37 分钟 / 13.04g / 77 条 Support + 31 条 interface。


## 版本管理（git）

仓库已初始化：主分支 `main`，首次提交 `578b126`（43 个文件，仓库本体 3.18 MB）。

### 入库的内容
- `app/`：后端（上传解析、摆盘、支撑评级、切片、FTPS 上传）
- `web/`：H5 四步流程、单件 3D 小窗
- `profiles/`：Orca 预设（机器 P1S、PLA 基本耗材、0.20 工艺、`presets.yaml`）
- `models/`：三个 orca cat 示例件，自测用
- `scripts/`：启动、防火墙、开机自启、验证脚本
- `docs/`：搭建方案、设计笔记，以及 `docs/screens/` 下的手机页面截图
- 根目录：`config.yaml`、`requirements.txt`、`README.md`、`.env.example`、`.gitignore`

### 刻意不入库（`.gitignore` 里）
| 路径 | 原因 | 体积 |
| --- | --- | --- |
| `runtime/` | 自带的 Python 3.12 运行环境，2 万个文件 | 762 MB |
| `data/` | 任务产物（merged.3mf / gcode / 缩略图）、模型库原件、makerworld 浏览器缓存 | 217 MB |
| `logs/` | 运行日志 | — |
| `.env` | 打印机访问码、makerworld token | — |
| `*.bak*` | 开发时手改前的备份 | — |

`data/library/` 里的模型原件是用户的真实件，很重要但体积大、且是二进制，
建议单独用网盘/U 盘备份，不要塞进 git。

### 换机器或重装后怎么恢复
1. `git clone` 这个仓库
2. 准备 Python：把旧的 `runtime\python312` 整个复制过来，或用系统 Python 3.12
   执行 `pip install -r requirements.txt`
3. `copy .env.example .env`，填 `PRINTER_ACCESS_CODE`、`APP_TOKEN`（不填就只切不传）
4. `data/` 按需从旧机搬：`jobs/` 可以丢，`library/` 是模型库原件必须搬
5. `powershell -File scripts\start.ps1` 起服务，浏览器开 `http://127.0.0.1:8848`

### 日常提交
```powershell
cd E:\one-plate
git status                 # 先看一眼，确认 data/ 没被 add 进来
git add -A
git commit -m "feat: 说明这次改了什么"
```
