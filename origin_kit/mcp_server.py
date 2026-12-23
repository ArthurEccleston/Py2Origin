"""Zero-dependency standard MCP (Model Context Protocol) stdio server for Origin Science Kit.

Works out-of-the-box with Antigravity, Claude Code (CLI), Cursor, and Codex without needing
external `mcp` or `fastmcp` packages installed in Origin's Python environment.
"""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

from PIL import Image

from .mpl_to_origin import extract_figure_ir_from_script
from .renderer import apply_style_overlay, build_builtin_templates, list_available_styles, render_figure_ir
from .session import (
    KIT_ROOT,
    TEMPLATES_DIR,
    OriginSession,
    diff_snapshots,
    load_habits,
    save_habits,
)
from .verifier import verify_render_result
from .versions import SELECTABLE_VERSION_KEYS, get_origin_target, run_doctor, set_origin_target

PROTOCOL_VERSION = "2024-11-05"
_SESSION: OriginSession | None = None
_LAST_SNAPSHOT: dict[str, Any] | None = None


def _get_session(origin_version: str | None = None, origin_exe: str | None = None) -> OriginSession:
    global _SESSION
    if origin_version is not None or origin_exe is not None:
        # Per-call override uses a dedicated session wrapper so persistent target isn't silently mutated
        s = OriginSession(visible=True, persistent=True, origin_version=origin_version, origin_exe=origin_exe)
        s.connect()
        return s
    if _SESSION is None or not _SESSION.is_alive():
        habits = load_habits()
        _SESSION = OriginSession(visible=True, persistent=bool(habits.get("keep_origin_open", True)))
        _SESSION.connect()
    return _SESSION


def _reset_session() -> None:
    global _SESSION
    if _SESSION is not None:
        try:
            _SESSION.close(exit_origin=False)
        except Exception:
            pass
        _SESSION = None


def _image_content_block(png_path: str | Path, max_px: int = 1400) -> dict[str, Any]:
    """Encode PNG (downscaled if huge so token usage stays lean) as an MCP image content block."""
    im = Image.open(png_path).convert("RGB")
    if max(im.size) > max_px:
        scale = max_px / float(max(im.size))
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {"type": "image", "data": b64, "mimeType": "image/png"}


def _build_tools_schema() -> list[dict[str, Any]]:
    styles = list_available_styles()
    return [
        {
            "name": "origin_from_matplotlib_code",
            "description": (
                "Convert a Matplotlib Python script (or inline Python code string) into an identical, "
                "editable Origin (.opju) project + high-res PNG + 3-panel comparison heatmap. "
                "Use mode='exact' for 1:1 reproduction, or pass an international journal style "
                f"({', '.join(styles)}) to restyle automatically."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "out_opju": {"type": "string", "description": "Absolute output path for .opju file"},
                    "code": {"type": "string", "description": "Inline Matplotlib Python code (provide either code or script_path)"},
                    "script_path": {"type": "string", "description": "Path to existing Matplotlib .py script"},
                    "mode": {
                        "type": "string",
                        "enum": ["exact"] + styles,
                        "default": "exact",
                        "description": "'exact' = 1:1 replica; otherwise target international journal or PPT style",
                    },
                    "preset": {
                        "type": "string",
                        "description": "Optional layout preset when mode!='exact' ('auto', '1col', '1.5col', 'compact', '1x2', '1x3', '2x2')",
                    },
                    "recolor": {
                        "type": "boolean",
                        "default": False,
                        "description": "Recolor series using the target journal's color palette",
                    },
                    "auto_layout": {
                        "type": "boolean",
                        "default": False,
                        "description": "Automatically relocate legends away from data curves if overlapping",
                    },
                    "dpi": {"type": "integer", "default": 600},
                    "origin_version": {"type": "string", "description": "Optional Origin version override (e.g. '2023', '2025b', 'auto')"},
                    "origin_exe": {"type": "string", "description": "Optional explicit Origin64.exe path"},
                },
                "required": ["out_opju"],
            },
        },
        {
            "name": "origin_from_spec",
            "description": (
                "Create an editable Origin (.opju) + PNG directly from a declarative FigureIR JSON "
                "(supports single or multi-panel line, scatter, line_symbol, column, stacked_column, "
                "error bars, bands, histograms, dual-Y, custom tick tables, reference lines, and annotations). "
                "Applies international journal styles (science, nature, acs, wiley, elsevier) or ppt."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "out_opju": {"type": "string", "description": "Absolute output path for .opju file"},
                    "spec": {"type": "object", "description": "FigureIR JSON object with 'panels' list"},
                    "style": {"type": "string", "enum": ["none"] + styles, "default": "science"},
                    "preset": {"type": "string", "default": "1col"},
                    "recolor": {"type": "boolean", "default": False},
                    "dpi": {"type": "integer", "default": 600},
                    "origin_version": {"type": "string", "description": "Optional Origin version override (e.g. '2023', '2025b', 'auto')"},
                    "origin_exe": {"type": "string", "description": "Optional explicit Origin64.exe path"},
                },
                "required": ["out_opju", "spec"],
            },
        },
        {
            "name": "origin_preview",
            "description": "Export the active (or named) Origin graph page to PNG and return the image for visual inspection.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "graph_name": {"type": "string", "description": "Optional short graph name like 'Graph1'"},
                    "width_px": {"type": "integer", "default": 1200},
                    "save_path": {"type": "string", "description": "Optional path to save the preview PNG"},
                },
            },
        },
        {
            "name": "origin_exec_labtalk",
            "description": (
                "Execute safe LabTalk commands on the live persistent Origin session (auto-runs doc -uw "
                "and optionally returns a fresh visual preview). Blocks modal-triggering or axis-wiping traps."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "script": {"type": "string", "description": "LabTalk statements separated by semicolons"},
                    "readback_vars": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional LabTalk numeric/string expressions to read back after execution",
                    },
                    "return_preview": {"type": "boolean", "default": True},
                },
                "required": ["script"],
            },
        },
        {
            "name": "origin_snapshot",
            "description": "Take a full property snapshot of an Origin graph (stored as baseline for origin_diff_and_learn).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "graph_name": {"type": "string", "description": "Optional short graph name"},
                },
            },
        },
        {
            "name": "origin_diff_and_learn",
            "description": (
                "Compare the current Origin graph state against the last origin_snapshot to see exactly "
                "which properties the user changed manually in the Origin GUI, and optionally persist "
                "learned rules into habits.json."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "graph_name": {"type": "string"},
                    "learn_as": {"type": "string", "description": "Optional note/name to save this diff into habits.json"},
                },
            },
        },
        {
            "name": "origin_list_object_props",
            "description": "Dump all real LabTalk properties on an Origin object via `<obj>.=` (e.g. 'layer.x', 'xb', 'legend').",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "object_expr": {"type": "string", "description": "LabTalk object such as 'layer.x', 'legend', 'xb'"},
                },
                "required": ["object_expr"],
            },
        },
        {
            "name": "origin_templates",
            "description": "List, build builtin international journal/PPT .otpu templates, or save the active graph as a reusable .otpu template.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "build_builtins", "save_current"], "default": "list"},
                    "name": {"type": "string", "description": "Template name when action='save_current'"},
                    "description": {"type": "string"},
                },
            },
        },
        {
            "name": "origin_habits",
            "description": "Read or update the persistent user drawing habits and international journal style presets in habits.json.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["get", "add_rule", "set_default_style"], "default": "get"},
                    "rule": {"type": "string", "description": "New permanent user drawing rule when action='add_rule'"},
                    "default_style": {"type": "string", "enum": styles, "description": "Default journal/PPT style when action='set_default_style'"},
                },
            },
        },
        {
            "name": "origin_doctor",
            "description": (
                "Run cross-version environment diagnostics: Python deps, COM LocalServer32 registry, "
                "installed Origin versions, running processes, multi-version conflicts, template status, "
                "and Origin 2025b switcher readiness."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "probe_com": {"type": "boolean", "default": False, "description": "Actively attach to target Origin and verify org_ver()"},
                },
            },
        },
        {
            "name": "origin_target",
            "description": "View or switch the persistent target Origin version (supports 'auto', '2023', '2024', '2025b', etc.) and optional exe_path.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["get", "set"], "default": "get"},
                    "version": {"type": "string", "enum": SELECTABLE_VERSION_KEYS, "description": "Target Origin version when action='set'"},
                    "exe_path": {"type": "string", "description": "Optional explicit Origin64.exe path"},
                    "strict_version_check": {"type": "boolean", "description": "Verify attached op.org_ver() matches target"},
                },
            },
        },
    ]


TOOLS_SCHEMA: list[dict[str, Any]] = _build_tools_schema()


def handle_tool_call(name: str, args: dict[str, Any]) -> list[dict[str, Any]]:
    global _LAST_SNAPSHOT
    avail_styles = list_available_styles()

    if name == "origin_from_matplotlib_code":
        out_opju = Path(args["out_opju"]).resolve()
        mode = args.get("mode", "exact")
        preset = args.get("preset")
        recolor = bool(args.get("recolor", False))
        dpi = int(args.get("dpi", 600))
        ov_ver = args.get("origin_version")
        ov_exe = args.get("origin_exe")

        tmp_script: Path | None = None
        if args.get("code"):
            Path(out_opju.parent).mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(suffix="_mpl_src.py", dir=str(out_opju.parent))
            with open(fd, "w", encoding="utf-8") as f:
                f.write(args["code"])
            tmp_script = Path(tmp_name)
            script_path = tmp_script
        elif args.get("script_path"):
            script_path = Path(args["script_path"]).resolve()
        else:
            raise ValueError("Provide either 'code' or 'script_path'.")

        try:
            is_restyle = mode in avail_styles
            ref_png = None if is_restyle else out_opju.with_name(out_opju.stem + "_mpl_ref.png")
            ir, ref_saved = extract_figure_ir_from_script(script_path, ref_png_path=ref_png, dpi=dpi)
            if is_restyle:
                ir = apply_style_overlay(ir, mode, preset or "auto", recolor=recolor)
            use_auto = bool(args.get("auto_layout", False) or is_restyle)
            sess = _get_session(ov_ver, ov_exe)
            try:
                res = render_figure_ir(ir, out_opju, out_opju.with_suffix(".png"), dpi=dpi, session=sess, auto_layout=use_auto)
            finally:
                if ov_ver is not None or ov_exe is not None:
                    sess.close(exit_origin=False)
            ver = verify_render_result(res.get("effective_ir", ir), res, ref_png_path=None if is_restyle else ref_saved)
            _LAST_SNAPSHOT = res["snapshot"]
            payload = {
                "render": {k: v for k, v in res.items() if k not in ("snapshot", "effective_ir")},
                "verification": ver,
            }
            blocks: list[dict[str, Any]] = [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}]
            img_to_show = ver.get("comparison_png") or res["png_path"]
            if img_to_show and Path(img_to_show).is_file():
                blocks.append(_image_content_block(img_to_show))
            return blocks
        finally:
            if tmp_script and tmp_script.exists():
                tmp_script.unlink()

    if name == "origin_from_spec":
        out_opju = Path(args["out_opju"]).resolve()
        ir = args["spec"]
        style = args.get("style", "science")
        preset = args.get("preset", "1col")
        recolor = bool(args.get("recolor", False))
        dpi = int(args.get("dpi", 600))
        ov_ver = args.get("origin_version")
        ov_exe = args.get("origin_exe")
        if style and style != "none":
            ir = apply_style_overlay(ir, style, preset, recolor=recolor)
        sess = _get_session(ov_ver, ov_exe)
        try:
            res = render_figure_ir(ir, out_opju, out_opju.with_suffix(".png"), dpi=dpi, session=sess, auto_layout=True)
        finally:
            if ov_ver is not None or ov_exe is not None:
                sess.close(exit_origin=False)
        ver = verify_render_result(res.get("effective_ir", ir), res)
        _LAST_SNAPSHOT = res["snapshot"]
        payload = {
            "render": {k: v for k, v in res.items() if k not in ("snapshot", "effective_ir")},
            "verification": ver,
        }
        return [
            {"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)},
            _image_content_block(res["png_path"]),
        ]

    if name == "origin_preview":
        import originpro as op

        sess = _get_session()
        gname = args.get("graph_name")
        g = op.find_graph(gname) if gname else op.find_graph()
        if g is None:
            raise RuntimeError("No active graph in Origin.")
        sess.exec_lt("doc -uw;")
        w_px = int(args.get("width_px", 1200))
        out = (
            Path(args["save_path"]).resolve()
            if args.get("save_path")
            else Path(tempfile.gettempdir()) / f"origin_preview_{g.name}.png"
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        g.save_fig(str(out), type="png", replace=True, width=w_px)
        return [
            {"type": "text", "text": json.dumps({"graph_name": g.name, "preview_png": str(out)}, ensure_ascii=False)},
            _image_content_block(out),
        ]

    if name == "origin_exec_labtalk":
        import originpro as op

        sess = _get_session()
        ok = sess.exec_lt(args["script"] + "; doc -uw;")
        readbacks: dict[str, Any] = {}
        for expr in args.get("readback_vars") or []:
            if expr.endswith("$"):
                readbacks[expr] = sess.get_str(expr)
            else:
                readbacks[expr] = sess.get_float(expr)
        blocks = [{"type": "text", "text": json.dumps({"ok": ok, "readbacks": readbacks}, indent=2, ensure_ascii=False)}]
        if args.get("return_preview", True):
            g = op.find_graph()
            if g is not None:
                out = Path(tempfile.gettempdir()) / f"origin_lt_prev_{g.name}.png"
                g.save_fig(str(out), type="png", replace=True, width=1100)
                if out.is_file():
                    blocks.append(_image_content_block(out))
        return blocks

    if name == "origin_snapshot":
        sess = _get_session()
        snap = sess.snapshot_graph(args.get("graph_name"))
        _LAST_SNAPSHOT = snap
        return [{"type": "text", "text": json.dumps(snap, indent=2, ensure_ascii=False)}]

    if name == "origin_diff_and_learn":
        sess = _get_session()
        if _LAST_SNAPSHOT is None:
            raise RuntimeError("Call origin_snapshot first before making manual edits in Origin.")
        after = sess.snapshot_graph(args.get("graph_name"))
        changes = diff_snapshots(_LAST_SNAPSHOT, after)
        _LAST_SNAPSHOT = after
        if args.get("learn_as") and changes:
            habits = load_habits()
            habits.setdefault("learned_properties", {})[args["learn_as"]] = changes
            save_habits(habits)
        return [{"type": "text", "text": json.dumps({"changes": changes, "count": len(changes)}, indent=2, ensure_ascii=False)}]

    if name == "origin_list_object_props":
        sess = _get_session()
        props = sess.list_object_properties(args["object_expr"])
        return [{"type": "text", "text": json.dumps({"object": args["object_expr"], "properties": props}, indent=2)}]

    if name == "origin_templates":
        import originpro as op

        action = args.get("action", "list")
        if action == "build_builtins":
            sess = _get_session()
            built = build_builtin_templates(sess)
            return [{"type": "text", "text": json.dumps({"built": built}, indent=2, ensure_ascii=False)}]
        if action == "save_current":
            sess = _get_session()
            tname = args.get("name") or "custom_template"
            slug = "".join(c if c.isalnum() or c in "_-" else "_" for c in tname).strip("_") or "custom"
            TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
            g = op.find_graph()
            if g is None:
                raise RuntimeError("No active graph to save as template.")
            otpu = TEMPLATES_DIR / f"{slug}.otpu"
            thumb = TEMPLATES_DIR / f"{slug}.png"
            g.save_fig(str(thumb), type="png", replace=True, width=900)
            folder_lt = str(TEMPLATES_DIR).replace('"', '\\"')
            sess.exec_lt(f'template_saveas pg:=[{g.name}] template:="{slug}" filepath:="{folder_lt}" ftype:=0 emf:=0 bmp:=0;')
            idx_file = TEMPLATES_DIR / "index.json"
            items = json.loads(idx_file.read_text(encoding="utf-8")) if idx_file.is_file() else []
            items = [x for x in items if x.get("slug") != slug]
            rec = {
                "slug": slug,
                "description": args.get("description") or tname,
                "otpu_path": otpu.relative_to(KIT_ROOT).as_posix(),
                "thumbnail_path": thumb.relative_to(KIT_ROOT).as_posix(),
            }
            items.append(rec)
            idx_file.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return [{"type": "text", "text": json.dumps(rec, indent=2, ensure_ascii=False)}]
        # list
        idx_file = TEMPLATES_DIR / "index.json"
        items = json.loads(idx_file.read_text(encoding="utf-8")) if idx_file.is_file() else []
        return [{"type": "text", "text": json.dumps({"templates": items}, indent=2, ensure_ascii=False)}]

    if name == "origin_habits":
        habits = load_habits()
        action = args.get("action", "get")
        if action == "add_rule" and args.get("rule"):
            if args["rule"] not in habits.setdefault("user_rules", []):
                habits["user_rules"].append(args["rule"])
                save_habits(habits)
        elif action == "set_default_style" and args.get("default_style"):
            habits["default_style"] = args["default_style"]
            save_habits(habits)
        return [{"type": "text", "text": json.dumps(habits, indent=2, ensure_ascii=False)}]

    if name == "origin_doctor":
        rep = run_doctor(probe_com=bool(args.get("probe_com", False)))
        return [{"type": "text", "text": json.dumps(rep, indent=2, ensure_ascii=False)}]

    if name == "origin_target":
        action = args.get("action", "get")
        if action == "set":
            updated = set_origin_target(
                version=args.get("version"),
                exe_path=args.get("exe_path"),
                strict_version_check=args.get("strict_version_check"),
            )
            _reset_session()
            return [{"type": "text", "text": json.dumps(updated, indent=2, ensure_ascii=False)}]
        return [{"type": "text", "text": json.dumps(get_origin_target(), indent=2, ensure_ascii=False)}]

    raise ValueError(f"Unknown tool: {name}")


def run_mcp_stdio() -> None:
    """Standard MCP stdio JSON-RPC 2.0 event loop."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        msg_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}

        # Notifications have no id -> no response
        if msg_id is None:
            continue

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "py2origin", "version": "1.2.1"},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": _build_tools_schema()}
            elif method == "tools/call":
                tname = params.get("name", "")
                targs = params.get("arguments") or {}
                try:
                    content = handle_tool_call(tname, targs)
                    result = {"content": content, "isError": False}
                except Exception as tool_exc:
                    tb = traceback.format_exc()
                    result = {
                        "content": [{"type": "text", "text": f"Error in {tname}: {tool_exc}\n{tb}"}],
                        "isError": True,
                    }
            else:
                _send({"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
                continue

            _send({"jsonrpc": "2.0", "id": msg_id, "result": result})
        except Exception as exc:
            _send({"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32603, "message": str(exc)}})


def _send(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()
