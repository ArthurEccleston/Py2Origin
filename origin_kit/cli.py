"""CLI entry point for Origin Science Kit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .mcp_server import run_mcp_stdio
from .mpl_to_origin import extract_figure_ir_from_script
from .renderer import apply_style_overlay, build_builtin_templates, list_available_styles, render_figure_ir
from .session import OriginSession, diff_snapshots, load_habits, save_habits
from .verifier import verify_render_result
from .versions import (
    SELECTABLE_VERSION_KEYS,
    format_doctor_report,
    get_origin_target,
    run_doctor,
    set_origin_target,
)


def main(argv: list[str] | None = None) -> int:
    avail_styles = list_available_styles()
    parser = argparse.ArgumentParser(
        prog="origin_kit",
        description="Py2Origin — 1:1 Matplotlib-to-Origin (.opju) Compiler, CLI & MCP Server",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # 1. mcp
    sub.add_parser("mcp", help="Run zero-dependency MCP stdio server")

    # 2. from-mpl
    p_mpl = sub.add_parser("from-mpl", help="Convert a Matplotlib .py script into an identical Origin .opju + .png")
    p_mpl.add_argument("script", help="Path to Matplotlib .py script")
    p_mpl.add_argument("-o", "--out", required=True, help="Output .opju path")
    p_mpl.add_argument("--mode", choices=["exact"] + avail_styles, default="exact")
    p_mpl.add_argument("--preset", default=None, help="Layout preset (auto, 1col, 1.5col, compact, 1x2, 1x3, 2x2)")
    p_mpl.add_argument("--recolor", action="store_true", help="Recolor series using target journal palette")
    p_mpl.add_argument("--auto-layout", action="store_true", help="Auto-relocate legends away from curves if overlapping")
    p_mpl.add_argument("--dpi", type=int, default=600)
    p_mpl.add_argument("--origin-version", default=None, help="Override Origin target version (e.g. auto, 2023, 2025b)")
    p_mpl.add_argument("--origin-exe", default=None, help="Override explicit Origin64.exe path")

    # 3. from-spec
    p_spec = sub.add_parser("from-spec", help="Render a FigureIR JSON spec into Origin .opju + .png")
    p_spec.add_argument("spec_json", help="Path to FigureIR .json file")
    p_spec.add_argument("-o", "--out", required=True, help="Output .opju path")
    p_spec.add_argument("--style", default="science", choices=["none"] + avail_styles)
    p_spec.add_argument("--preset", default="1col")
    p_spec.add_argument("--recolor", action="store_true", help="Recolor series using target journal palette")
    p_spec.add_argument("--dpi", type=int, default=600)
    p_spec.add_argument("--origin-version", default=None, help="Override Origin target version (e.g. auto, 2023, 2025b)")
    p_spec.add_argument("--origin-exe", default=None, help="Override explicit Origin64.exe path")

    # 4. templates
    p_tpl = sub.add_parser("templates", help="Build or list native .otpu templates")
    p_tpl.add_argument("action", choices=["build", "list"], default="list", nargs="?")
    p_tpl.add_argument("--origin-version", default=None, help="Override Origin target version")
    p_tpl.add_argument("--origin-exe", default=None, help="Override explicit Origin64.exe path")

    # 5. snapshot & diff
    p_snap = sub.add_parser("snapshot", help="Save JSON snapshot of current active graph")
    p_snap.add_argument("-o", "--out", required=True, help="Output snapshot .json path")
    p_snap.add_argument("--graph", default=None)

    p_diff = sub.add_parser("diff", help="Diff current active graph against a saved snapshot .json")
    p_diff.add_argument("before_json", help="Path to previous snapshot .json")
    p_diff.add_argument("--graph", default=None)
    p_diff.add_argument("--learn", default=None, help="Optional rule name to save into habits.json")

    # 6. habits
    p_hab = sub.add_parser("habits", help="Show or add permanent user drawing habits")
    p_hab.add_argument("--add-rule", default=None, help="Add a permanent drawing habit rule")

    # 7. styles
    sub.add_parser("styles", help="List all international journal and PPT styles with presets")

    # 8. doctor
    p_doc = sub.add_parser("doctor", help="Run cross-version Origin environment, registry, and template diagnostics")
    p_doc.add_argument("--json", action="store_true", help="Output raw JSON report")
    p_doc.add_argument("--probe-com", action="store_true", help="Actively connect to target Origin and verify org_ver()")

    # 9. target (Origin 2025b / multi-version switcher)
    p_tgt = sub.add_parser("target", help="View or switch target Origin version (incl. Origin 2025b entry)")
    p_tgt.add_argument("--show", action="store_true", help="Show current target configuration")
    p_tgt.add_argument("--version", choices=SELECTABLE_VERSION_KEYS, default=None, help="Target Origin version key")
    p_tgt.add_argument("--exe", default=None, help="Explicit Origin64.exe path for target version")
    p_tgt.add_argument(
        "--register-exe",
        default=None,
        help="Register a known executable path as VER=PATH (e.g. 2025b=C:\\Program Files\\OriginLab\\Origin2025b\\Origin64.exe)",
    )
    p_tgt_strict = p_tgt.add_mutually_exclusive_group()
    p_tgt_strict.add_argument("--strict", dest="strict", action="store_true", help="Enable strict version check")
    p_tgt_strict.add_argument("--no-strict", dest="strict", action="store_false", help="Disable strict version check")
    p_tgt.set_defaults(strict=None)

    args = parser.parse_args(argv)

    if args.cmd == "mcp":
        run_mcp_stdio()
        return 0

    if args.cmd == "styles":
        h = load_habits()
        summary = {}
        for name, st in h.get("styles", {}).items():
            summary[name] = {
                "description": st.get("description", ""),
                "frame_closed": st.get("frame_closed"),
                "tick_direction": st.get("tick_direction"),
                "opposite_ticks": st.get("opposite_ticks"),
                "title_size_pt": st.get("title_size_pt"),
                "tick_label_size_pt": st.get("tick_label_size_pt"),
                "panel_label_case": st.get("panel_label_case"),
                "panel_label_parens": st.get("panel_label_parens", False),
                "panel_label_inside": st.get("panel_label_inside", True),
                "presets": list(st.get("presets", {}).keys()),
                "palette": st.get("palette", []),
            }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "doctor":
        rep = run_doctor(probe_com=bool(args.probe_com))
        if args.json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(format_doctor_report(rep))
        return 0 if rep["status"] != "error" else 1

    if args.cmd == "target":
        reg_pair = None
        if args.register_exe:
            if "=" not in args.register_exe:
                raise SystemExit("--register-exe must be formatted as VER=PATH, e.g. 2025b=D:\\Origin2025b\\Origin64.exe")
            rv, rp = args.register_exe.split("=", 1)
            reg_pair = (rv.strip(), rp.strip())

        if args.show or (args.version is None and args.exe is None and args.strict is None and reg_pair is None):
            cur = get_origin_target()
            print(json.dumps(cur, indent=2, ensure_ascii=False))
            return 0

        updated = set_origin_target(
            version=args.version,
            exe_path=args.exe,
            strict_version_check=args.strict,
            register_known=reg_pair,
        )
        print(json.dumps(updated, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "from-mpl":
        out_opju = Path(args.out).resolve()
        is_restyle = args.mode in avail_styles
        ref_png = None if is_restyle else out_opju.with_name(out_opju.stem + "_mpl_ref.png")
        ir, ref_saved = extract_figure_ir_from_script(args.script, ref_png_path=ref_png, dpi=args.dpi)
        if is_restyle:
            ir = apply_style_overlay(ir, args.mode, args.preset or "auto", recolor=bool(args.recolor))
        use_auto = bool(args.auto_layout or is_restyle)
        sess = OriginSession(
            visible=True,
            persistent=True,
            origin_version=args.origin_version,
            origin_exe=args.origin_exe,
        )
        try:
            res = render_figure_ir(
                ir,
                out_opju,
                out_opju.with_suffix(".png"),
                dpi=args.dpi,
                session=sess,
                auto_layout=use_auto,
            )
        finally:
            sess.close(exit_origin=False)
        ver = verify_render_result(res.get("effective_ir", ir), res, ref_png_path=None if is_restyle else ref_saved)
        print(
            json.dumps(
                {
                    "opju": res["opju_path"],
                    "png": res["png_path"],
                    "origin_version": res.get("origin_version"),
                    "auto_healed_actions": res.get("auto_healed_actions", []),
                    "verification": ver,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if ver["passed"] else 1

    if args.cmd == "from-spec":
        out_opju = Path(args.out).resolve()
        ir = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
        if args.style != "none":
            ir = apply_style_overlay(ir, args.style, args.preset, recolor=bool(args.recolor))
        sess = OriginSession(
            visible=True,
            persistent=True,
            origin_version=args.origin_version,
            origin_exe=args.origin_exe,
        )
        try:
            res = render_figure_ir(
                ir,
                out_opju,
                out_opju.with_suffix(".png"),
                dpi=args.dpi,
                session=sess,
                auto_layout=True,
            )
        finally:
            sess.close(exit_origin=False)
        ver = verify_render_result(res.get("effective_ir", ir), res)
        print(
            json.dumps(
                {
                    "opju": res["opju_path"],
                    "png": res["png_path"],
                    "origin_version": res.get("origin_version"),
                    "auto_healed_actions": res.get("auto_healed_actions", []),
                    "verification": ver,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.cmd == "templates":
        if args.action == "build":
            sess = OriginSession(
                visible=True,
                persistent=True,
                origin_version=args.origin_version,
                origin_exe=args.origin_exe,
            )
            try:
                built = build_builtin_templates(sess)
            finally:
                sess.close(exit_origin=False)
            print(json.dumps(built, indent=2, ensure_ascii=False))
        else:
            from .session import TEMPLATES_DIR

            idx = TEMPLATES_DIR / "index.json"
            print(idx.read_text(encoding="utf-8") if idx.is_file() else "[]")
        return 0

    if args.cmd == "snapshot":
        sess = OriginSession(visible=True, persistent=True).connect()
        try:
            snap = sess.snapshot_graph(args.graph)
            Path(args.out).write_text(json.dumps(snap, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print("Saved snapshot:", args.out)
        finally:
            sess.close()
        return 0

    if args.cmd == "diff":
        before = json.loads(Path(args.before_json).read_text(encoding="utf-8"))
        sess = OriginSession(visible=True, persistent=True).connect()
        try:
            after = sess.snapshot_graph(args.graph)
            changes = diff_snapshots(before, after)
            if args.learn and changes:
                h = load_habits()
                h.setdefault("learned_properties", {})[args.learn] = changes
                save_habits(h)
            print(json.dumps(changes, indent=2, ensure_ascii=False))
        finally:
            sess.close()
        return 0

    if args.cmd == "habits":
        h = load_habits()
        if args.add_rule:
            if args.add_rule not in h.setdefault("user_rules", []):
                h["user_rules"].append(args.add_rule)
                save_habits(h)
        print(json.dumps(h, indent=2, ensure_ascii=False))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
