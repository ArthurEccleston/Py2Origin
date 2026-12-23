---
name: origin-figures
description: 用 Origin 生成与 Matplotlib 代码或文字描述 1:1 一致的可编辑 .opju 工程 + 高清 PNG，内置 Science/Nature/ACS/Wiley/Elsevier 国际顶刊与 PPT 汇报模板库、常驻秒级会话、跨版本 doctor 体检与 Origin 2025b 切换入口。当用户要求"用 Origin 画图/把这段 Python 画图代码转成 Origin/生成可编辑 opju/按 Science 或 Nature 风格出图/切换 Origin 2025b/体检 Origin 环境"时使用。
---

# Py2Origin（1:1 Matplotlib→Origin 编译器 + 国际顶刊包 + 跨版本 Doctor & 2025b 切换）

目标产物永远成对交付：**可双击编辑的 `.opju` 工程 + 同名高清 `.png`（若有参考图则附带 `*_compare.png` 三联诊断热力图）**。

## 本机环境与工具包位置

- **工具包根目录**：`{{KIT_ROOT}}`
- **Python 解释器**：`{{PYTHON_EXE}}`
- **快捷入口**：`{{KIT_ROOT}}\origin_kit.cmd`（命令行） / `{{KIT_ROOT}}\run_mcp.cmd`（零依赖标准 MCP 服务，11 个工具）
- **持久化习惯与国际顶刊预设库**：`{{KIT_ROOT}}\origin_kit\habits.json`
- **原生 Origin 模板库（`.otpu`）**：`{{KIT_ROOT}}\templates\`（11 套：Science / Nature / ACS / Wiley / Elsevier / PPT）

---

## 国际顶刊样式包（一键换刊，不含本土/中文预设）

| Style | 适用期刊 | 栏宽预设 | 框型与刻度 | 子图编号规范 | 字号（题/刻度/图例 pt） |
|---|---|---|---|---|---|
| `science` | *Science* | `1col`, `compact`, `1x2`, `1x3`, `2x2` | 四面 0.6 pt 细框，朝内主次刻度 | 框内左上大写粗体 `A/B` | 7.5 / 7.0 / 6.5 |
| `nature` | *Nature* / *Nat. Mater.* / *Nat. Commun.* | `1col` (89 mm), `1.5col` (120 mm), `1x2`/`2x2` (183 mm) | **开放 L 框** 0.5 pt，**朝外**刻度 | **框外**左上小写粗体 `a/b` | 7.0 / 6.0 / 6.0 |
| `acs` | *JACS* / *Nano Lett.* / *ACS Nano* | `1col` (82.5 mm), `1x2`/`2x2` (177.8 mm) | 四面 0.75 pt 框，朝内主次刻度 | 框内左上小写粗体 `(a)/(b)` | 8.0 / 7.0 / 6.5 |
| `wiley` | *Adv. Mater.* / *Adv. Funct. Mater.* / *Angew.* | `1col` (85 mm), `1x2`/`2x2` (175 mm) | 四面 0.75 pt 框，朝内主次刻度 | **框外**左上小写粗体 `(a)/(b)` | 8.0 / 7.0 / 6.5 |
| `elsevier` | *Acta Mater.* / *Scr. Mater.* / *Mater. Today* | `1col` (90 mm), `1.5col` (140 mm), `1x2`/`2x2` (190 mm) | 四面 0.65 pt 框，**四面朝内**刻度 | 框内左上小写粗体 `(a)/(b)` | 8.0 / 7.0 / 6.5 |
| `ppt` | 学术汇报 PPT | `1col` (4.61×3.96 in) | 四面 1.0 pt 框，朝内刻度 | 框内左上大写粗体 `A/B` | 16.0 / 13.5 / 11.0 |

---

## 标准工作流

### 工作流 1：Matplotlib 代码 → 1:1 `.opju` 或一键换国际顶刊 → `from-mpl`

```powershell
# 1:1 忠实复刻
"{{KIT_ROOT}}\origin_kit.cmd" from-mpl path\to\plot.py -o path\to\Fig1.opju --mode exact --dpi 600

# 一键切换为 Nature / ACS / Wiley / Elsevier（可加 --recolor 套用期刊色板）
"{{KIT_ROOT}}\origin_kit.cmd" from-mpl path\to\plot.py -o path\to\Fig1_nature.opju --mode nature --preset auto --recolor --dpi 600
```

- **高阶图型支持**：`fill_between` 包络带、`twinx()` 双色双 Y 轴与跨层合并图例、`inset_axes` + `indicate_inset_zoom` 嵌套放大、`hist` 连续直方图 + 拟合曲线、`$` LaTeX 数学公式富文本转译、图例智能避让与边缘切边自愈。
- **验收铁律**：命令执行后必须打开并目视检查生成的 `*_compare.png`（或成品 PNG），确认无裁切、无重叠、线与符号无缝连接后再交付！

### 工作流 2：文字描述 / JSON 规范 → `from-spec`

```powershell
"{{KIT_ROOT}}\origin_kit.cmd" from-spec spec.json -o path\to\Fig1.opju --style nature --preset 1col --dpi 600
```

### 工作流 3：跨版本体检 `doctor` 与 Origin 2025b 切换入口 `target`

```powershell
# 全面体检（Python 依赖、COM 32/64 位注册表、全部已安装 Origin、多版本冲突、模板完整性）
"{{KIT_ROOT}}\origin_kit.cmd" doctor --probe-com

# 查看当前目标版本
"{{KIT_ROOT}}\origin_kit.cmd" target --show

# 切换到 Origin 2025b（若装在自定义路径，可一并绑定 --exe）
"{{KIT_ROOT}}\origin_kit.cmd" target --version 2025b
"{{KIT_ROOT}}\origin_kit.cmd" target --version 2025b --exe "C:\Program Files\OriginLab\Origin2025b\Origin64.exe"

# 单次命令临时覆盖版本 / 切回自动跟随 COM 默认
"{{KIT_ROOT}}\origin_kit.cmd" from-mpl plot.py -o out.opju --origin-version 2025b
"{{KIT_ROOT}}\origin_kit.cmd" target --version auto
```

当检测到“目标选了 2025b，但正在运行 2023”时，引擎**拒绝强杀用户进程或静默串台**，会立即抛出明确的版本冲突提示。

### 工作流 4：示范学习与习惯沉淀
1. `"{{KIT_ROOT}}\origin_kit.cmd" snapshot -o before.json`
2. 在 Origin GUI 手动微调
3. `"{{KIT_ROOT}}\origin_kit.cmd" diff before.json --learn "我的新习惯"`
4. 或 `"{{KIT_ROOT}}\origin_kit.cmd" habits --add-rule "规则描述"`

---

## 引擎底层核心铁律（排障必读）
1. **真实物理字号锁定**：`layer.fixed=1; layer.factor=1;` + `1000/576` 点缩放系数。
2. **线点零间隙**：`system.symbol.lineGap=0;` 消除 Origin 2023 默认 30% 白缝。
3. **常驻单实例 + 弹窗看门狗**：`ModalWatchdog` 自动关闭阻塞 `#32770` 弹窗。
4. **禁止 `layer.x2.showLabels=0` / `layer.x2.majorTicks=0`**：对侧轴去刻度只写 `layer.x2.ticks=0;`。
5. **柱状图与误差棒**：`ws.cols_axis('XYE')` + 逗号列举 `plotxy iy:=[Book]Sheet!(1,2,3) plot:=203;`。
6. **单一 `set <plot> -flag`**：严禁合并多个 `-flag`；空心符号用 `-kf 3`。
7. **多版本安全连接**：显式目标版本必须“先确认/启动目标 `Origin64.exe`，再 `op.attach()`，再校验 `op.org_ver()`”，严禁在 `attach()` 前触发惰性 `OriginExt.Application()`。
