"""One-click installer & self-check for Py2Origin (cross-machine & AI-agent friendly).

Usage:
    python install.py --auto-setup
    python install.py [--python C:\\path\\to\\python.exe] [--origin-version 2025b] [--origin-exe ...] [--build-templates] [--skip-tests]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent
REQUIRED_PIP_PACKAGES = ["originpro", "pywin32", "pillow", "matplotlib", "numpy"]


def check_python_has_origin(py_exe: str) -> tuple[bool, str]:
    try:
        res = subprocess.run(
            [py_exe, "-c", "import originpro, win32com.client, PIL, matplotlib, numpy; print(originpro.__file__)"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return (res.returncode == 0), (res.stdout.strip() or res.stderr.strip())
    except Exception as exc:
        return False, str(exc)


def _create_kit_venv_and_install() -> str:
    venv_dir = KIT_ROOT / ".venv"
    venv_py = venv_dir / "Scripts" / "python.exe"
    if not venv_py.is_file():
        print(f"[INFO] Creating isolated virtual environment -> {venv_dir}")
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
    print(f"[INFO] Installing dependencies into {venv_py}: {', '.join(REQUIRED_PIP_PACKAGES)}")
    subprocess.run([str(venv_py), "-m", "pip", "install", "--upgrade", "pip"], check=True)
    subprocess.run([str(venv_py), "-m", "pip", "install", "--upgrade", *REQUIRED_PIP_PACKAGES], check=True)
    ok, info = check_python_has_origin(str(venv_py))
    if not ok:
        raise SystemExit(f"[ERROR] Auto-setup installed packages, but verification failed:\n{info}")
    return str(venv_py.resolve())


def _candidate_pythons(explicit: str | None) -> list[str]:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    kit_venv_py = KIT_ROOT / ".venv" / "Scripts" / "python.exe"
    if kit_venv_py.is_file():
        candidates.append(str(kit_venv_py))
    candidates.append(sys.executable)
    which_py = shutil.which("python")
    if which_py:
        candidates.append(which_py)
    if shutil.which("py"):
        try:
            out = subprocess.run(["py", "-3", "-c", "import sys; print(sys.executable)"], capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                candidates.append(out.stdout.strip())
        except Exception:
            pass
    home = Path.home()
    for p in [
        home / ".venv" / "Scripts" / "python.exe",
        home / "Desktop" / ".claude" / "lab-data-system" / ".venv" / "Scripts" / "python.exe",
        home / "origin-bridge" / ".venv" / "Scripts" / "python.exe",
        Path(r"D:\origin-bridge\.venv\Scripts\python.exe"),
    ]:
        if p.is_file():
            candidates.append(str(p))

    deduped: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        if not c:
            continue
        key = os.path.normcase(os.path.abspath(c))
        if key not in seen and Path(c).is_file():
            seen.add(key)
            deduped.append(c)
    return deduped


def discover_python(explicit: str | None, auto_setup: bool = False) -> str:
    for cand in _candidate_pythons(explicit):
        ok, info = check_python_has_origin(cand)
        if ok:
            print(f"[OK] Verified Python with originpro + pywin32 + pillow + matplotlib + numpy: {cand}")
            print(f"     originpro -> {info}")
            return str(Path(cand).resolve())

    if auto_setup:
        if explicit:
            print(f"[WARN] Explicit Python {explicit} is missing required deps; falling back to auto-setup venv.")
        py_exe = _create_kit_venv_and_install()
        print(f"[OK] Auto-setup Python ready: {py_exe}")
        return py_exe

    raise SystemExit(
        "[ERROR] Could not find a Python environment with `originpro`, `pywin32`, `pillow`, `matplotlib`, and `numpy`.\n"
        "Re-run with automatic venv & dependency installation:\n"
        "    python install.py --auto-setup\n"
        "Or install manually:\n"
        f"    pip install {' '.join(REQUIRED_PIP_PACKAGES)}\n"
        "Then re-run: python install.py --python <path-to-that-python.exe>"
    )


def write_launchers(py_exe: str) -> None:
    mcp_cmd = KIT_ROOT / "run_mcp.cmd"
    cli_cmd = KIT_ROOT / "origin_kit.cmd"
    mcp_cmd.write_text(
        f'@echo off\r\nset PYTHONPATH={KIT_ROOT};%PYTHONPATH%\r\n"{py_exe}" -m origin_kit mcp\r\n',
        encoding="utf-8",
    )
    cli_cmd.write_text(
        f'@echo off\r\nset PYTHONPATH={KIT_ROOT};%PYTHONPATH%\r\n"{py_exe}" -m origin_kit %*\r\n',
        encoding="utf-8",
    )
    cfg_path = KIT_ROOT / "config.local.json"
    existing: dict = {}
    if cfg_path.is_file():
        try:
            existing = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    existing["python_exe"] = py_exe
    existing["kit_root"] = str(KIT_ROOT)
    cfg_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[OK] Created launcher scripts: {mcp_cmd.name}, {cli_cmd.name}")


def render_skill_md(py_exe: str) -> str:
    tpl = (KIT_ROOT / "SKILL_TEMPLATE.md").read_text(encoding="utf-8")
    return tpl.replace("{{KIT_ROOT}}", str(KIT_ROOT)).replace("{{PYTHON_EXE}}", py_exe)


def install_skills(py_exe: str) -> list[Path]:
    skill_content = render_skill_md(py_exe)
    (KIT_ROOT / "SKILL.md").write_text(skill_content, encoding="utf-8")

    home = Path.home()
    targets = [
        home / ".agents" / "skills" / "origin-figures",
        home / ".claude" / "skills" / "origin-figures",
    ]
    for opt_root in (home / ".codex", home / ".cursor"):
        if opt_root.is_dir():
            targets.append(opt_root / "skills" / "origin-figures")

    installed: list[Path] = []
    for tgt in targets:
        tgt.mkdir(parents=True, exist_ok=True)
        old_skill = tgt / "SKILL.md"
        bak_skill = tgt / "SKILL.md.bak_before_kit"
        if old_skill.is_file() and not bak_skill.is_file():
            shutil.copy2(old_skill, bak_skill)
        old_skill.write_text(skill_content, encoding="utf-8")
        installed.append(old_skill)
        print(f"[OK] Installed unified skill -> {old_skill}")
    return installed


def _kit_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(KIT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return env


def test_mcp_handshake(py_exe: str) -> None:
    req = (
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        + "\n"
    )
    res = subprocess.run(
        [py_exe, "-m", "origin_kit", "mcp"],
        input=req,
        capture_output=True,
        text=True,
        env=_kit_env(),
        timeout=20,
    )
    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise RuntimeError(f"MCP handshake failed: stdout={res.stdout!r} stderr={res.stderr!r}")
    tools_resp = json.loads(lines[1])
    tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
    print(f"[OK] MCP stdio server verified ({len(tool_names)} tools): {', '.join(tool_names)}")


def run_unit_tests(py_exe: str) -> None:
    for test_rel in ("tests/test_latex.py", "tests/test_v12_styles_and_versions.py"):
        tp = KIT_ROOT / test_rel
        if not tp.is_file():
            continue
        res = subprocess.run([py_exe, str(tp)], capture_output=True, text=True, env=_kit_env(), timeout=30)
        if res.returncode != 0:
            raise RuntimeError(f"Unit test failed ({test_rel}):\n{res.stdout}\n{res.stderr}")
        print(f"[OK] Unit test passed -> {test_rel}")


def apply_target_override(py_exe: str, version: str | None, exe: str | None) -> None:
    if not version and not exe:
        return
    cmd = [py_exe, "-m", "origin_kit", "target"]
    if version:
        cmd.extend(["--version", version])
    if exe:
        cmd.extend(["--exe", exe])
    subprocess.run(cmd, env=_kit_env(), check=True)
    print(f"[OK] Configured Origin target (version={version}, exe={exe})")


def run_doctor_summary(py_exe: str) -> None:
    print("\n--- Environment Doctor Summary ---")
    res = subprocess.run([py_exe, "-m", "origin_kit", "doctor"], capture_output=True, text=True, env=_kit_env(), timeout=45)
    print(res.stdout.strip() or res.stderr.strip())


def print_mcp_snippets(py_exe: str) -> None:
    mcp_cfg = {
        "mcpServers": {
            "py2origin": {
                "command": py_exe,
                "args": ["-m", "origin_kit", "mcp"],
                "env": {"PYTHONPATH": str(KIT_ROOT)},
            }
        }
    }
    snippet_path = KIT_ROOT / "mcp_config_snippet.json"
    snippet_path.write_text(json.dumps(mcp_cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\n[OK] Saved MCP config snippet -> {snippet_path}")
    print("\n--- Claude Code CLI one-liner ---")
    print(f'claude mcp add py2origin -- "{KIT_ROOT / "run_mcp.cmd"}"')


def main() -> None:
    ap = argparse.ArgumentParser(description="One-click installer for Py2Origin")
    ap.add_argument("--python", default=None, help="Explicit Python executable with originpro installed")
    ap.add_argument(
        "--auto-setup",
        action="store_true",
        help="Automatically create .venv and pip-install missing dependencies if no suitable Python is found",
    )
    ap.add_argument("--origin-version", default=None, help="Optional initial Origin version target (e.g. auto, 2023, 2025b)")
    ap.add_argument("--origin-exe", default=None, help="Optional explicit Origin64.exe path for target version")
    ap.add_argument("--build-templates", action="store_true", help="Rebuild native .otpu templates in local Origin")
    ap.add_argument("--skip-tests", action="store_true", help="Skip offline unit tests during install")
    args = ap.parse_args()

    py_exe = discover_python(args.python, auto_setup=args.auto_setup)
    write_launchers(py_exe)
    apply_target_override(py_exe, args.origin_version, args.origin_exe)
    install_skills(py_exe)
    test_mcp_handshake(py_exe)
    if not args.skip_tests:
        run_unit_tests(py_exe)
    if args.build_templates:
        subprocess.run([py_exe, "-m", "origin_kit", "templates", "build"], env=_kit_env(), check=True)
        print("[OK] Rebuilt native international journal & PPT .otpu templates in templates/")
    print_mcp_snippets(py_exe)
    run_doctor_summary(py_exe)


if __name__ == "__main__":
    main()
