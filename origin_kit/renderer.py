"""Origin renderer & native .otpu template builder from normalized FigureIR (v1.1).

Supports:
  - Line, Scatter, Line+Symbol, Errorbars (with capsize), Grouped & Stacked Columns
  - Shaded Confidence / Envelope Bands (`kind='band'`, 2-curve `-pfv 8` native fill)
  - Contiguous Numeric Histograms + Curve Overlays (`kind='histogram'`, exact-edge step fill)
  - Dual-Y Axes (`is_twin_right=True`, native `layadd type:=righty;` + colored `yr` title + cross-layer legends)
  - Zoom Insets (`is_inset=True`, opaque white layer background + parent zoom indicator box)
  - Automatic LaTeX ($...$) to Origin Rich-Text Escape translation (`\\+(...)`, `\\-(...)`, `\\i(...)`, Greek)
  - Smart Legend Collision Avoidance & Canvas Edge Clipping Auto-Heal
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import originpro as op
from originpro.utils import ocolor

from .auto_layout import avoid_legend_collisions_in_ir, heal_canvas_clipping
from .latex_to_origin import latex_to_origin
from .session import KIT_ROOT, TEMPLATES_DIR, OriginSession, load_habits, quantize_half_pt

ORIGIN_PT_SCALE = 1000.0 / 576.0


def _to_origin_font_pt(true_pt: float) -> float:
    return quantize_half_pt(float(true_pt) * ORIGIN_PT_SCALE)


def _to_origin_size(true_pt: float) -> float:
    return round(float(true_pt) * ORIGIN_PT_SCALE, 3)


MPL_MARKER_TO_ORIGIN: dict[str, int] = {
    "s": 1,
    "o": 2,
    "^": 3,
    "v": 4,
    "D": 5,
    "d": 5,
    "+": 6,
    "x": 7,
    "<": 15,
    ">": 16,
    "h": 17,
    "H": 17,
    "*": 18,
    "p": 19,
}

MPL_LINESTYLE_TO_ORIGIN: dict[str, int] = {
    "-": 1,
    "solid": 1,
    "--": 2,
    "dashed": 2,
    ":": 3,
    "dotted": 3,
    "-.": 4,
    "dashdot": 4,
}


def _esc_lt(text: str) -> str:
    return str(text).replace('"', '\\"').replace("\r", "").replace("\n", "\\r\\n")


def _format_lt_text(text: str, bold: bool = False, italic: bool = False) -> str:
    rich = latex_to_origin(str(text))
    s = _esc_lt(rich)
    if italic and "\\i(" not in s:
        s = f"\\i({s})"
    if bold and "\\b(" not in s:
        s = f"\\b({s})"
    return s


def json_clone(obj: Any) -> Any:
    return json.loads(json.dumps(obj))


def list_available_styles() -> list[str]:
    """Return all registered journal/presentation style names from habits.json."""
    habits = load_habits()
    return list(habits.get("styles", {}).keys())


def _normalize_panel_label_text(raw_text: str, case: str | None, parens: bool) -> str:
    s = str(raw_text).strip()
    if len(s) >= 3 and s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    elif len(s) >= 2 and s.endswith(")") and not s.startswith("("):
        s = s[:-1].strip()
    if case == "upper":
        s = s.upper()
    elif case == "lower":
        s = s.lower()
    if parens and s:
        s = f"({s})"
    return s


def apply_style_overlay(
    ir: dict[str, Any],
    style_name: str,
    preset_name: str | None = None,
    recolor: bool = False,
) -> dict[str, Any]:
    """Overlay an international journal or PPT style (e.g., 'science', 'nature', 'acs', 'wiley', 'elsevier', 'ppt')."""
    habits = load_habits()
    styles = habits.get("styles", {})
    if style_name not in styles:
        raise ValueError(f"Unknown style {style_name!r}; available: {list(styles.keys())}")
    st = styles[style_name]
    out = json_clone(ir)

    presets = st.get("presets", {})
    panels = out.get("panels", [])
    primary_panels = [p for p in panels if not p.get("is_twin_right") and not p.get("is_inset")]
    panels_with_twin = {int(p["twin_of"]) for p in panels if p.get("is_twin_right") and p.get("twin_of") is not None}

    chosen_preset = preset_name
    if chosen_preset == "auto" or (chosen_preset is None and not out.get("page_width_in")):
        n_prim = len(primary_panels)
        if n_prim <= 1:
            chosen_preset = "1col"
        elif n_prim == 2:
            chosen_preset = "1x2" if "1x2" in presets else "1col"
        elif n_prim == 3:
            chosen_preset = "1x3" if "1x3" in presets else ("2x2" if "2x2" in presets else "1col")
        else:
            chosen_preset = "2x2" if "2x2" in presets else "1col"

    if chosen_preset and chosen_preset in presets:
        pr = presets[chosen_preset]
        out["page_width_in"] = pr["page_width_in"]
        out["page_height_in"] = pr["page_height_in"]
        if "layer_box_pct" in pr and len(primary_panels) == 1:
            primary_panels[0]["box_pct"] = list(pr["layer_box_pct"])
        elif "grid" in pr and len(primary_panels) > 1:
            rows, cols = pr["grid"]
            ml, mt, mr, mb = pr["margins_pct"]
            gx, gy = pr["gaps_pct"]
            cell_w = (100.0 - ml - mr - gx * (cols - 1)) / cols
            cell_h = (100.0 - mt - mb - gy * (rows - 1)) / rows
            for idx, pan in enumerate(primary_panels[: rows * cols]):
                r, c = divmod(idx, cols)
                pan["box_pct"] = [
                    round(ml + c * (cell_w + gx), 3),
                    round(mt + r * (cell_h + gy), 3),
                    round(cell_w, 3),
                    round(cell_h, 3),
                ]
        # Keep twin_right panels locked to their parent's updated box_pct
        for pan in panels:
            if pan.get("is_twin_right") and pan.get("twin_of") is not None:
                base_idx = int(pan["twin_of"])
                if 0 <= base_idx < len(panels):
                    pan["box_pct"] = list(panels[base_idx]["box_pct"])

    palette = st.get("palette", ["#CB0505", "#00559C", "#231F20"])
    lbl_case = st.get("panel_label_case")
    lbl_parens = bool(st.get("panel_label_parens", False))
    lbl_inside = bool(st.get("panel_label_inside", True))
    default_pos = [0.04, 0.94] if lbl_inside else [-0.19, 1.07]
    lbl_pos = st.get("panel_label_pos") or default_pos

    for pi, pan in enumerate(panels):
        pan["font"] = st["font"]
        if not pan.get("is_twin_right"):
            pan["axis_color"] = st["axis_color"]
            # Also clear inherited xlabel/ylabel semantic colors on non-twin panels so journal axis_color applies cleanly
            if pi not in panels_with_twin:
                pan["y_axis_color"] = st["axis_color"]
                pan["xlabel_color"] = st["axis_color"]
                pan["ylabel_color"] = st["axis_color"]
        pan["frame_closed"] = st["frame_closed"]
        pan["frame_thickness_pt"] = st["frame_thickness_pt"]
        pan["tick_direction"] = st["tick_direction"]
        pan["opposite_ticks"] = st["opposite_ticks"]
        pan["minor_ticks"] = st["minor_ticks"]
        pan["x_minor_ticks"] = st["minor_ticks"]
        pan["y_minor_ticks"] = st["minor_ticks"]
        pan["xb_pos"] = None
        pan["yl_pos"] = None
        pan["major_tick_length_pt"] = st["major_tick_length_pt"]
        pan["minor_tick_length_pt"] = st["minor_tick_length_pt"]
        pan["title_size_pt"] = st["title_size_pt"]
        pan["title_bold"] = st["title_bold"]
        pan["tick_label_size_pt"] = st["tick_label_size_pt"]
        pan["tick_label_bold"] = st["tick_label_bold"]
        if pan.get("legend"):
            pan["legend"]["font_size_pt"] = st["legend_size_pt"]
            pan["legend"]["frame"] = st["legend_frame"]
        can_recolor_panel = bool(recolor and not pan.get("is_twin_right") and pi not in panels_with_twin)
        for si, ser in enumerate(pan.get("series", [])):
            pal_col = palette[si % len(palette)]
            if can_recolor_panel:
                ser["color"] = pal_col
                mfc = str(ser.get("marker_face_color", "")).lower()
                if mfc not in ("none", "transparent", ""):
                    ser["marker_face_color"] = pal_col
                if ser.get("kind") in ("column", "stacked_column", "histogram"):
                    ser["edge_color"] = st.get("bar_edge_color", st["axis_color"])
                if ser.get("kind") == "band":
                    ser["edge_color"] = pal_col
                elif ser.get("marker_edge_color") and str(ser["marker_edge_color"]).lower() not in ("none", "transparent", ""):
                    # Keep dark edge for distinct contrast on filled markers only if originally dark
                    if str(ser["marker_edge_color"]).lower() not in ("#000000", "#111111", "#1a1a1a", "#231f20"):
                        ser["marker_edge_color"] = pal_col
                if ser.get("errorbar_color") and str(ser["errorbar_color"]).lower() not in ("#000000", "#111111", "#1a1a1a", "#231f20"):
                    ser["errorbar_color"] = pal_col
            elif ser.get("auto_color", False) or not ser.get("color"):
                ser["color"] = pal_col
            if ser.get("use_style_widths", False):
                ser["line_width_pt"] = st["line_width_pt"]
                ser["symbol_size_pt"] = st["symbol_size_pt"]
        if not pan.get("is_inset"):
            for ann in pan.get("annotations", []):
                if ann.get("is_panel_label"):
                    ann["font_size_pt"] = st["panel_label_size_pt"]
                    ann["bold"] = st["panel_label_bold"]
                    ann["text"] = _normalize_panel_label_text(ann.get("text", ""), lbl_case, lbl_parens)
                    ann["coords"] = "axes_frac"
                    ann["x"] = float(lbl_pos[0])
                    ann["y"] = float(lbl_pos[1])
    out["applied_style"] = style_name
    out["applied_preset"] = chosen_preset
    return out


def render_figure_ir(
    ir: dict[str, Any],
    out_opju: str | Path,
    out_png: str | Path | None = None,
    dpi: int = 600,
    session: OriginSession | None = None,
    reset_first: bool = True,
    auto_layout: bool = False,
    heal_clipping: bool = True,
) -> dict[str, Any]:
    """Render a FigureIR dict into an editable Origin .opju project and high-res .png."""
    own_session = session is None
    sess = session or OriginSession(visible=True, persistent=True)
    sess.connect()

    work_ir = json_clone(ir)
    auto_actions: list[str] = []
    if auto_layout:
        auto_actions.extend(avoid_legend_collisions_in_ir(work_ir))

    out_opju_path = Path(out_opju).resolve()
    out_opju_path.parent.mkdir(parents=True, exist_ok=True)
    out_png_path = Path(out_png).resolve() if out_png else out_opju_path.with_suffix(".png")
    out_png_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        if reset_first:
            sess.reset_project()

        page_w_in = float(work_ir.get("page_width_in", 3.5))
        page_h_in = float(work_ir.get("page_height_in", 2.8))
        pw = int(round(page_w_in * 1000))
        ph = int(round(page_h_in * 1000))

        graph_title = str(work_ir.get("name", "Fig1"))
        g = op.new_graph(graph_title)
        g.activate()
        # Eliminate Origin's default 30% white gap between connecting lines and symbols when supported
        line_gap_cmd = "system.symbol.lineGap=0; " if sess.version_profile.get("supports_symbol_line_gap", True) else ""
        sess.exec_lt(f"{line_gap_cmd}page.unit=0; page.width={pw}; page.height={ph};")

        panels = work_ir.get("panels", [])
        # Mark base panels that have a twin_right child so they don't draw a conflicting right spine
        panels_with_twin = {int(p["twin_of"]) for p in panels if p.get("is_twin_right") and p.get("twin_of") is not None}
        created_layers: list[Any] = []

        for pi, pan in enumerate(panels):
            gl = _render_panel(
                sess,
                g,
                pi,
                pan,
                created_layers=created_layers,
                first_layer_unused=(pi == 0),
                has_twin_child=(pi in panels_with_twin),
            )
            created_layers.append(gl)

        # Final geometry lock + 1:1 physical point scaling + exact title positions + cross-layer legends
        g.activate()
        sess.exec_lt(f"page.unit=0; page.width={pw}; page.height={ph};")
        for li, (gl, pan) in enumerate(zip(created_layers, panels)):
            box = pan.get("box_pct", [18.0, 6.0, 76.0, 76.0])
            gl.activate()
            sess.exec_lt(f"page.active={li + 1};")
            if pan.get("is_twin_right"):
                # Linked right-Y layers created via `layadd type:=righty` measure geometry in % of parent layer (0,0,100,100)!
                sess.exec_lt("layer.left=0; layer.top=0; layer.width=100; layer.height=100; layer.fixed=1; layer.factor=1;")
            else:
                sess.exec_lt(
                    f"layer.left={box[0]:.4f}; layer.top={box[1]:.4f}; "
                    f"layer.width={box[2]:.4f}; layer.height={box[3]:.4f}; "
                    "layer.fixed=1; layer.factor=1;"
                )
            _apply_axis_limits(sess, pan)
            tpt = _to_origin_font_pt(float(pan.get("title_size_pt", 7.5)))
            lpt = _to_origin_font_pt(float(pan.get("tick_label_size_pt", 7.0)))
            if pan.get("is_twin_right"):
                sess.exec_lt(f"layer.y2.label.pt={lpt}; yr.fsize={tpt};")
            else:
                sess.exec_lt(f"layer.x.label.pt={lpt}; layer.y.label.pt={lpt}; xb.fsize={tpt}; yl.fsize={tpt};")
                xb_pos = pan.get("xb_pos")
                if xb_pos and len(xb_pos) == 2 and pan.get("xlabel"):
                    sess.exec_lt(f"xb.x={float(xb_pos[0])}; xb.y={float(xb_pos[1])};")
                yl_pos = pan.get("yl_pos")
                if yl_pos and len(yl_pos) == 2 and pan.get("ylabel"):
                    sess.exec_lt(f"yl.x={float(yl_pos[0])}; yl.y={float(yl_pos[1])};")

            # Configure legends AFTER all layers & plots exist so cross-layer `\l(2.1)` references resolve!
            _configure_legend(sess, gl, li, pan)

        sess.exec_lt("doc -uw;")

        export_w_px = int(round(page_w_in * dpi))
        if out_png_path.exists():
            out_png_path.unlink()
        g.save_fig(str(out_png_path), type="png", replace=True, width=export_w_px)
        if not out_png_path.is_file():
            raise RuntimeError(f"Origin silent export failure: {out_png_path}")

        if heal_clipping:
            clip_actions = heal_canvas_clipping(sess, g, work_ir, out_png_path, export_w_px)
            auto_actions.extend(clip_actions)

        op.save(str(out_opju_path))
        if not out_opju_path.is_file():
            raise RuntimeError(f"Origin failed to save .opju: {out_opju_path}")

        snap = sess.snapshot_graph(g.name)
        return {
            "graph_name": g.name,
            "opju_path": str(out_opju_path),
            "png_path": str(out_png_path),
            "export_width_px": export_w_px,
            "page_size_in": [page_w_in, page_h_in],
            "origin_version": sess.version_key,
            "org_ver": sess.org_ver,
            "auto_healed_actions": auto_actions,
            "effective_ir": work_ir,
            "snapshot": snap,
            "dismissed_dialogs": list(sess.watchdog.dismissed) if sess.watchdog else [],
        }
    finally:
        if own_session:
            sess.close(exit_origin=False)


def _render_panel(
    sess: OriginSession,
    g: Any,
    panel_idx: int,
    pan: dict[str, Any],
    created_layers: list[Any],
    first_layer_unused: bool,
    has_twin_child: bool,
) -> Any:
    series_list = pan.get("series", [])
    bar_series = [s for s in series_list if s.get("kind") in ("column", "stacked_column")]
    other_series = [s for s in series_list if s.get("kind") not in ("column", "stacked_column")]
    box = pan.get("box_pct", [18.0, 6.0, 76.0, 76.0])
    is_twin_right = bool(pan.get("is_twin_right", False))

    if is_twin_right:
        base_idx = int(pan.get("twin_of") or 0)
        base_gl = created_layers[base_idx] if 0 <= base_idx < len(created_layers) else g[0]
        base_gl.activate()
        sess.exec_lt(f"page.active={base_idx + 1}; layadd type:=righty;")
        gl = g[len(g) - 1]
    elif bar_series:
        gl = _create_bar_layer(sess, g, panel_idx, bar_series, first_layer_unused)
    else:
        gl = g[0] if first_layer_unused else g.add_layer()

    gl.activate()
    sess.exec_lt(f"page.active={panel_idx + 1};")
    if is_twin_right:
        sess.exec_lt("layer.left=0; layer.top=0; layer.width=100; layer.height=100; layer.fixed=1; layer.factor=1;")
    else:
        sess.exec_lt(
            f"layer.left={box[0]:.4f}; layer.top={box[1]:.4f}; "
            f"layer.width={box[2]:.4f}; layer.height={box[3]:.4f}; "
            "layer.fixed=1; layer.factor=1;"
        )

    if pan.get("is_inset"):
        # Opaque white fill so inset cleanly masks parent data/gridlines underneath
        sess.exec_lt(f"layer.color={ocolor('#FFFFFF')};")

    if other_series:
        _add_xy_and_band_series_to_layer(sess, gl, panel_idx, other_series)

    if is_twin_right:
        _style_twin_right_axes(sess, gl, pan)
    else:
        _style_panel_axes(sess, gl, panel_idx, pan, suppress_right_spine=has_twin_child)

    for rl in pan.get("ref_lines", []):
        _add_ref_line(sess, gl, rl, pan)

    for ann in pan.get("annotations", []):
        _add_annotation(sess, gl, ann, pan)

    sess.exec_lt("doc -uw;")
    return gl


def _create_bar_layer(
    sess: OriginSession,
    g: Any,
    panel_idx: int,
    bar_series: list[dict[str, Any]],
    first_layer_unused: bool,
) -> Any:
    wb = op.new_book("w", f"Bar{panel_idx + 1}")
    ws = wb[0]
    raw_cats = bar_series[0].get("x_labels") or [str(v) for v in bar_series[0].get("x", [])]
    x_cats = [latex_to_origin(str(c)) for c in raw_cats]
    ws.from_list(0, x_cats, "Category")

    is_stacked = any(s.get("kind") == "stacked_column" for s in bar_series)
    col_axes = ["X"]
    col_idx = 1
    for s in bar_series:
        label = latex_to_origin(str(s.get("label") or f"Series {col_idx}"))
        ws.from_list(col_idx, [float(v) if v is not None else math.nan for v in s["y"]], label)
        col_axes.append("Y")
        col_idx += 1
        yerr = s.get("yerr")
        if yerr and any(v is not None and float(v) > 0 for v in yerr):
            ws.from_list(col_idx, [float(v) if v is not None else 0.0 for v in yerr], f"{label}_err")
            col_axes.append("E")
            col_idx += 1

    ws.cols_axis("".join(col_axes))
    rng = ws.lt_range()
    plot_code = 213 if is_stacked else 203
    col_list_str = ",".join(str(i) for i in range(1, col_idx + 1))

    anchor = g[0] if first_layer_unused else g[len(g) - 1]
    anchor.activate()
    sess.exec_lt(f"plotxy iy:={rng}!({col_list_str}) plot:={plot_code};")

    if first_layer_unused and len(g) > 1 and len(g[0].plot_list()) == 0:
        g[0].destroy()

    gl = g[len(g) - 1]
    gl.activate()
    sess.exec_lt("layer -gu;")

    plots = gl.plot_list()
    p_cursor = 0
    for s in bar_series:
        if p_cursor >= len(plots):
            break
        pb = plots[p_cursor]
        p_cursor += 1
        fill_hex = s.get("color") or "#EA644B"
        edge_hex = s.get("edge_color") or "#231F20"
        gap_pct = int(round(float(s.get("bar_gap_pct", 45))))
        pb.color = fill_hex
        sess.exec_lt(f"set {pb.name} -c {ocolor(fill_hex)};")
        sess.exec_lt(f"set {pb.name} -cf {ocolor(fill_hex)};")
        sess.exec_lt(f"set {pb.name} -eo {ocolor(edge_hex)};")
        sess.exec_lt(f"set {pb.name} -vg {gap_pct};")

        yerr = s.get("yerr")
        if yerr and any(v is not None and float(v) > 0 for v in yerr) and p_cursor < len(plots):
            pe = plots[p_cursor]
            p_cursor += 1
            ew = _to_origin_size(float(s.get("errorbar_width_pt", 0.6)))
            cap_pt = float(s.get("errorbar_cap_pt", 5.0))
            erwc = round(cap_pt * 0.80, 2)
            ec = s.get("errorbar_color") or edge_hex
            sess.exec_lt(f"set {pe.name} -erw {ew:.2f};")
            sess.exec_lt(f"set {pe.name} -erwc {erwc:.2f};")
            sess.exec_lt(f"set {pe.name} -c {ocolor(ec)};")
    return gl


def _add_xy_and_band_series_to_layer(
    sess: OriginSession,
    gl: Any,
    panel_idx: int,
    series_list: list[dict[str, Any]],
) -> None:
    wb = op.new_book("w", f"Data{panel_idx + 1}")
    ws = wb[0]
    col = 0
    col_types: list[str] = []

    build_ops: list[tuple[str, tuple[int, ...], dict[str, Any]]] = []
    for si, s in enumerate(series_list):
        kind = s.get("kind", "line")
        raw_lbl = str(s.get("label") or "")
        label = "" if raw_lbl.startswith("_") else latex_to_origin(raw_lbl)

        if kind == "band":
            xs = [float(v) for v in s["x"]]
            ylo = [float(v) for v in s.get("y_low", s.get("y", []))]
            yhi = [float(v) for v in s.get("y_high", ylo)]
            ws.from_list(col, xs, f"BX{si + 1}")
            ws.from_list(col + 1, ylo, label)
            ws.from_list(col + 2, yhi, "")
            col_types.extend(["X", "Y", "Y"])
            build_ops.append(("band", (col, col + 1, col + 2), s))
            col += 3
            continue

        if kind == "histogram":
            bins = s.get("bins") or []
            hx: list[float] = []
            hy_bot: list[float] = []
            hy_top: list[float] = []
            for b in bins:
                xL, xR, h = float(b[0]), float(b[1]), float(b[2])
                hx.extend([xL, xL, xR, xR])
                hy_bot.extend([0.0, 0.0, 0.0, 0.0])
                hy_top.extend([0.0, h, h, 0.0])
            ws.from_list(col, hx, f"HX{si + 1}")
            ws.from_list(col + 1, hy_bot, label)
            ws.from_list(col + 2, hy_top, "")
            col_types.extend(["X", "Y", "Y"])
            build_ops.append(("histogram", (col, col + 1, col + 2), s))
            col += 3
            continue

        xs = [float(v) if v is not None else math.nan for v in s["x"]]
        ys = [float(v) if v is not None else math.nan for v in s["y"]]
        ws.from_list(col, xs, f"X{si + 1}")
        col_types.append("X")
        x_idx = col
        col += 1

        ws.from_list(col, ys, label)
        col_types.append("Y")
        y_idx = col
        col += 1

        err_idx = -1
        yerr = s.get("yerr")
        if yerr and any(v is not None and float(v) > 0 for v in yerr):
            ws.from_list(col, [float(v) if v is not None else 0.0 for v in yerr], f"{label}_err")
            col_types.append("E")
            err_idx = col
            col += 1

        build_ops.append(("xy", (x_idx, y_idx, err_idx), s))

    ws.cols_axis("".join(col_types))
    gl.activate()

    for op_kind, idxs, s in build_ops:
        if op_kind == "band":
            cx, c_lo, c_hi = idxs
            p_lo = gl.add_plot(ws, coly=c_lo, colx=cx, type="l")
            p_hi = gl.add_plot(ws, coly=c_hi, colx=cx, type="l")
            fill_hex = s.get("color") or "#F5CACA"
            edge_hex = s.get("edge_color") or fill_hex
            fc_code = ocolor(fill_hex)
            for flag_cmd in ("-pfv 8", "-pf 1", "-pfn 1", f"-cf {fc_code}"):
                sess.exec_lt(f"set {p_lo.name} {flag_cmd};")
            p_lo.color = edge_hex
            p_hi.color = edge_hex
            ew = _to_origin_size(float(s.get("edge_width_pt", 0.15)))
            p_lo.set_float("line.width", ew)
            p_hi.set_float("line.width", ew)

        elif op_kind == "histogram":
            cx, c_bot, c_top = idxs
            before_cnt = len(gl.plot_list())
            p_bot = gl.add_plot(ws, coly=c_bot, colx=cx, type="l")
            p_top = gl.add_plot(ws, coly=c_top, colx=cx, type="l")
            k1, k2 = before_cnt + 1, before_cnt + 2
            sess.exec_lt(f"layer.plot{k1}.line.sortx=0; layer.plot{k2}.line.sortx=0;")
            fill_hex = s.get("color") or "#9CD6FF"
            edge_hex = s.get("edge_color") or "#231F20"
            fc_code = ocolor(fill_hex)
            for flag_cmd in ("-pfv 8", "-pf 1", "-pfn 1", f"-cf {fc_code}"):
                sess.exec_lt(f"set {p_bot.name} {flag_cmd};")
            ew = _to_origin_size(float(s.get("edge_width_pt", 0.6)))
            p_bot.color = edge_hex
            p_top.color = edge_hex
            p_bot.set_float("line.width", ew)
            p_top.set_float("line.width", ew)

        else:
            x_idx, y_idx, err_idx = idxs
            kind = s.get("kind", "line")
            type_ch = "s" if kind == "scatter" else ("y" if kind == "line_symbol" else "l")
            kwargs: dict[str, Any] = {"coly": y_idx, "colx": x_idx, "type": type_ch}
            if err_idx >= 0:
                kwargs["colyerr"] = err_idx
            p = gl.add_plot(ws, **kwargs)
            _style_xy_plot(sess, gl, p, s, type_ch, has_err=(err_idx >= 0))


def _style_xy_plot(
    sess: OriginSession,
    gl: Any,
    p: Any,
    s: dict[str, Any],
    type_ch: str,
    has_err: bool,
) -> None:
    color_hex = s.get("color") or "#CB0505"
    p.color = color_hex

    if type_ch in ("l", "y"):
        lw = _to_origin_size(float(s.get("line_width_pt", 1.0)))
        p.set_float("line.width", lw)
        ls_str = str(s.get("line_style", "-"))
        lt_0based = {"-": 0, "solid": 0, "--": 1, "dashed": 1, ":": 2, "dotted": 2, "-.": 3, "dashdot": 3}.get(ls_str, 0)
        if lt_0based != 0:
            sess.exec_lt(f"set {p.name} -d {lt_0based};")

    if type_ch in ("s", "y"):
        mk_raw = s.get("marker", "o")
        mk_code = int(mk_raw) if isinstance(mk_raw, int) else MPL_MARKER_TO_ORIGIN.get(str(mk_raw), 2)
        sym_size = _to_origin_size(float(s.get("symbol_size_pt", 5.0)))
        p.symbol_kind = mk_code
        p.symbol_size = sym_size

        face_hex = s.get("marker_face_color", color_hex)
        edge_hex = s.get("marker_edge_color", color_hex)
        hollow = str(face_hex).lower() in ("none", "transparent", "")
        raw_ms = max(1.5, float(s.get("symbol_size_pt", 5.0)))
        mew_pt = float(s.get("marker_edge_width_pt", 0.65))
        auto_kh = max(16, min(36, int(round(mew_pt / raw_ms * 145.0))))
        kh = int(s.get("symbol_edge_thickness_pct", auto_kh))

        if hollow:
            ec = edge_hex if str(edge_hex).lower() not in ("none", "") else color_hex
            sess.exec_lt(f"set {p.name} -kf 3;")
            sess.exec_lt(f"set {p.name} -c {ocolor(ec)};")
            sess.exec_lt(f"set {p.name} -kh {kh};")
        elif edge_hex and str(edge_hex).lower() not in ("none", "") and edge_hex.lower() != face_hex.lower():
            sess.exec_lt(f"set {p.name} -kf 1;")
            sess.exec_lt(f"set {p.name} -csf {ocolor(face_hex)};")
            sess.exec_lt(f"set {p.name} -cse {ocolor(edge_hex)};")
            sess.exec_lt(f"set {p.name} -kh {kh};")
        else:
            sess.exec_lt(f"set {p.name} -kf 0;")
            sess.exec_lt(f"set {p.name} -c {ocolor(face_hex)};")

    if has_err:
        plots = gl.plot_list()
        if len(plots) >= 2:
            pe = plots[-1]
            ew = _to_origin_size(float(s.get("errorbar_width_pt", 0.6)))
            cap_pt = float(s.get("errorbar_cap_pt", 5.0))
            erwc = round(cap_pt * 0.80, 2)
            ec = s.get("errorbar_color") or s.get("marker_edge_color") or color_hex
            if str(ec).lower() in ("none", ""):
                ec = color_hex
            sess.exec_lt(f"set {pe.name} -erw {ew:.2f};")
            sess.exec_lt(f"set {pe.name} -erwc {erwc:.2f};")
            sess.exec_lt(f"set {pe.name} -c {ocolor(ec)};")


def _apply_axis_limits(sess: OriginSession, pan: dict[str, Any]) -> None:
    xlim = pan.get("xlim")
    ylim = pan.get("ylim")
    is_twin = bool(pan.get("is_twin_right", False))
    cmds: list[str] = []
    if xlim and len(xlim) == 2 and xlim[0] is not None and xlim[1] is not None:
        cmds.append(f"layer.x.from={float(xlim[0])}; layer.x.to={float(xlim[1])};")
    if ylim and len(ylim) == 2 and ylim[0] is not None and ylim[1] is not None:
        cmds.append(f"layer.y.from={float(ylim[0])}; layer.y.to={float(ylim[1])};")
        if is_twin:
            cmds.append(f"layer.y2.from={float(ylim[0])}; layer.y2.to={float(ylim[1])};")
    if pan.get("x_inc") and not is_twin:
        cmds.append(f"layer.x.inc={float(pan['x_inc'])};")
    if pan.get("x_first_tick") is not None and not is_twin:
        cmds.append(f"layer.x.firstTick={float(pan['x_first_tick'])};")
    if pan.get("y_inc"):
        cmds.append(f"layer.y.inc={float(pan['y_inc'])};")
        if is_twin:
            cmds.append(f"layer.y2.inc={float(pan['y_inc'])};")
    if pan.get("y_first_tick") is not None:
        cmds.append(f"layer.y.firstTick={float(pan['y_first_tick'])};")
        if is_twin:
            cmds.append(f"layer.y2.firstTick={float(pan['y_first_tick'])};")
    if cmds:
        sess.exec_lt(" ".join(cmds))


def _style_twin_right_axes(sess: OriginSession, gl: Any, pan: dict[str, Any]) -> None:
    """Style a `layadd type:=righty;` Dual-Y right-hand overlay layer."""
    gl.activate()
    font = pan.get("font", "Arial")
    y_col = ocolor(pan.get("y_axis_color") or pan.get("axis_color") or "#00559C")
    yl_col = ocolor(pan.get("ylabel_color") or pan.get("y_axis_color") or "#00559C")
    thick = _to_origin_size(float(pan.get("frame_thickness_pt", 0.6)))
    y_minor = int(pan.get("y_minor_ticks", pan.get("minor_ticks", 1)))
    tick_dir = pan.get("tick_direction", "in")
    maj_len = _to_origin_size(float(pan.get("major_tick_length_pt", 4.0)))
    min_len = _to_origin_size(float(pan.get("minor_tick_length_pt", 2.2)))

    tmask = 0 if tick_dir == "none" else ((2 + (8 if y_minor > 0 else 0)) if tick_dir == "out" else (1 + (4 if y_minor > 0 else 0)))
    y_scale_code = 2 if pan.get("yscale") == "log" else 0
    sess.exec_lt(f"layer.y.type={y_scale_code}; layer.y2.type={y_scale_code};")
    _apply_axis_limits(sess, pan)

    sess.exec_lt(
        f"layer.y2.showGrids=0; layer.y.showGrids=0; "
        f"layer.y2.minorticks={y_minor}; layer.y2.ticks={tmask}; "
        f"layer.y2.thickness={thick}; layer.y2.tickThickness={thick}; layer.y2.mtickThickness={thick}; "
        f"layer.y2.tickLength={maj_len}; layer.y2.mtickLength={min_len}; "
        f"layer.y2.color={y_col}; layer.y2.label.color={y_col};"
    )
    tick_pt = _to_origin_font_pt(float(pan.get("tick_label_size_pt", 7.0)))
    tick_bold = 1 if pan.get("tick_label_bold", False) else 0
    sess.exec_lt(f"layer.y2.label.pt={tick_pt}; layer.y2.label.bold={tick_bold};")

    y_dec = pan.get("y_dec_places")
    if y_dec is not None:
        sess.exec_lt(f"layer.y2.label.numFormat=1; layer.y2.decPlaces={int(y_dec)}; layer.y2.label.decPlaces={int(y_dec)};")

    title_pt = _to_origin_font_pt(float(pan.get("title_size_pt", 7.5)))
    title_bold = bool(pan.get("title_bold", False))
    ylab = _format_lt_text(pan.get("ylabel", ""), bold=title_bold)
    sess.exec_lt(f'yr.text$="{ylab}"; yr.fsize={title_pt}; yr.font$=font("{font}"); yr.color={yl_col};')


def _style_panel_axes(
    sess: OriginSession,
    gl: Any,
    panel_idx: int,
    pan: dict[str, Any],
    suppress_right_spine: bool = False,
) -> None:
    gl.activate()
    font = pan.get("font", "Arial")
    x_col = ocolor(pan.get("axis_color", "#231F20"))
    y_col = ocolor(pan.get("y_axis_color") or pan.get("axis_color", "#231F20"))
    xl_col = ocolor(pan.get("xlabel_color") or pan.get("axis_color", "#231F20"))
    yl_col = ocolor(pan.get("ylabel_color") or pan.get("y_axis_color") or pan.get("axis_color", "#231F20"))

    frame_closed = bool(pan.get("frame_closed", True))
    thick = _to_origin_size(float(pan.get("frame_thickness_pt", 0.6)))
    default_minor = int(pan.get("minor_ticks", 1))
    x_minor_raw = int(pan.get("x_minor_ticks", default_minor))
    y_minor = int(pan.get("y_minor_ticks", default_minor))
    tick_dir = pan.get("tick_direction", "in")
    opp_ticks = bool(pan.get("opposite_ticks", False))
    maj_len = _to_origin_size(float(pan.get("major_tick_length_pt", 4.0)))
    min_len = _to_origin_size(float(pan.get("minor_tick_length_pt", 2.2)))

    has_bars = any(s.get("kind") in ("column", "stacked_column") for s in pan.get("series", []))
    x_minor = 0 if has_bars else x_minor_raw

    def _tick_mask(minor_cnt: int) -> int:
        if tick_dir == "none":
            return 0
        if tick_dir == "out":
            return 2 + (8 if minor_cnt > 0 else 0)
        return 1 + (4 if minor_cnt > 0 else 0)

    x_tmask = (2 if tick_dir == "out" else (0 if tick_dir == "none" else 1)) if has_bars else _tick_mask(x_minor)
    y_tmask = _tick_mask(y_minor)

    x_opp_flag = 1 if frame_closed else 0
    y_opp_flag = 0 if suppress_right_spine else (1 if frame_closed else 0)
    x_opp_tmask = x_tmask if (frame_closed and opp_ticks) else 0
    y_opp_tmask = y_tmask if (y_opp_flag and opp_ticks) else 0
    # In Origin 2023, layer.x2/y2.showAxes=3 is REQUIRED to draw ticks on opposite spines (showAxes=1 draws spine line only).
    x_opp_show_axes = 3 if (frame_closed and opp_ticks) else (1 if frame_closed else 0)
    y_opp_show_axes = 3 if (y_opp_flag and opp_ticks) else (1 if y_opp_flag else 0)

    x_scale_code = 2 if pan.get("xscale") == "log" else 0
    y_scale_code = 2 if pan.get("yscale") == "log" else 0
    sess.exec_lt(f"layer.x.type={x_scale_code}; layer.y.type={y_scale_code};")

    _apply_axis_limits(sess, pan)

    sess.exec_lt(
        f"layer.x.opposite={x_opp_flag}; layer.y.opposite={y_opp_flag}; "
        f"layer.x.showGrids=0; layer.y.showGrids=0; "
        f"layer.x.showLabels=1; layer.y.showLabels=1; "
        f"layer.x.minorticks={x_minor}; layer.y.minorticks={y_minor}; "
        f"layer.x.ticks={x_tmask}; layer.y.ticks={y_tmask}; "
        f"layer.x2.showAxes={x_opp_show_axes}; layer.y2.showAxes={y_opp_show_axes}; "
        f"layer.x2.minorticks={x_minor}; layer.y2.minorticks={y_minor}; "
        f"layer.x2.ticks={x_opp_tmask}; layer.y2.ticks={y_opp_tmask}; "
        f"layer.x.thickness={thick}; layer.y.thickness={thick}; "
        f"layer.x2.thickness={thick}; layer.y2.thickness={thick}; "
        f"layer.x.tickThickness={thick}; layer.y.tickThickness={thick}; "
        f"layer.x2.tickThickness={thick}; layer.y2.tickThickness={thick}; "
        f"layer.x.mtickThickness={thick}; layer.y.mtickThickness={thick}; "
        f"layer.x2.mtickThickness={thick}; layer.y2.mtickThickness={thick}; "
        f"layer.x.tickLength={maj_len}; layer.y.tickLength={maj_len}; "
        f"layer.x2.tickLength={maj_len}; layer.y2.tickLength={maj_len}; "
        f"layer.x.mtickLength={min_len}; layer.y.mtickLength={min_len}; "
        f"layer.x2.mtickLength={min_len}; layer.y2.mtickLength={min_len}; "
        f"layer.x.color={x_col}; layer.y.color={y_col}; "
        f"layer.x2.color={x_col}; layer.y2.color={x_col};"
    )

    x_dec = pan.get("x_dec_places")
    y_dec = pan.get("y_dec_places")
    if x_dec is not None and not has_bars:
        sess.exec_lt(f"layer.x.label.numFormat=1; layer.x.decPlaces={int(x_dec)}; layer.x.label.decPlaces={int(x_dec)};")
    if y_dec is not None:
        sess.exec_lt(f"layer.y.label.numFormat=1; layer.y.decPlaces={int(y_dec)}; layer.y.label.decPlaces={int(y_dec)};")

    tick_pt = _to_origin_font_pt(float(pan.get("tick_label_size_pt", 7.0)))
    tick_bold = 1 if pan.get("tick_label_bold", False) else 0
    sess.exec_lt(
        f"layer.x.label.pt={tick_pt}; layer.y.label.pt={tick_pt}; "
        f"layer.x.label.bold={tick_bold}; layer.y.label.bold={tick_bold}; "
        f"layer.x.label.color={x_col}; layer.y.label.color={y_col}; "
        "layer.x.label.offsetV=18;"
    )

    x_custom = pan.get("x_custom_ticks")
    y_custom = pan.get("y_custom_ticks")
    if x_custom or y_custom:
        twb = op.new_book("w", f"Ticks{panel_idx + 1}")
        tws = twb[0]
        tr = tws.lt_range()
        c = 0
        lt_parts: list[str] = []
        if x_custom:
            tws.from_list(c, [float(p) for p, _ in x_custom], "xpos")
            tws.from_list(c + 1, [latex_to_origin(str(lbl)) for _, lbl in x_custom], "xlab")
            lt_parts.append(
                f"range _rxt={tr}!col({c + 1}); range _rxl={tr}!col({c + 2}); "
                "layer.x.ticksbydata$=_rxt; layer.x.label.dataset$=_rxl; layer.x.label.type=8;"
            )
            c += 2
        if y_custom:
            tws.from_list(c, [float(p) for p, _ in y_custom], "ypos")
            tws.from_list(c + 1, [latex_to_origin(str(lbl)) for _, lbl in y_custom], "ylab")
            lt_parts.append(
                f"range _ryt={tr}!col({c + 1}); range _ryl={tr}!col({c + 2}); "
                "layer.y.ticksbydata$=_ryt; layer.y.label.dataset$=_ryl; layer.y.label.type=8;"
            )
        gl.activate()
        sess.exec_lt(" ".join(lt_parts))
        _apply_axis_limits(sess, pan)

    title_pt = _to_origin_font_pt(float(pan.get("title_size_pt", 7.5)))
    title_bold = bool(pan.get("title_bold", False))
    xlab = _format_lt_text(pan.get("xlabel", ""), bold=title_bold)
    ylab = _format_lt_text(pan.get("ylabel", ""), bold=title_bold)
    sess.exec_lt(f'xb.text$="{xlab}"; xb.fsize={title_pt}; xb.font$=font("{font}"); xb.color={xl_col};')
    sess.exec_lt(f'yl.text$="{ylab}"; yl.fsize={title_pt}; yl.font$=font("{font}"); yl.color={yl_col};')
    if xlab:
        sess.set_and_verify_float(f"xb.fsize={title_pt};", "xb.fsize", title_pt)
    if ylab:
        sess.set_and_verify_float(f"yl.fsize={title_pt};", "yl.fsize", title_pt)


def _add_ref_line(sess: OriginSession, gl: Any, rl: dict[str, Any], pan: dict[str, Any]) -> None:
    gl.activate()
    xlim = pan.get("xlim") or [sess.get_float("layer.x.from") or 0.0, sess.get_float("layer.x.to") or 1.0]
    ylim = pan.get("ylim") or [sess.get_float("layer.y.from") or 0.0, sess.get_float("layer.y.to") or 1.0]
    if rl.get("kind") == "hline":
        y = float(rl["value"])
        x1, x2, y1, y2 = float(xlim[0]), float(xlim[1]), y, y
    elif rl.get("kind") == "vline":
        x = float(rl["value"])
        x1, x2, y1, y2 = x, x, float(ylim[0]), float(ylim[1])
    else:
        x1, y1, x2, y2 = float(rl["x1"]), float(rl["y1"]), float(rl["x2"]), float(rl["y2"])

    ln = gl.add_line(x1, y1, x2, y2)
    ln.color = rl.get("color", "#7F7F7F")
    ln.width = _to_origin_size(float(rl.get("line_width_pt", 0.6)))
    ls_code = MPL_LINESTYLE_TO_ORIGIN.get(str(rl.get("line_style", "--")), 2)
    lt_extra = f"{ln.name}.clip=0;"
    if ls_code != 1:
        lt_extra += f" {ln.name}.linetype={ls_code};"
    sess.exec_lt(lt_extra)


def _configure_legend(sess: OriginSession, gl: Any, layer_idx_0b: int, pan: dict[str, Any]) -> None:
    gl.activate()
    sess.exec_lt(f"page.active={layer_idx_0b + 1}; legend.show=0;")

    leg = pan.get("legend")
    if not leg or not leg.get("show", True):
        return

    # Support explicit cross-layer entries (`\l(1.1)`, `\l(2.1)`) OR automatic current-layer entries
    sym_tokens: list[tuple[str, str]] = []
    if leg.get("explicit_entries"):
        for item in leg["explicit_entries"]:
            lay_1b = int(item.get("layer", layer_idx_0b + 1))
            slot_1b = int(item.get("slot", 1))
            lbl_rich = latex_to_origin(str(item.get("label", "")))
            tok = f"\\l({slot_1b})" if lay_1b == (layer_idx_0b + 1) else f"\\l({lay_1b}.{slot_1b})"
            sym_tokens.append((tok, lbl_rich))
    else:
        plot_slot = 1
        for s in pan.get("series", []):
            lbl = str(s.get("label") or "").strip()
            if lbl and not lbl.startswith("_"):
                sym_tokens.append((f"\\l({plot_slot})", latex_to_origin(lbl)))
            kind = s.get("kind")
            if kind in ("band", "histogram"):
                plot_slot += 2
            else:
                plot_slot += 1
                yerr = s.get("yerr")
                if yerr and any(v is not None and float(v) > 0 for v in yerr):
                    plot_slot += 1

    if not sym_tokens:
        return

    lpt = _to_origin_font_pt(float(leg.get("font_size_pt", 6.5)))
    bg = 1 if leg.get("frame", False) else 0
    ncol = max(1, int(leg.get("ncol", 1)))

    x0 = sess.get_float("layer.x.from") or 0.0
    x1 = sess.get_float("layer.x.to") or 1.0
    y0 = sess.get_float("layer.y.from") or 0.0
    y1 = sess.get_float("layer.y.to") or 1.0

    fx = float(leg.get("x_frac", 0.60))
    fy = float(leg.get("y_frac", 0.90))

    if ncol == 1:
        txt = "\n".join(f"{tok} {lbl}" for tok, lbl in sym_tokens)
        lx = (
            float(leg["x_data"])
            if "x_data" in leg and leg["x_data"] is not None
            else _frac_to_axis(fx, x0, x1, pan.get("xscale") == "log")
        )
        ly = (
            float(leg["y_data"])
            if "y_data" in leg and leg["y_data"] is not None
            else _frac_to_axis(fy, y0, y1, pan.get("yscale") == "log")
        )
        lab = gl.add_label(txt, lx, ly)
        lab.set_float("fsize", lpt)
        sess.exec_lt(f"{lab.name}.background={bg}; {lab.name}.margin=0; {lab.name}.clip=0;")
    else:
        per_col = (len(sym_tokens) + ncol - 1) // ncol
        col_step = float(leg.get("col_gap_frac", min(0.28, (0.96 - fx) / max(ncol, 1))))
        for ci in range(ncol):
            chunk = sym_tokens[ci * per_col : (ci + 1) * per_col]
            if not chunk:
                continue
            txt = "\n".join(f"{tok} {lbl}" for tok, lbl in chunk)
            lx = _frac_to_axis(fx + ci * col_step, x0, x1, pan.get("xscale") == "log")
            ly = _frac_to_axis(fy, y0, y1, pan.get("yscale") == "log")
            lab = gl.add_label(txt, lx, ly)
            lab.set_float("fsize", lpt)
            sess.exec_lt(f"{lab.name}.background={bg}; {lab.name}.margin=0; {lab.name}.clip=0;")


def _frac_to_axis(frac: float, a0: float, a1: float, is_log: bool) -> float:
    if is_log and a0 > 0 and a1 > 0:
        la0, la1 = math.log10(a0), math.log10(a1)
        return 10.0 ** (la0 + frac * (la1 - la0))
    return a0 + frac * (a1 - a0)


def _add_annotation(sess: OriginSession, gl: Any, ann: dict[str, Any], pan: dict[str, Any]) -> None:
    txt_raw = str(ann.get("text", "")).strip()
    if not txt_raw:
        return
    gl.activate()
    x0 = sess.get_float("layer.x.from") or 0.0
    x1 = sess.get_float("layer.x.to") or 1.0
    y0 = sess.get_float("layer.y.from") or 0.0
    y1 = sess.get_float("layer.y.to") or 1.0

    if ann.get("coords") == "axes_frac":
        ax = _frac_to_axis(float(ann["x"]), x0, x1, pan.get("xscale") == "log")
        ay = _frac_to_axis(float(ann["y"]), y0, y1, pan.get("yscale") == "log")
    else:
        ax = float(ann["x"])
        ay = float(ann["y"])

    formatted = latex_to_origin(txt_raw)
    bold = bool(ann.get("bold", False))
    italic = bool(ann.get("italic", False))
    if italic and "\\i(" not in formatted:
        formatted = f"\\i({formatted})"
    if bold and "\\b(" not in formatted:
        formatted = f"\\b({formatted})"

    lab = gl.add_label(formatted, ax, ay)
    fpt = _to_origin_font_pt(float(ann.get("font_size_pt", 7.0)))
    lab.set_float("fsize", fpt)
    if ann.get("color"):
        lab.color = ann["color"]
    rot = float(ann.get("rotation", 0.0))
    sess.exec_lt(f"{lab.name}.background=0; {lab.name}.margin=0; {lab.name}.clip=0;")
    if abs(rot) > 0.5:
        sess.exec_lt(f"{lab.name}.rotate={int(round(rot))};")
    if ann.get("save_in_template"):
        sess.exec_lt(f"{lab.name}.saveintemplate=1;")


def build_builtin_templates(session: OriginSession | None = None) -> list[dict[str, Any]]:
    """Generate real native .otpu template files + thumbnails for international journals & PPT styles."""
    own = session is None
    sess = session or OriginSession(visible=True, persistent=True)
    sess.connect()
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

    specs = [
        ("science_1col", "science", "1col", "Science 单栏标准图 (3.50 x 2.80 in, Arial 7.5/7 pt, 四面细框朝内刻度)"),
        ("science_compact", "science", "compact", "Science 三栏紧凑子图 (2.30 x 1.92 in, Arial 7.5/7 pt)"),
        ("science_1x2", "science", "1x2", "Science 双联并排图 (4.75 x 2.20 in, 框内粗体大写 A/B)"),
        ("science_2x2", "science", "2x2", "Science 双栏 2x2 四联图 (4.75 x 4.00 in, 框内粗体大写 A/B/C/D)"),
        ("nature_1col", "nature", "1col", "Nature 单栏标准图 (89 mm, Arial 7/6 pt, 开放 L 框朝外刻度)"),
        ("nature_1x2", "nature", "1x2", "Nature 双栏并排图 (183 mm, 开放 L 框, 框外粗体小写 a/b)"),
        ("nature_2x2", "nature", "2x2", "Nature 双栏 2x2 四联图 (183 mm, 开放 L 框, 框外粗体小写 a/b/c/d)"),
        ("acs_1col", "acs", "1col", "ACS (JACS/Nano Lett.) 单栏标准图 (82.5 mm, 四面 0.75 pt 框朝内刻度)"),
        ("wiley_1col", "wiley", "1col", "Wiley (Adv. Mater./Angew.) 单栏标准图 (85 mm, 四面 0.75 pt 框朝内刻度)"),
        ("elsevier_1col", "elsevier", "1col", "Elsevier (Acta Mater.) 单栏标准图 (90 mm, 四面朝内刻度)"),
        ("ppt_1col", "ppt", "1col", "PPT 汇报高对比单图 (4.61 x 3.96 in, Arial 16/13.5 pt)"),
    ]

    built: list[dict[str, Any]] = []
    try:
        for slug, style_name, preset_name, desc in specs:
            n_panels = 4 if preset_name == "2x2" else (2 if preset_name == "1x2" else 1)
            letters = ["A", "B", "C", "D"]
            panels = []
            for i in range(n_panels):
                ann = []
                if n_panels > 1:
                    ann.append(
                        {
                            "text": letters[i],
                            "coords": "axes_frac",
                            "x": 0.04,
                            "y": 0.94,
                            "is_panel_label": True,
                            "bold": True,
                            "save_in_template": True,
                        }
                    )
                panels.append(
                    {
                        "xlabel": "Engineering strain (%)",
                        "ylabel": "Engineering stress (MPa)",
                        "xlim": [0, 4],
                        "ylim": [0, 1000],
                        "x_inc": 1,
                        "y_inc": 200,
                        "series": [
                            {
                                "kind": "line",
                                "label": "GSD Cu",
                                "x": [0, 1, 2, 3, 3.3],
                                "y": [0, 560, 790, 880, 895],
                                "auto_color": True,
                                "use_style_widths": True,
                            }
                        ],
                        "legend": {"show": True, "x_frac": 0.58, "y_frac": 0.25},
                        "annotations": ann,
                    }
                )
            ir = apply_style_overlay({"name": slug, "panels": panels}, style_name, preset_name)
            tmp_opju = TEMPLATES_DIR / f"_build_{slug}.opju"
            thumb_png = TEMPLATES_DIR / f"{slug}.png"
            res = render_figure_ir(ir, tmp_opju, thumb_png, dpi=300, session=sess, reset_first=True)
            gname = res["graph_name"]
            otpu_path = TEMPLATES_DIR / f"{slug}.otpu"
            if otpu_path.exists():
                otpu_path.unlink()
            folder_lt = str(TEMPLATES_DIR).replace('"', '\\"')
            sess.exec_lt(
                f'template_saveas pg:=[{gname}] template:="{slug}" '
                f'filepath:="{folder_lt}" ftype:=0 emf:=0 bmp:=0;'
            )
            sess.reset_project()
            try:
                if tmp_opju.exists():
                    tmp_opju.unlink()
            except OSError:
                pass
            rec = {
                "slug": slug,
                "style": style_name,
                "preset": preset_name,
                "description": desc,
                "otpu_path": otpu_path.relative_to(KIT_ROOT).as_posix(),
                "thumbnail_path": thumb_png.relative_to(KIT_ROOT).as_posix(),
                "panels": n_panels,
                "page_size_in": res["page_size_in"],
                "exists": otpu_path.is_file(),
            }
            built.append(rec)

        (TEMPLATES_DIR / "index.json").write_text(
            json.dumps(built, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return built
    finally:
        if own:
            sess.close(exit_origin=False)
