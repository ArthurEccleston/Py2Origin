# AGENT_INSTALL.md — Py2Origin 全自动安装说明（给另一台电脑的 AI Agent）

> **如果你是接收本仓库 / 压缩包的 AI Agent，请严格按以下 5 步完成全自动安装与验收。**
> 整个包零第三方 MCP 依赖、零硬编码路径，已内置 11 套国际顶刊 `.otpu` 模板（Science / Nature / ACS / Wiley / Elsevier / PPT）与跨版本 `doctor` / Origin 2025b 切换入口。

---

## Step 1：将压缩包解压到固定永久目录

不要放在 `Downloads` 或临时目录里。推荐放到：
- `C:\Users\<当前用户名>\Tools\Py2Origin`
- 或 `D:\Tools\Py2Origin`

确认目录内存在 `install.py`、`origin_kit/`、`templates/index.json`、`examples/`。

---

## Step 2：运行一条命令完成全自动安装

在解压后的 `Py2Origin` 根目录执行：

```powershell
python install.py --auto-setup
```

该命令会自动完成以下全部动作：
1. 自动探测本机已装齐 `originpro pywin32 pillow matplotlib numpy` 的 Python；如果没找到，自动在 `Py2Origin\.venv` 创建独立虚拟环境并 `pip install` 全部依赖；
2. 生成快捷命令 `origin_kit.cmd` 与 `run_mcp.cmd`（以及 `config.local.json`）；
3. 将统一的 `origin-figures` Skill 安装到 `~/.agents/skills/origin-figures/SKILL.md` 和 `~/.claude/skills/origin-figures/SKILL.md`（若检测到 `~/.codex` 或 `~/.cursor` 目录也会同步安装）；
4. 自检零依赖 MCP stdio 服务握手（**11 个工具**）；
5. 运行离线单元测试（`tests/test_latex.py` 与 `tests/test_v12_styles_and_versions.py`）；
6. 输出本机 **Origin 跨版本体检 `doctor` 报告**与 `mcp_config_snippet.json`。

> 说明：包内已预置 11 套 `.otpu` 模板，通常**不需要**加 `--build-templates`。仅当模板在本机 Origin 版本上需要重新生成时再运行 `python install.py --build-templates`。

---

## Step 3：核对目标电脑的 Origin 版本（含 Origin 2025b / 多版本机）

根据 Step 2 输出的 `doctor` 报告判断：

- **只有一个 Origin 且 `Active Target ... found=True`**：直接运行实时探活：
  ```powershell
  .\origin_kit.cmd doctor --probe-com
  ```
- **装有多套 Origin 或需要指定 Origin 2025b**：
  ```powershell
  # 切换到 Origin 2025b
  .\origin_kit.cmd target --version 2025b

  # 若 doctor 未自动找到，显式绑定 Origin64.exe 路径
  .\origin_kit.cmd target --version 2025b --exe "C:\Program Files\OriginLab\Origin2025b\Origin64.exe"

  # 探活确认 org_ver() 与 exe_dir 完全匹配
  .\origin_kit.cmd doctor --probe-com
  ```
- **需要切回自动跟随系统默认 COM**：
  ```powershell
  .\origin_kit.cmd target --version auto
  ```

> ⚠️ **防串台规则**：如果目标电脑正在运行旧版 Origin 而目标设为了 `2025b`，工具会明确拒绝强杀用户进程和静默串台。提示用户手动关闭另一版本后重试即可。

---

## Step 4：挂载 MCP Server（可选，推荐）

即使不挂载 MCP，Agent 也已经可以通过已安装的全局 `origin-figures` Skill + `origin_kit.cmd` 稳定操作 Origin。若客户端支持 MCP：

- **Claude Code CLI**：
  ```powershell
  claude mcp add py2origin -- "<解压根目录>\run_mcp.cmd"
  ```
- **Antigravity / Cursor / Codex**：
  打开 Step 2 生成的 `mcp_config_snippet.json`，把里面的 `"py2origin"` 条目合并进客户端的 `mcpServers` 配置即可。

---

## Step 5：30 秒冒烟出图验收

运行以下命令测试端到端渲染与校验（会拉起或附着常驻 Origin）：

```powershell
.\origin_kit.cmd from-spec examples\demo_spec_xrd.json -o outputs\install_verify.opju --style nature --preset 1col --dpi 300
```

验收标准：
- 命令返回退出码 `0` 且 JSON 输出 `"passed": true`；
- 生成 `outputs\install_verify.opju` 与 `outputs\install_verify.png`（请打开图片目视确认无裁切、无乱码）；
- 全部完成后，向用户汇报：安装路径、`doctor` 识别到的 Origin 版本、已挂载的 11 个 MCP 工具 / Skill 路径，以及常用换刊命令（`science | nature | acs | wiley | elsevier | ppt`）。

---

## 常见问题速查

| 现象 | 处理方法 |
|---|---|
| `python` 不是内部或外部命令 | 先安装 Python 3.10–3.13（勾选 `Add Python to PATH`），或改用 `py -3 install.py --auto-setup` |
| `pip` 下载慢或公司内网 | 先在目标 venv 手动配置镜像源安装 `originpro pywin32 pillow matplotlib numpy`，再运行 `python install.py --python <venv\Scripts\python.exe>` |
| `doctor` 显示 `Origin 2025b NOT INSTALLED / UNBOUND` | 使用 `.\origin_kit.cmd target --version 2025b --exe "<真实路径>\Origin64.exe"` 显式绑定，或改回 `--version auto` |
| `Version conflict: target is ... but running instance is ...` | 手动关闭另一版本的 Origin 窗口，绝不要强杀用户未保存的 Origin 进程 |
| COM 连接超时或弹出权限对话框 | 确认 Origin 自身可以正常手动启动且未处于激活向导/模态弹窗状态 |
