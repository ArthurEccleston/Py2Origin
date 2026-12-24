<p align="center">
  <img src="assets/cover.png" alt="Py2Origin — 1:1 Matplotlib to Origin Compiler" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/ArthurEccleston/Py2Origin/releases/tag/v1.2.1"><img src="https://img.shields.io/badge/release-v1.2.1-38BDF8?style=flat-square" alt="Release v1.2.1" /></a>
  <img src="https://img.shields.io/badge/Origin-2020--2026-F97316?style=flat-square" alt="Origin 2020-2026" />
  <img src="https://img.shields.io/badge/Python-3.10+-22C55E?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/MCP-11%20Tools%20%C2%B7%20Zero--Dep-8B5CF6?style=flat-square" alt="Zero-Dep MCP" />
  <img src="https://img.shields.io/badge/Journals-Science%20%7C%20Nature%20%7C%20ACS%20%7C%20Wiley%20%7C%20Elsevier-0F172A?style=flat-square" alt="International Journals" />
</p>

# Py2Origin (v1.2.1)

> **跨电脑一键安装**：把仓库或 [GitHub Release 便携压缩包](https://github.com/ArthurEccleston/Py2Origin/releases) 发给另一台电脑的 AI Agent，让它直接阅读并执行根目录的 [`AGENT_INSTALL.md`](AGENT_INSTALL.md) 即可全自动完成环境配置、依赖安装、Skill/MCP 挂载、`doctor` 体检与冒烟验收。

**Py2Origin** 把任意 Matplotlib 画图代码或文字描述 **1:1 转成可编辑的 Origin (`.opju`) 工程 + 高清出版级图片**，内置 **5 大国际顶刊样式包（Science / Nature / ACS / Wiley / Elsevier）+ PPT**、常驻秒级会话、跨版本 `doctor` 体检与 **Origin 2025b 切换入口**，零第三方 MCP 依赖，接上任何 AI（Antigravity / Claude CLI / Cursor / Codex）即可稳定工作。

---

## 实测效果展示（Visual Showcase）

### 1. 1:1 像素级编译 + 5 维差异热力图自检
支持包络置信带（`fill_between`）、双色双 Y 轴（`twinx`）及跨层合并图例、局部放大嵌图与引线（`inset_axes`）、连续直方图 + 拟合曲线、LaTeX 公式富文本转译与图例碰撞自动避让：

![Py2Origin 1:1 Reference vs Origin vs Diff Heatmap](assets/showcase_v11_compare.png)

### 2. 国际顶刊一键换刊（同一份数据 → 4 套出版规范）
自动应用精确栏宽、边框开闭、刻度朝向、色板与子图编号位置（如 *Nature* 开放 L 框 + 朝外刻度 + 框外小写 `a–d`，*Elsevier* 四面朝内主次刻度）：

![Py2Origin International Journal Showcase](assets/showcase_journals.png)

---

## 获取方式

```powershell
# 方式 1：从 GitHub 克隆
git clone https://github.com/ArthurEccleston/Py2Origin.git
cd Py2Origin
python install.py --auto-setup

# 方式 2：从 Releases 下载 Py2Origin-v1.2.1-portable.zip 解压后交给 AI Agent
```

---

## 快速安装（手动或交给 Agent 只需这 1 步）

环境要求：Windows + Origin 2020–2026（已在本机 OriginPro 2023 与双版本 Origin 2024 笔记上实测对齐）+ 已安装 `originpro pywin32 pillow matplotlib numpy` 的 Python 环境。

```powershell
python install.py --build-templates
```

安装脚本会自动完成：
1. 探测并校验本机可用 Python 环境，生成快捷命令 `origin_kit.cmd` 与 `run_mcp.cmd`（保留已有 `origin_target` 设置）；
2. 在本机 Origin 中生成 11 套原生 `.otpu` 模板（`science_1col/compact/1x2/2x2`、`nature_1col/1x2/2x2`、`acs_1col`、`wiley_1col`、`elsevier_1col`、`ppt_1col`）；
3. 将统一技能文件安装到 `~/.agents/skills/origin-figures/SKILL.md`（Antigravity）和 `~/.claude/skills/origin-figures/SKILL.md`（Claude CLI）；
4. 自检 MCP 服务握手（11 个工具），并生成 `mcp_config_snippet.json`。

---

## 核心能力与常用命令

### 1. 1:1 复刻或一键换国际顶刊（`from-mpl`）
```powershell
# 1:1 忠实复刻
.\origin_kit.cmd from-mpl examples\demo_science_2x2_mpl.py -o outputs\Fig2.opju --mode exact --dpi 600

# 一键换刊：science | nature | acs | wiley | elsevier | ppt（加 --recolor 套用期刊色板）
.\origin_kit.cmd from-mpl examples\demo_science_2x2_mpl.py -o outputs\Fig2_nature.opju --mode nature --preset 2x2 --recolor --dpi 600
.\origin_kit.cmd from-mpl examples\demo_science_2x2_mpl.py -o outputs\Fig2_acs.opju --mode acs --preset 2x2 --recolor --dpi 600
.\origin_kit.cmd from-mpl examples\demo_science_2x2_mpl.py -o outputs\Fig2_wiley.opju --mode wiley --preset 2x2 --recolor --dpi 600
.\origin_kit.cmd from-mpl examples\demo_science_2x2_mpl.py -o outputs\Fig2_elsevier.opju --mode elsevier --preset 2x2 --recolor --dpi 600

# 查看全部国际顶刊预设参数
.\origin_kit.cmd styles
```

### 2. 声明式规范出图（`from-spec`）
```powershell
.\origin_kit.cmd from-spec examples\demo_spec_xrd.json -o outputs\XRD.opju --style nature --preset 1col --dpi 600
```

### 3. 跨版本体检 `doctor` 与 Origin 2025b 切换入口 `target`
```powershell
# 检查 Python 依赖、COM 32/64 位注册表、全部已安装 Origin、多版本冲突与模板状态
.\origin_kit.cmd doctor --probe-com

# 查看/切换目标版本（如 Origin 2025b）
.\origin_kit.cmd target --show
.\origin_kit.cmd target --version 2025b
.\origin_kit.cmd target --version 2025b --exe "C:\Program Files\OriginLab\Origin2025b\Origin64.exe"
.\origin_kit.cmd target --version auto

# 单次命令覆盖版本
.\origin_kit.cmd from-mpl plot.py -o out.opju --origin-version 2025b
```

### 4. 示范学习与个人习惯记忆
```powershell
.\origin_kit.cmd snapshot -o before.json
# 在 Origin GUI 手动调整样式后：
.\origin_kit.cmd diff before.json --learn "我的新习惯"
.\origin_kit.cmd habits --add-rule "应力应变曲线主样品统一用 #CB0505，线宽 1.0 pt"
```

---

## 接入任意新 AI（MCP Server 配置，11 个工具）

本工具自带**零外部依赖**的标准 MCP `stdio` 服务，新增 `origin_doctor` 与 `origin_target` 工具：
- **Claude CLI 一键挂载**：
  ```powershell
  claude mcp add py2origin -- "C:\path\to\Py2Origin\run_mcp.cmd"
  ```
- **Antigravity / Cursor**：将 `install.py` 生成的 `mcp_config_snippet.json` 条目加入 `mcpServers` 配置即可。
