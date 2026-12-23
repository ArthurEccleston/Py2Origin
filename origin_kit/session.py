"""Persistent Origin session manager, modal-dialog watchdog, LabTalk safety guard, and snapshot/diff."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import win32com.client
import win32con
import win32gui
import win32process

from .versions import (
    HABITS_PATH,
    KIT_ROOT,
    PACKAGE_DIR,
    TEMPLATES_DIR,
    get_origin_target,
    get_version_profile,
    infer_version_from_org_ver,
    list_running_origin_processes,
    resolve_target_executable,
    same_exe_path,
)

# Dangerous LabTalk patterns that either pop modal dialogs or wipe axes unexpectedly
_FORBIDDEN_LT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bdoc\s*-\s*ddde\b", re.IGNORECASE), "doc -ddde triggers an UAC/admin modal dialog"),
    (re.compile(r"\btype\s*-\s*b\b", re.IGNORECASE), "type -b pops a blocking message box"),
    (
        re.compile(r"\blayer\s*\.\s*[xy]2\s*\.\s*showlabels\s*=\s*0\b", re.IGNORECASE),
        "layer.x2/y2.showLabels=0 wipes tick numbers on all 4 axes",
    ),
    (
        re.compile(r"\blayer\s*\.\s*[xy]2\s*\.\s*majorticks\s*=\s*0\b", re.IGNORECASE),
        "layer.x2/y2.majorTicks=0 wipes tick numbers on all 4 axes; use layer.x2.ticks=0",
    ),
    (re.compile(r"\bgetfilename\b|\bgetsavename\b", re.IGNORECASE), "file-picker dialogs block automation"),
]


def load_habits() -> dict[str, Any]:
    return json.loads(HABITS_PATH.read_text(encoding="utf-8"))


def save_habits(data: dict[str, Any]) -> None:
    HABITS_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def quantize_half_pt(pt: float) -> float:
    """Origin quantizes all font sizes to nearest 0.5 pt."""
    return round(float(pt) * 2.0) / 2.0


def validate_labtalk(script: str) -> None:
    for pat, reason in _FORBIDDEN_LT_PATTERNS:
        if pat.search(script):
            raise ValueError(f"Blocked unsafe LabTalk ({reason}): {script!r}")


class ModalWatchdog:
    """Background guard that detects and closes blocking #32770 dialogs owned by Origin."""

    def __init__(self, target_pid: int | None = None, interval: float = 0.4) -> None:
        self.target_pid = target_pid
        self.interval = interval
        self.dismissed: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="OriginModalWatchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self._scan_once()
            except Exception:
                pass

    def _scan_once(self) -> None:
        dialogs: list[int] = []

        def _enum_cb(hwnd: int, _: Any) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            if win32gui.GetClassName(hwnd) != "#32770":
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if self.target_pid and pid != self.target_pid:
                return
            dialogs.append(hwnd)

        win32gui.EnumWindows(_enum_cb, None)
        for hwnd in dialogs:
            title = win32gui.GetWindowText(hwnd)
            texts: list[str] = []
            no_btn: int | None = None
            ok_btn: int | None = None

            def _child_cb(ch: int, _: Any) -> None:
                nonlocal no_btn, ok_btn
                cls = win32gui.GetClassName(ch)
                txt = win32gui.GetWindowText(ch).strip()
                if cls == "Static" and txt:
                    texts.append(txt)
                elif cls == "Button":
                    low = txt.lower()
                    if low in ("否(&n)", "否", "&no", "no"):
                        no_btn = ch
                    elif low in ("确定", "ok", "&ok", "是(&y)", "关闭"):
                        ok_btn = ch

            win32gui.EnumChildWindows(hwnd, _child_cb, None)
            msg = " | ".join(texts)
            self.dismissed.append({"title": title, "message": msg, "time": time.strftime("%H:%M:%S")})
            # Prefer "No" on "Save changes?" prompts; otherwise close/OK
            if no_btn and ("save" in msg.lower() or "保存" in msg):
                win32gui.PostMessage(no_btn, win32con.BM_CLICK, 0, 0)
            elif ok_btn:
                win32gui.PostMessage(ok_btn, win32con.BM_CLICK, 0, 0)
            else:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)


class OriginSession:
    """Manages connection to a persistent Origin.ApplicationSI instance (with multi-version & 2025b guard)."""

    def __init__(
        self,
        visible: bool = True,
        persistent: bool = True,
        origin_version: str | None = None,
        origin_exe: str | None = None,
        strict_version_check: bool | None = None,
        launch_timeout: float = 120.0,
    ) -> None:
        self.visible = visible
        self.persistent = persistent
        self.origin_version = origin_version
        self.origin_exe = origin_exe
        self.strict_version_check = strict_version_check
        self.launch_timeout = launch_timeout
        self.app: Any = None
        self.pid: int | None = None
        self.watchdog: ModalWatchdog | None = None
        self._attached = False
        self.version_key: str = "generic"
        self.version_profile: dict[str, Any] = get_version_profile("generic")
        self.org_ver: float | None = None
        self.exe_path: str | None = None

    def connect(self) -> "OriginSession":
        if self._attached and self.is_alive():
            return self

        target = get_origin_target(
            override_version=self.origin_version,
            override_exe=self.origin_exe,
            override_strict=self.strict_version_check,
        )
        req_ver = target["version"]
        req_exe = target.get("exe_path")
        strict = bool(target.get("strict_version_check", True))

        if req_ver == "auto" and not req_exe:
            import originpro as op

            prog_id = "Origin.ApplicationSI" if self.persistent else "Origin.Application"
            self.app = win32com.client.Dispatch(prog_id)
            try:
                self.app.Visible = 1 if self.visible else 0
            except Exception:
                pass
            self.pid = self._detect_origin_pid()
            self.watchdog = ModalWatchdog(target_pid=self.pid)
            self.watchdog.start()
            if self.persistent:
                op.attach()
            else:
                op.set_show(self.visible)
            self._bind_connected_version(op)
            self._attached = True
            return self

        # Explicit version (e.g. '2025b') or explicit exe_path: NEVER call Dispatch/op.xxx before target process is up!
        resolved = resolve_target_executable(target)
        if not resolved["found"] or not resolved.get("exe_path"):
            raise FileNotFoundError(
                f"Target Origin ({req_ver}) is not available: {resolved['reason']}\n"
                f"Suggested command: {resolved.get('suggested_cmd', 'origin_kit target --version auto')}"
            )

        target_exe = Path(resolved["exe_path"])
        expected_ver_key = resolved["version_key"]
        expected_prof = resolved["profile"]

        running = list_running_origin_processes()
        target_running = next((p for p in running if same_exe_path(p["exe_path"], target_exe)), None)
        others = [p for p in running if not same_exe_path(p["exe_path"], target_exe)]

        if others and target_running is None:
            other_desc = ", ".join(f"{p['display_name']} (PID {p['pid']}, {p['exe_path']})" for p in others)
            raise RuntimeError(
                f"Version conflict: target is {expected_prof['display_name']} ({target_exe}), "
                f"but another Origin instance is currently running: {other_desc}.\n"
                "Refusing to kill user processes or attach to the wrong version. "
                "Please close the running Origin manually first, or run `origin_kit target --version auto`."
            )

        if target_running is None:
            subprocess.Popen([str(target_exe)], cwd=str(target_exe.parent), close_fds=True)
            deadline = time.time() + self.launch_timeout
            while time.time() < deadline:
                time.sleep(1.0)
                running = list_running_origin_processes()
                target_running = next((p for p in running if same_exe_path(p["exe_path"], target_exe)), None)
                if target_running is not None:
                    break
            if target_running is None:
                raise RuntimeError(
                    f"Timed out waiting for {expected_prof['display_name']} ({target_exe}) to start "
                    f"after {self.launch_timeout:.0f}s."
                )
            time.sleep(3.0)

        import originpro as op

        last_err: Exception | None = None
        deadline = time.time() + self.launch_timeout
        ver: float | None = None
        while time.time() < deadline:
            try:
                op.attach()
                ver = float(op.org_ver())
                self.app = win32com.client.Dispatch("Origin.ApplicationSI")
                try:
                    self.app.Visible = 1 if self.visible else 0
                except Exception:
                    pass
                break
            except Exception as exc:
                last_err = exc
                time.sleep(2.0)

        if ver is None or self.app is None:
            raise RuntimeError(
                f"Failed to attach to {expected_prof['display_name']} ({target_exe}) within "
                f"{self.launch_timeout:.0f}s. Last error: {last_err}"
            )

        exe_dir = ""
        try:
            exe_dir = str(op.path("e") or "")
        except Exception:
            pass
        actual_key = infer_version_from_org_ver(ver)
        exe_match = bool(exe_dir) and same_exe_path(Path(exe_dir) / "Origin64.exe", target_exe)
        ver_match = (expected_ver_key == "generic") or (actual_key == expected_ver_key)

        if strict and not (ver_match and (exe_match or not exe_dir)):
            try:
                op.detach()
            except Exception:
                pass
            raise RuntimeError(
                f"Connected Origin mismatch! Expected {expected_prof['display_name']} ({target_exe}), "
                f"but COM attached to org_ver={ver} (inferred={actual_key}, exe_dir={exe_dir}). "
                "Aborted to prevent rendering with the wrong Origin version."
            )

        self.pid = target_running["pid"] if target_running else self._detect_origin_pid()
        self.watchdog = ModalWatchdog(target_pid=self.pid)
        self.watchdog.start()
        self.org_ver = ver
        self.version_key = actual_key if actual_key != "generic" else expected_ver_key
        self.version_profile = get_version_profile(self.version_key)
        self.exe_path = str(target_exe)
        self._attached = True
        return self

    def _bind_connected_version(self, op_mod: Any) -> None:
        try:
            ver = float(op_mod.org_ver())
            self.org_ver = ver
            self.version_key = infer_version_from_org_ver(ver)
            self.version_profile = get_version_profile(self.version_key)
        except Exception:
            self.org_ver = None
            self.version_key = "generic"
            self.version_profile = get_version_profile("generic")
        try:
            exe_dir = str(op_mod.path("e") or "")
            if exe_dir:
                cand = Path(exe_dir) / "Origin64.exe"
                if cand.is_file():
                    self.exe_path = str(cand.resolve())
        except Exception:
            pass

    def _detect_origin_pid(self) -> int | None:
        pids: list[int] = []

        def _cb(hwnd: int, _: Any) -> None:
            txt = win32gui.GetWindowText(hwnd)
            if "Origin" in txt and win32gui.GetClassName(hwnd).startswith("Afx:"):
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                pids.append(pid)

        try:
            win32gui.EnumWindows(_cb, None)
        except Exception:
            pass
        return pids[0] if pids else None

    def is_alive(self) -> bool:
        if self.app is None:
            return False
        try:
            _ = self.app.Visible
            return True
        except Exception:
            return False

    def reset_project(self) -> None:
        """Start a clean untitled project without 'Save changes?' modal prompt."""
        self.connect()
        import originpro as op

        # Reset modified flag before creating new project so Origin never prompts
        self.exec_lt("doc -s; ") if False else None
        try:
            # op.new() resets cleanly without save prompt
            op.new()
        except Exception:
            self.app.NewProject()

    def exec_lt(self, script: str, check_safety: bool = True) -> bool:
        self.connect()
        if check_safety:
            validate_labtalk(script)
        return bool(self.app.Execute(script))

    def get_float(self, expr: str) -> float | None:
        self.connect()
        try:
            val = float(self.app.LTVar(expr))
            if math.isnan(val) or abs(val) < 1e-290 and val != 0.0:
                return None
            return val
        except Exception:
            return None

    def get_str(self, expr: str) -> str:
        self.connect()
        e = expr if expr.endswith("$") else expr + "$"
        try:
            return str(self.app.LTStr(e))
        except Exception:
            return ""

    def set_and_verify_float(self, lt_assign: str, read_expr: str, expected: float, tol: float = 0.08) -> float:
        self.exec_lt(lt_assign)
        got = self.get_float(read_expr)
        if got is None or abs(got - expected) > tol:
            # retry once after doc -uw
            self.exec_lt("doc -uw; " + lt_assign)
            got = self.get_float(read_expr)
        return got if got is not None else float("nan")

    def list_object_properties(self, obj_expr: str) -> list[str]:
        """Use LabTalk `obj.=` + `type.redirection=2` to list all real properties on Origin."""
        self.connect()
        import originpro as op

        nb = op.find_notes("_KitDump")
        if nb is None:
            nb = op.new_notes("_KitDump")
        nb.text = ""
        self.exec_lt(f"type.redirection=2; type.notes$={nb.name};", check_safety=False)
        self.exec_lt(f"{obj_expr}.=;", check_safety=False)
        self.exec_lt("type.redirection=0;", check_safety=False)
        props = [ln.strip() for ln in nb.text.splitlines() if ln.strip()]
        nb.text = ""
        return props

    def snapshot_graph(self, graph_name: str | None = None) -> dict[str, Any]:
        """Capture a structured JSON snapshot of a graph page, all layers, axes, titles, legend, and plots."""
        self.connect()
        import originpro as op

        g = op.find_graph(graph_name) if graph_name else op.find_graph()
        if g is None:
            raise RuntimeError(f"Graph not found: {graph_name!r}")
        g.activate()
        snap: dict[str, Any] = {
            "graph_name": g.name,
            "long_name": g.lname,
            "origin_version": self.version_key,
            "org_ver": self.org_ver,
            "page": {
                "unit": self.get_float("page.unit"),
                "width": self.get_float("page.width"),
                "height": self.get_float("page.height"),
            },
            "layers": [],
        }
        for li in range(len(g)):
            gl = g[li]
            gl.activate()
            self.exec_lt(f"page.active={li + 1};")
            layer_info: dict[str, Any] = {
                "index": li,
                "geometry_pct": {
                    "left": round(self.get_float("layer.left") or 0.0, 3),
                    "top": round(self.get_float("layer.top") or 0.0, 3),
                    "width": round(self.get_float("layer.width") or 0.0, 3),
                    "height": round(self.get_float("layer.height") or 0.0, 3),
                },
                "x": self._snap_axis("x"),
                "y": self._snap_axis("y"),
                "x2": {"ticks": self.get_float("layer.x2.ticks"), "thickness": self.get_float("layer.x2.thickness")},
                "y2": {"ticks": self.get_float("layer.y2.ticks"), "thickness": self.get_float("layer.y2.thickness")},
                "titles": {
                    "xb_text": self.get_str("xb.text$"),
                    "xb_fsize": self.get_float("xb.fsize"),
                    "xb_bold": self.get_float("xb.bold"),
                    "yl_text": self.get_str("yl.text$"),
                    "yl_fsize": self.get_float("yl.fsize"),
                    "yl_bold": self.get_float("yl.bold"),
                },
                "legend": {
                    "show": self.get_float("legend.show"),
                    "background": self.get_float("legend.background"),
                    "fsize": self.get_float("legend.fsize"),
                    "x": self.get_float("legend.x"),
                    "y": self.get_float("legend.y"),
                },
                "plots": [],
            }
            for p in gl.plot_list():
                self.exec_lt(
                    f"get {p.name} -c _vc; get {p.name} -w _vw; get {p.name} -k _vk; "
                    f"get {p.name} -z _vz; get {p.name} -kf _vkf; get {p.name} -csf _vcsf; "
                    f"get {p.name} -cse _vcse; get {p.name} -kh _vkh;"
                )
                layer_info["plots"].append(
                    {
                        "name": p.name,
                        "color_code": self.get_float("_vc"),
                        "line_width_raw": self.get_float("_vw"),
                        "symbol_kind": self.get_float("_vk"),
                        "symbol_size": self.get_float("_vz"),
                        "symbol_fill_mode": self.get_float("_vkf"),
                        "symbol_fill_color": self.get_float("_vcsf"),
                        "symbol_edge_color": self.get_float("_vcse"),
                        "symbol_edge_thick": self.get_float("_vkh"),
                    }
                )
            snap["layers"].append(layer_info)
        return snap

    def _snap_axis(self, ax: str) -> dict[str, Any]:
        p = f"layer.{ax}"
        return {
            "from": self.get_float(f"{p}.from"),
            "to": self.get_float(f"{p}.to"),
            "inc": self.get_float(f"{p}.inc"),
            "type": self.get_float(f"{p}.type"),
            "ticks": self.get_float(f"{p}.ticks"),
            "minorticks": self.get_float(f"{p}.minorticks"),
            "opposite": self.get_float(f"{p}.opposite"),
            "thickness": self.get_float(f"{p}.thickness"),
            "tickLength": self.get_float(f"{p}.tickLength"),
            "mtickLength": self.get_float(f"{p}.mtickLength"),
            "showGrids": self.get_float(f"{p}.showGrids"),
            "showLabels": self.get_float(f"{p}.showLabels"),
            "label_pt": self.get_float(f"{p}.label.pt"),
            "label_bold": self.get_float(f"{p}.label.bold"),
            "label_type": self.get_float(f"{p}.label.type"),
            "label_decPlaces": self.get_float(f"{p}.label.decPlaces"),
        }

    def close(self, exit_origin: bool = False) -> None:
        if self.watchdog:
            self.watchdog.stop()
        if self._attached:
            try:
                import originpro as op

                if exit_origin and not self.persistent:
                    op.exit()
                else:
                    op.detach()
            except Exception:
                pass
            self._attached = False


def diff_snapshots(before: dict[str, Any], after: dict[str, Any], prefix: str = "") -> dict[str, dict[str, Any]]:
    """Recursively diff two graph snapshots to learn what a manual GUI edit changed."""
    changes: dict[str, dict[str, Any]] = {}
    if isinstance(before, dict) and isinstance(after, dict):
        for k in sorted(set(before.keys()) | set(after.keys())):
            path = f"{prefix}.{k}" if prefix else k
            if k not in before:
                changes[path] = {"before": None, "after": after[k]}
            elif k not in after:
                changes[path] = {"before": before[k], "after": None}
            else:
                changes.update(diff_snapshots(before[k], after[k], path))
    elif isinstance(before, list) and isinstance(after, list):
        for i in range(max(len(before), len(after))):
            path = f"{prefix}[{i}]"
            if i >= len(before):
                changes[path] = {"before": None, "after": after[i]}
            elif i >= len(after):
                changes[path] = {"before": before[i], "after": None}
            else:
                changes.update(diff_snapshots(before[i], after[i], path))
    else:
        if isinstance(before, float) and isinstance(after, float):
            if abs(before - after) > 1e-6:
                changes[prefix] = {"before": before, "after": after}
        elif before != after:
            changes[prefix] = {"before": before, "after": after}
    return changes
