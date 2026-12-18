/* one-plate i18n：中文原文作 key，运行时整页替换；默认中文。 */
(function () {
  "use strict";

  const EN = {
    // ---------- 页面结构 ----------
    "one-plate · 一盘搞定": "one-plate · One plate, done",
    "官网下好的 3MF 传上来 → 选件 → 摆盘 → 推到 SD 卡": "Upload your 3MF → pick objects → arrange → push to the SD card",
    "服务…": "Service…",
    "打印机…": "Printer…",
    "服务在线": "Service online",
    "服务离线": "Service offline",
    "打印机可达": "Printer reachable",
    "打印机离线": "Printer offline",
    "选择 3MF / STL 文件": "Choose 3MF / STL files",
    "官网下的 .3mf，或 .stl / .obj，可一次选多个": ".3mf from MakerWorld, or .stl / .obj — multiple files allowed",
    "打印预设": "Preset",
    "确认上传": "Upload",
    "模型库": "Library",
    "打印": "Print",
    "历史记录": "History",
    "多色（每件选 AMS 槽）": "Multi-color (pick AMS slot per object)",
    "侧吹风扇": "Aux fan",
    "不勾多色=单色，Handy 里选槽；打密集孔、网孔、细筋时建议取消侧吹（风会把细丝吹断）":
      "Without multi-color everything prints in one color (choose the slot in Handy). For dense holes, mesh or thin ribs, turn the aux fan off — airflow snaps thin strands.",
    "② 选择要打印的对象": "② Choose objects to print",
    "高级参数 / AMS 颜色（可选）": "Advanced / AMS color (optional)",
    "层高 (mm)": "Layer height (mm)",
    "默认 0.20": "Default 0.20",
    "填充密度": "Infill",
    "默认 15%": "Default 15%",
    "墙数": "Walls",
    "默认 2": "Default 2",
    "顶壳层数": "Top layers",
    "默认 5": "Default 5",
    "支撑类型": "Support type",
    "跟随预设": "Follow preset",
    "树状（省料好拆）": "Tree (less material, easy to peel)",
    "普通（接触面全）": "Normal (full contact)",
    "raft 层": "Raft layers",
    "默认 无": "Default: none",
    "1 层": "1 layer",
    "颜色只是告诉切片器每件用哪个 AMS 槽；AMS 里实际装的料要和这里一致。":
      "Color only tells the slicer which AMS slot to use; the spool actually loaded there must match.",
    "生成摆盘预览": "Generate plate preview",
    "← 返回上传": "← Back to upload",
    "③ 摆盘预览": "③ Plate preview",
    "3D 视图": "3D view",
    "俯视图": "Top view",
    "俯视": "Top",
    "前视": "Front",
    "侧视": "Side",
    "仰视": "Bottom",
    "复位": "Reset",
    "拖拽旋转 · 双指缩放 · 地面每格 10 mm": "Drag to rotate · pinch to zoom · grid = 10 mm",
    "重新选择": "Reselect",
    "导出到打印机": "Send to printer",
    "④ 导出进度": "④ Export progress",
    "← 返回预览": "← Back to preview",
    "再传一批": "New batch",

    // ---------- 状态 / 进度 ----------
    "排版中…": "Arranging…",
    "切片中…": "Slicing…",
    "上传中…": "Uploading…",
    "完成": "Done",
    "失败": "Failed",
    "准备切片…": "Preparing slice…",
    "正在读取 3MF…": "Reading 3MF…",
    "读取中…": "Reading…",
    "生成 3D 模型…": "Building 3D scene…",
    "3D 预览不可用": "3D preview unavailable",

    // ---------- 列表 / 库 / 历史 ----------
    "还没有历史记录": "No history yet",
    "还没有上传过模型": "No models uploaded yet",
    "打开 Handy": "Open Handy",
    "看结果": "View result",
    "取消": "Cancel",
    "删除": "Delete",
    "再来一单": "Reuse job",
    "对象": "Object",
    "机型": "Machine",
    "设备": "Devices",
    "打印机设备": "Printers",
    "扫描局域网打印机": "Scan LAN for printers",
    "扫描中…": "Scanning…",
    "关闭": "Close",
    "保存设备": "Save device",
    "在线": "Online",
    "离线": "Offline",
    "缺访问码": "No access code",
    "已配访问码": "Access code set",
    "还没有设备": "No devices yet",
    "新设备": "New device",
    "已在列表里": "Already listed",
    "用它": "Use it",
    "这个网段没扫到拓竹设备": "No Bambu printers found on this subnet",
    "名称（可空，比如 书房 P1S）": "Name (optional, e.g. Study P1S)",
    "IP，比如 192.168.1.100": "IP, e.g. 192.168.1.100",
    "访问码（8 位，可空）": "Access code (8 chars, optional)",
    "先填 IP": "Enter the IP first",
    "机型代号": "Model code",
    "材料": "Material",
    "质量": "Quality",
    "板型": "Build plate",
    "纹理 PEI": "Textured PEI",
    "光滑 PEI": "Smooth PEI",
    "这件要不要支撑": "Support for this object?",
    "拖动旋转 · 双指或滚轮缩放": "Drag to rotate · pinch or scroll to zoom",

    // ---------- 结果字段 ----------
    "打印时间": "Print time",
    "耗材": "Filament",
    "SD 卡文件": "SD file",
    "状态": "Status",
    "支撑": "Support",
    "界面": "interface",
    "尺寸": "Size",
    "体积": "Volume",
    "占用率": "Bed usage",
    "盘面": "Plate",

    // ---------- 支撑评级 ----------
    "不用支撑": "No support needed",
    "要支撑": "Support",
    "已开支撑": "Support on",
    "必须开支撑": "Support required",
    "底面太小，必须支撑": "Contact area too small — support required",
    "临界：支撑没处落脚": "Borderline: nowhere for support to stand",
    "几何上看不出需要支撑的朝下平面。": "No downward faces that clearly need support.",
    "薄壁拱桥：支撑要从薄边上搭，容易崩边留疤。更稳的是关侧吹 + 桥接降速到 35。":
      "Thin bridge: support would stand on a thin edge and may leave scars. Safer: aux fan off + bridge speed 35.",
    "面积偏大但还能勉强跨，建议开支撑；也可以只降速试一盘。":
      "Span is large but might bridge; support recommended — or try one plate at lower speed.",
    "这件是大面积悬空，开支撑能兜住；代价是这盘多约 50% 时间和料。":
      "Large overhang area — support will hold it up, at roughly +50% time and material.",
    "这个文件还没评级（非模型库来源的上传不参与评级）。":
      "No grading for this file (only library models are graded).",
    "勾了支撑，但这盘一条都没长出来；文件照常可以上传。":
      "Support was enabled but the slice produced none. You can still upload the file.",
    "勾了支撑，但这盘一条都没长出来。": "Support was enabled but none was generated.",
    "多半是悬空面角度在阈值内、或者正下方被自己的结构挡住。文件照常可以上传，只是别指望它兜住。":
      "Likely the overhang is inside the angle threshold, or shadowed by the part itself. Upload still works — just don't count on support here.",
    "勾上「要支撑」会把这一件单独写成强制开、角度放宽到 60°":
      "Enabling support writes a per-object override, angle loosened to 60°",

    // ---------- 提示类 ----------
    "拖拽旋转 · 双指拖动平移 · 双指缩放 · 右键/Shift 拖动也平移 · 红点=悬空位置":
      "Drag to rotate · two-finger pan · pinch to zoom · right-drag/Shift also pans · red dots = overhang",
    "盘面 256×256 mm，3D 地面每格 10 mm；尺寸单位 mm，顺序为 宽×深×高。点一行可以飞过去看这件。":
      "Plate 256×256 mm, grid 10 mm. Sizes in mm as W×D×H. Tap a row to fly to that object.",
    "颜色只是告诉切片器每件用哪个 AMS 槽；AMS 里实际装的料要和这里一致。":
      "Color only tells the slicer which AMS slot to use; the spool actually loaded there must match.",

    // ---------- 后端常见消息 ----------
    "没有 merged.3mf，先执行摆盘": "No merged.3mf — arrange the plate first",
    "任务不存在": "Job not found",
    "先选中模型": "Select a model first",
    "一次最多选 8 个模型文件": "Up to 8 model files per job",
    "当前状态不能发送": "Not in a sendable state",
    "访问码为空": "Access code is empty",
    "连接被拒绝，检查打印机是否开机、IP 是否变化": "Connection refused — check the printer is on and its IP",
    "上传后列表里找不到该文件": "File not found on the SD card after upload",
    "上传失败": "Upload failed",
    "摆盘失败": "Arrange failed",
    "切片失败": "Slice failed",
    "删除失败": "Delete failed",
    "读取失败": "Read failed",
    "保存失败": "Save failed",
  };

  // 带变量的句子：先跑规则，再查整句字典
  const RULES = [
    [/^打印机可达 · (.+)$/,
      m => `Printer reachable · ${m[1]}`],
    [/^打印机离线 · (.+)$/,
      m => `Printer offline · ${m[1]}`],
    [/^悬空 (\d+)mm，建议勾上$/,
      m => `Overhang ${m[1]} mm — recommended`],
    [/^薄拱 (\d+)mm，勾了容易崩边，可不勾$/,
      m => `Thin bridge ${m[1]} mm — may scar the edge; optional`],
    [/^底面仅 (\d+)mm²（占 (\d+)%），必须勾 \+ 开 raft$/,
      m => `Contact only ${m[1]} mm² (${m[2]}%) — enable support + raft`],
    [/^已开支撑（约多耗 40% 时间）$/,
      () => "Support on (~40% more time)"],
    [/^共 (\d+) 件$/,
      m => `${m[1]} items`],
    [/^已选 (\d+) 个模型文件$/,
      m => `${m[1]} files selected`],
    [/^打印（(\d+) 个文件）$/,
      m => `Print (${m[1]} files)`],
    [/^(\d+) 条（界面 (\d+) 条）$/,
      m => `${m[1]} lines (${m[2]} interface)`],
    [/^(\d+) 条$/,
      m => `${m[1]} lines`],
    [/^已开支撑 · 角度 60°( · 悬空跨度 (\d+))?$/,
      m => `Support on · 60°${m[2] ? " · span " + m[2] : ""}`],
    [/^已开支撑 · 角度 60°$/,
      () => "Support on · 60°"],
    [/^红点=悬空（(\d+) 件有红点）$/,
      m => `Red dots = overhang (${m[1]} parts)`],
    [/^已忽略 (\d+) 个不支持的文件，只认 \.3mf \/ \.stl \/ \.obj$/,
      m => `Skipped ${m[1]} unsupported files; only .3mf / .stl / .obj`],
    [/^删除模型「(.+)」？/,
      m => `Delete model "${m[1]}"?`],
    [/^已上传 (\d+) 字节，大小校验一致$/,
      m => `Uploaded ${m[1]} bytes, size verified`],
    [/^已上传（通过 LIST 确认存在）$/,
      () => "Uploaded (confirmed via LIST)"],
    [/^大小不一致：本地 (\d+)，远端 (\d+)$/,
      m => `Size mismatch: local ${m[1]}, remote ${m[2]}`],
    [/^底面贴床 (\d+) mm²/,
      m => `Bed contact ${m[1]} mm²`],
    [/^占用 (\d+)%/,
      m => `Usage ${m[1]}%`],
    [/^(\d+) 件 \/ 占用 (\d+)%/,
      m => `${m[1]} items / ${m[2]}% used`],
  ];

  // 拼接句的兜底短语（按长度从长到短替换）
  const PHRASES = [
    ["历史记录仍会保留，但这条不能再拿来摆盘。", "History stays, but this record can no longer be reused."],
    ["拖动旋转 · 双指或滚轮缩放", "Drag to rotate · pinch or scroll to zoom"],
    ["这件要不要支撑", "Support for this object?"],
    ["再来一单", "Reuse job"],
    ["已配访问码", "Access code set"],
    ["已在列表里", "Already listed"],
    ["机型代号", "Model code"],
    ["（缺访问码）", " (no access code)"],
    ["（离线）", " (offline)"],
    ["扫描失败", "Scan failed"],
    ["多色", "Multi-color"],
    ["单色", "Single color"],
    ["精细", "Fine"],
    ["标准", "Standard"],
    ["对象", "Object"],
    ["已开支撑", "Support on"],
    ["建议勾上", "— recommended"],
    ["可不勾", "optional"],
    ["必须勾", "must enable"],
    ["悬空跨度", "span"],
    ["悬空", "Overhang"],
    ["薄拱", "Thin bridge"],
    ["底面太小", "Contact too small"],
    ["打印时间", "Print time"],
    ["打印失败", "Print failed"],
    ["上传失败", "Upload failed"],
    ["删除失败", "Delete failed"],
    ["读取失败", "Read failed"],
    ["保存失败", "Save failed"],
    ["切片失败", "Slice failed"],
    ["摆盘失败", "Arrange failed"],
    ["字节", "bytes"],
    ["大小校验一致", "size verified"],
    ["个文件", " files"],
    ["件有红点", "parts with red dots"],
    ["件", "items"],
    ["条", "lines"],
    ["界面", "interface"],
  ];

  const CJK = /[\u4e00-\u9fff]/;
  let lang = localStorage.getItem("oneplate_lang") || "zh";
  let applying = false;

  function tr(raw) {
    if (lang !== "en" || !CJK.test(raw)) return raw;
    const m = raw.match(/^(\s*)([\s\S]*?)(\s*)$/);
    const lead = m[1], body = m[2], tail = m[3];
    if (!body) return raw;
    let out = null;
    for (const [re, fn] of RULES) {
      const hit = body.match(re);
      if (hit) { out = fn(hit); break; }
    }
    if (out === null && Object.prototype.hasOwnProperty.call(EN, body)) out = EN[body];
    if (out === null) {
      // 多行/缩进的同一条文案：压平空白后再查一次字典
      const norm = body.replace(/\s+/g, " ").replace(/\s*([；，。：、])\s*/g, "$1");
      if (Object.prototype.hasOwnProperty.call(EN, norm)) out = EN[norm];
    }
    if (out === null) {
      out = body;
      for (const [zh, en] of PHRASES) {
        if (out.indexOf(zh) !== -1) out = out.split(zh).join(en);
      }
      if (!CJK.test(out)) out = out.replace(/\s{2,}/g, " ").trim();
      else out = null;
    }
    if (out === null) return raw;
    return lead + out + tail;
  }

  function walkAttrs(el) {
    for (const name of ["placeholder", "title", "aria-label", "alt"]) {
      if (!el.hasAttribute || !el.hasAttribute(name)) continue;
      const key = "__zh_" + name;
      const cur = el.getAttribute(name);
      if (el[key] === undefined || cur !== el.__enLastAttr?.[name]) {
        el[key] = cur;
      }
      const val = tr(el[key]);
      (el.__enLastAttr || (el.__enLastAttr = {}))[name] = val;
      if (cur !== val) el.setAttribute(name, val);
    }
  }

  function walk(node, deep) {
    if (node.nodeType === 3) {
      const cur = node.nodeValue;
      if (node.__zh === undefined || cur !== node.__enLast) node.__zh = cur;
      const val = tr(node.__zh);
      node.__enLast = val;
      if (cur !== val) node.nodeValue = val;
      return;
    }
    if (node.nodeType !== 1) return;
    if (node.tagName === "SCRIPT" || node.tagName === "STYLE") return;
    walkAttrs(node);
    if (deep === false && node.nodeName === "SELECT") return;
    for (let i = 0; i < node.childNodes.length; i++) walk(node.childNodes[i]);
  }

  function apply(root) {
    if (applying) return;
    applying = true;
    try { walk(root || document.body); } finally { applying = false; }
  }

  function setLang(next) {
    lang = next === "en" ? "en" : "zh";
    localStorage.setItem("oneplate_lang", lang);
    document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
    const btn = document.getElementById("langBtn");
    if (btn) btn.textContent = lang === "en" ? "中文" : "EN";
    // 切回中文：把缓存的原文写回去
    restore(document.body);
    if (lang === "en") apply(document.body);
    document.dispatchEvent(new CustomEvent("langchange", { detail: { lang } }));
  }

  function restore(node) {
    if (node.nodeType === 3) {
      if (node.__zh !== undefined && node.nodeValue !== node.__zh) node.nodeValue = node.__zh;
      return;
    }
    if (node.nodeType !== 1) return;
    if (node.tagName === "SCRIPT" || node.tagName === "STYLE") return;
    for (const name of ["placeholder", "title", "aria-label", "alt"]) {
      const key = "__zh_" + name;
      if (node[key] !== undefined) node.setAttribute(name, node[key]);
    }
    for (let i = 0; i < node.childNodes.length; i++) restore(node.childNodes[i]);
  }

  let timer = null;
  function schedule() {
    if (timer) return;
    timer = setTimeout(() => { timer = null; if (lang === "en") apply(document.body); }, 120);
  }

  function init() {
    const btn = document.getElementById("langBtn");
    if (btn) {
      btn.textContent = lang === "en" ? "中文" : "EN";
      btn.addEventListener("click", () => setLang(lang === "en" ? "zh" : "en"));
    }
    document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
    if (lang === "en") apply(document.body);
    new MutationObserver(records => {
      if (applying) return;
      for (const r of records) {
        if (r.type === "characterData" || r.type === "childList") { schedule(); return; }
      }
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
    document.addEventListener("langchange", () => {
      if (lang === "en") apply(document.body);
    });
  }

  window.I18N = {
    get lang() { return lang; },
    t: tr,
    apply,
    set: setLang,
    init,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
