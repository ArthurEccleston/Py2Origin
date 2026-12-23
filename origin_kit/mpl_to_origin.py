"""Extract a complete 1:1 FigureIR scene graph from any Matplotlib Python script or live Figure.

Supports v1.1 advanced scientific plot types:
  - Line, Scatter (solid/edged/hollow), Line+Symbol, Errorbars (with capsize)
  - Grouped & Stacked Categorical Columns
  - Contiguous Numeric Histograms + Fitted Curve Overlays (`ax.hist` + `ax.plot`)
  - Shaded Confidence / Envelope Bands (`ax.fill_between` with alpha blending onto white)
  - Dual-Y Axes (`ax.twinx()` with per-axis spine/tick/label colors & cross-layer merged legends)
  - Zoom Insets (`ax.inset_axes` + `ax.indicate_inset_zoom` rectangle & connector lines)
"""

from __future__ import annotations

import math
import os
import runpy
import sys
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np


def _rgba_to_hex(rgba: Any, blend_white_if_alpha: bool = False) -> str:
    import matplotlib.colors as mcolors

    if rgba is None:
        return "none"
    if isinstance(rgba, str):
        if rgba.lower() in ("none", "transparent", ""):
            return "none"
        rgba_arr = np.asarray(mcolors.to_rgba(rgba), dtype=float)
    else:
        rgba_arr = np.asarray(rgba, dtype=float).ravel()
        if rgba_arr.size == 0:
            return "none"
        if rgba_arr.size == 3:
            rgba_arr = np.append(rgba_arr, 1.0)

    alpha = float(rgba_arr[3]) if rgba_arr.size >= 4 else 1.0
    if alpha < 0.02:
        return "none"
    rgb = rgba_arr[:3]
    if blend_white_if_alpha and alpha < 0.99:
        rgb = alpha * rgb + (1.0 - alpha) * np.ones(3, dtype=float)
        rgb = np.clip(rgb, 0.0, 1.0)
    return mcolors.to_hex(rgb, keep_alpha=False).upper()


def _is_nice_uniform_ticks(ticks: list[float], lo: float, hi: float) -> tuple[bool, float | None]:
    inside = [t for t in ticks if lo - 1e-9 <= t <= hi + 1e-9]
    if len(inside) < 2:
        return True, None
    diffs = np.diff(inside)
    inc = float(np.median(diffs))
    if inc <= 0:
        return True, None
    uniform = bool(np.allclose(diffs, inc, rtol=1e-3, atol=1e-7))
    return uniform, (round(inc, 8) if uniform else None)


def _count_minor_between_majors(minor_locs: Any, major_locs: Any) -> int:
    if len(minor_locs) == 0 or len(major_locs) < 2:
        return 0
    lo, hi = min(float(major_locs[0]), float(major_locs[1])), max(float(major_locs[0]), float(major_locs[1]))
    if hi - lo <= 1e-12:
        return 0
    in_between = [float(m) for m in minor_locs if lo + 1e-9 < float(m) < hi - 1e-9]
    return len(in_between)


def _detect_fixed_dec_places(labels: list[str]) -> int | None:
    """Detect whether numeric tick labels enforce fixed decimal places (e.g. '-0.20' -> 2, '1.0' -> 1)."""
    clean = [s.strip().replace("−", "-").lstrip("+-") for s in labels if s and s.strip()]
    if not clean:
        return None
    decs: list[int] = []
    has_trailing_zero = False
    for s in clean:
        try:
            float(s)
        except ValueError:
            return None
        if "e" in s.lower():
            return None
        if "." in s:
            frac = s.split(".", 1)[1]
            decs.append(len(frac))
            if frac.endswith("0"):
                has_trailing_zero = True
        else:
            decs.append(0)
    if max(decs) == 0:
        return None
    if len(set(decs)) == 1 and decs[0] > 0:
        return decs[0]
    if has_trailing_zero:
        return max(decs)
    return None


def _collect_all_visible_axes(fig: Any) -> list[Any]:
    """Collect top-level axes AND nested `ax.inset_axes` (`child_axes`) in paint order."""
    seen: set[int] = set()
    ordered: list[Any] = []

    def _visit(ax: Any) -> None:
        if id(ax) in seen or not ax.get_visible():
            return
        seen.add(id(ax))
        ordered.append(ax)
        for child in getattr(ax, "child_axes", []):
            _visit(child)

    for top_ax in fig.axes:
        _visit(top_ax)
    return ordered


def _extract_band_from_poly(coll: Any) -> tuple[list[float], list[float], list[float]] | None:
    """Reconstruct sorted `(x, y_low, y_high)` from a `fill_between` PolyCollection."""
    paths = coll.get_paths()
    if not paths:
        return None
    buckets: dict[float, list[float]] = {}
    for p in paths:
        verts = p.vertices
        if verts is None or len(verts) < 4:
            continue
        for vx, vy in verts:
            fx, fy = float(vx), float(vy)
            if math.isnan(fx) or math.isnan(fy):
                continue
            key = round(fx, 8)
            buckets.setdefault(key, []).append(fy)
    if len(buckets) < 2:
        return None
    xs = sorted(buckets.keys())
    y_low = [min(buckets[x]) for x in xs]
    y_high = [max(buckets[x]) for x in xs]
    return xs, y_low, y_high


def extract_figure_ir_from_script(
    script_path: str | Path,
    ref_png_path: str | Path | None = None,
    dpi: int = 600,
) -> tuple[dict[str, Any], str | None]:
    """Execute a user's matplotlib .py script under Agg backend and extract its final Figure into FigureIR."""
    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    plt.close("all")
    saved_figs: list[Any] = []
    orig_show = plt.show
    orig_savefig = matplotlib.figure.Figure.savefig

    def _patched_show(*args: Any, **kwargs: Any) -> None:
        for num in plt.get_fignums():
            saved_figs.append(plt.figure(num))

    def _patched_savefig(self: Any, *args: Any, **kwargs: Any) -> Any:
        saved_figs.append(self)
        return orig_savefig(self, *args, **kwargs)

    plt.show = _patched_show
    matplotlib.figure.Figure.savefig = _patched_savefig

    script_file = Path(script_path).resolve()
    old_cwd = os.getcwd()
    old_sys_path = list(sys.path)
    try:
        os.chdir(script_file.parent)
        if str(script_file.parent) not in sys.path:
            sys.path.insert(0, str(script_file.parent))
        runpy.run_path(str(script_file), run_name="__main__")
        fignums = plt.get_fignums()
        if fignums:
            fig = plt.figure(fignums[-1])
        elif saved_figs:
            fig = saved_figs[-1]
        else:
            raise RuntimeError(f"No matplotlib Figure was created by {script_file}")

        ref_saved: str | None = None
        if ref_png_path:
            rp = Path(ref_png_path).resolve()
            rp.parent.mkdir(parents=True, exist_ok=True)
            orig_savefig(fig, str(rp), dpi=dpi)
            ref_saved = str(rp)

        ir = extract_figure_ir(fig, name=script_file.stem)
        return ir, ref_saved
    finally:
        plt.show = orig_show
        matplotlib.figure.Figure.savefig = orig_savefig
        os.chdir(old_cwd)
        sys.path[:] = old_sys_path


def extract_figure_ir(fig: Any, name: str = "Fig1") -> dict[str, Any]:
    """Inspect a rendered matplotlib.figure.Figure and build a complete 1:1 FigureIR dictionary."""
    from matplotlib.collections import PathCollection, PolyCollection
    from matplotlib.container import BarContainer, ErrorbarContainer
    from matplotlib.patches import Rectangle

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    w_in, h_in = fig.get_size_inches()
    fig_w_px, fig_h_px = fig.bbox.width, fig.bbox.height

    panels: list[dict[str, Any]] = []
    axes_list = _collect_all_visible_axes(fig)
    # Map artist id -> (panel_idx, series_idx_in_panel, label) for cross-layer twinx legends!
    artist_registry: dict[int, tuple[int, int, str]] = {}
    raw_legend_By_panel: dict[int, Any] = {}

    for ax_idx, ax in enumerate(axes_list):
        pos = ax.get_position()
        left_pct = round(float(pos.x0) * 100.0, 4)
        width_pct = round(float(pos.width) * 100.0, 4)
        height_pct = round(float(pos.height) * 100.0, 4)
        top_pct = round((1.0 - float(pos.y0) - float(pos.height)) * 100.0, 4)
        cur_box = [left_pct, top_pct, width_pct, height_pct]

        # Detect Dual-Y (`twinx`) or Zoom Inset (`inset_axes`) relative to earlier panels
        twin_of: int | None = None
        is_inset = False
        y_on_right = (
            ax.yaxis.get_ticks_position() == "right"
            or ax.yaxis.get_label_position() == "right"
        )
        for prev_i, prev_p in enumerate(panels):
            if prev_p.get("is_twin_right"):
                continue
            pb = prev_p["box_pct"]
            if all(abs(cur_box[k] - pb[k]) < 0.6 for k in range(4)) and y_on_right:
                twin_of = prev_i
                break
            # Strictly inside an earlier larger panel -> inset axes!
            if (
                cur_box[0] > pb[0] + 1.0
                and cur_box[1] > pb[1] + 1.0
                and (cur_box[0] + cur_box[2]) < (pb[0] + pb[2] - 1.0)
                and (cur_box[1] + cur_box[3]) < (pb[1] + pb[3] - 1.0)
                and (cur_box[2] * cur_box[3]) < 0.65 * (pb[2] * pb[3])
            ):
                is_inset = True

        xlim = [float(v) for v in ax.get_xlim()]
        ylim = [float(v) for v in ax.get_ylim()]
        xscale = ax.get_xscale()
        yscale = ax.get_yscale()

        # Frame, per-axis spine colors & tick label colors (important for colored Dual-Y axes!)
        top_vis = ax.spines["top"].get_visible() if "top" in ax.spines else False
        right_vis = ax.spines["right"].get_visible() if "right" in ax.spines else False
        frame_closed = bool(top_vis and right_vis)
        spine_lw = float(ax.spines["bottom"].get_linewidth()) if "bottom" in ax.spines else 0.8
        spine_color = _rgba_to_hex(ax.spines["bottom"].get_edgecolor()) if "bottom" in ax.spines else "#231F20"
        if spine_color == "none":
            spine_color = "#231F20"

        active_y_spine = "right" if twin_of is not None else "left"
        y_axis_color = _rgba_to_hex(ax.spines[active_y_spine].get_edgecolor()) if active_y_spine in ax.spines else spine_color
        ytick_lbls_vis = [t for t in ax.get_yticklabels() if t.get_text().strip()]
        if ytick_lbls_vis:
            yc_lbl = _rgba_to_hex(ytick_lbls_vis[0].get_color())
            if yc_lbl not in ("none", "#000000") or y_axis_color == "none":
                y_axis_color = yc_lbl
        if y_axis_color == "none":
            y_axis_color = spine_color

        xtick_objs = ax.xaxis.get_major_ticks()
        tick_dir = "out"
        maj_len = 4.0
        opp_ticks = False
        if xtick_objs:
            t0 = xtick_objs[0]
            maj_len = float(t0.tick1line.get_markersize())
            opp_ticks = bool(t0.tick2line.get_visible())
            tdir = getattr(t0, "_tickdir", None) or ax.xaxis.get_tick_params().get("direction", "out")
            tick_dir = "in" if tdir in ("in", "inout") else "out"
            if maj_len <= 0.1:
                tick_dir = "none"

        x_minor_ticks = _count_minor_between_majors(ax.xaxis.get_minorticklocs(), ax.xaxis.get_majorticklocs())
        y_minor_ticks = _count_minor_between_majors(ax.yaxis.get_minorticklocs(), ax.yaxis.get_majorticklocs())

        tick_label_pt = 8.0
        tick_label_bold = False
        xticklabels_objs = [t for t in ax.get_xticklabels() if t.get_text().strip()]
        ref_tick_objs = ytick_lbls_vis if twin_of is not None and ytick_lbls_vis else xticklabels_objs
        if ref_tick_objs:
            tick_label_pt = float(ref_tick_objs[0].get_fontsize())
            fw = ref_tick_objs[0].get_fontweight()
            tick_label_bold = fw in ("bold", "heavy") or (isinstance(fw, (int, float)) and fw >= 600)

        band_series: list[dict[str, Any]] = []
        fg_series: list[dict[str, Any]] = []
        ref_lines: list[dict[str, Any]] = []

        handled_lines: set[int] = set()
        handled_collections: set[int] = set()
        handled_patches: set[int] = set()

        # 0) Shaded bands (`ax.fill_between` -> PolyCollection, rendered underneath curves!)
        for coll in ax.collections:
            if not coll.get_visible():
                continue
            if isinstance(coll, PolyCollection) and not isinstance(coll, PathCollection):
                band_data = _extract_band_from_poly(coll)
                if band_data is not None:
                    handled_collections.add(id(coll))
                    bxs, bylo, byhi = band_data
                    fcs = coll.get_facecolor()
                    ecs = coll.get_edgecolor()
                    fill_hex = _rgba_to_hex(fcs[0], blend_white_if_alpha=True) if len(fcs) > 0 else "#F5CACA"
                    edge_hex = _rgba_to_hex(ecs[0], blend_white_if_alpha=True) if len(ecs) > 0 else "none"
                    lbl = coll.get_label() or ""
                    clean_lbl = "" if lbl.startswith("_") else lbl
                    band_series.append(
                        {
                            "kind": "band",
                            "label": clean_lbl,
                            "x": bxs,
                            "y": bylo,
                            "y_low": bylo,
                            "y_high": byhi,
                            "color": fill_hex if fill_hex != "none" else "#F5CACA",
                            "edge_color": edge_hex if edge_hex != "none" else (fill_hex if fill_hex != "none" else "#F5CACA"),
                            "_mpl_id": id(coll),
                        }
                    )

        # 1) BarContainers: distinguish Categorical Column vs Contiguous Numeric Histogram!
        bar_containers = [c for c in ax.containers if isinstance(c, BarContainer)]
        has_categorical_bars = False
        if bar_containers:
            for bc in bar_containers:
                for rect in bc.patches:
                    handled_patches.add(id(rect))
                if bc.errorbar is not None:
                    if bc.errorbar.lines[0] is not None:
                        handled_lines.add(id(bc.errorbar.lines[0]))
                    for cap_ln in bc.errorbar.lines[1]:
                        handled_lines.add(id(cap_ln))
                    for col_item in bc.errorbar.lines[2]:
                        handled_collections.add(id(col_item))

            xticks_vals = [float(v) for v in ax.get_xticks()]
            xtick_texts = [t.get_text().strip().replace("−", "-") for t in ax.get_xticklabels()]
            # Check if xtick labels are non-numeric category names
            has_text_categories = False
            for vt, st in zip(xticks_vals, xtick_texts):
                if not st:
                    continue
                try:
                    if abs(float(st) - vt) > 1e-3:
                        has_text_categories = True
                        break
                except ValueError:
                    has_text_categories = True
                    break

            first_bc = bar_containers[0]
            rects = [r for r in first_bc.patches if r.get_width() > 0]
            is_contiguous = False
            if len(bar_containers) == 1 and len(rects) >= 3 and not has_text_categories:
                gaps = [
                    abs((float(rects[k].get_x() + rects[k].get_width())) - float(rects[k + 1].get_x()))
                    for k in range(len(rects) - 1)
                ]
                avg_w = float(np.mean([r.get_width() for r in rects]))
                if avg_w > 0 and max(gaps) < 0.08 * avg_w:
                    is_contiguous = True

            if is_contiguous:
                # Render as exact-edge numeric histogram (`step-bar` envelope) so overlaid fit curves share X!
                bins = [
                    [float(r.get_x()), float(r.get_x() + r.get_width()), float(r.get_height())]
                    for r in rects
                ]
                fc = _rgba_to_hex(rects[0].get_facecolor(), blend_white_if_alpha=True)
                ec = _rgba_to_hex(rects[0].get_edgecolor(), blend_white_if_alpha=True)
                ew = float(rects[0].get_linewidth() or 0.6)
                lbl = first_bc.get_label() or ""
                band_series.append(
                    {
                        "kind": "histogram",
                        "label": "" if lbl.startswith("_") else lbl,
                        "bins": bins,
                        "x": [0.5 * (b[0] + b[1]) for b in bins],
                        "y": [b[2] for b in bins],
                        "color": fc if fc != "none" else "#9CD6FF",
                        "edge_color": ec if ec != "none" else "#231F20",
                        "edge_width_pt": max(0.4, ew),
                        "_mpl_id": id(first_bc),
                    }
                )
            else:
                has_categorical_bars = True
                n_groups = len(bar_containers)
                x_cats = xtick_texts if any(xtick_texts) and len(xtick_texts) == len(xticks_vals) else [
                    f"{v:g}" for v in xticks_vals
                ]
                bottoms_nonzero = any(
                    abs(float(rect.get_y())) > 1e-9 for bc in bar_containers for rect in bc.patches
                )
                bar_kind = "stacked_column" if (bottoms_nonzero and n_groups > 1) else "column"

                for bc in bar_containers:
                    heights = [float(r.get_height()) for r in bc.patches]
                    centers = [float(r.get_x() + r.get_width() / 2.0) for r in bc.patches]
                    bar_widths = [float(r.get_width()) for r in bc.patches]
                    fc = _rgba_to_hex(bc.patches[0].get_facecolor(), blend_white_if_alpha=True) if bc.patches else "#EA644B"
                    ec = _rgba_to_hex(bc.patches[0].get_edgecolor()) if bc.patches else "#231F20"
                    if ec == "none":
                        ec = fc

                    yerr_vals: list[float] | None = None
                    cap_full_pt = 5.0
                    ew_pt = 0.6
                    if bc.errorbar is not None and len(bc.errorbar.lines[2]) > 0:
                        segs = bc.errorbar.lines[2][0].get_segments()
                        yerr_vals = [round(abs(float(seg[1][1] - seg[0][1])) / 2.0, 6) for seg in segs]
                        lws = bc.errorbar.lines[2][0].get_linewidths()
                        if len(lws) > 0:
                            ew_pt = float(lws[0])
                        if len(bc.errorbar.lines[1]) > 0:
                            cap_full_pt = float(bc.errorbar.lines[1][0].get_markersize())
                        else:
                            cap_full_pt = 0.0

                    total_band = sum(bar_widths) / max(len(bar_widths), 1) * n_groups if not bottoms_nonzero else (
                        bar_widths[0] if bar_widths else 0.6
                    )
                    gap_pct = int(round(max(10.0, min(80.0, (1.0 - min(total_band, 0.9)) * 100.0))))

                    lbl = bc.get_label() or ""
                    fg_series.append(
                        {
                            "kind": bar_kind,
                            "label": "" if lbl.startswith("_") else lbl,
                            "x": centers,
                            "x_labels": x_cats if len(x_cats) == len(heights) else [f"{c:g}" for c in centers],
                            "y": heights,
                            "yerr": yerr_vals,
                            "errorbar_width_pt": ew_pt,
                            "errorbar_cap_pt": cap_full_pt,
                            "color": fc,
                            "edge_color": ec,
                            "bar_gap_pct": gap_pct,
                            "_mpl_id": id(bc),
                        }
                    )

        # 2) ErrorbarContainers
        for c in ax.containers:
            if not isinstance(c, ErrorbarContainer) or any(c is bc.errorbar for bc in bar_containers):
                continue
            data_line = c.lines[0]
            cap_lines = c.lines[1]
            bar_cols = c.lines[2]
            for cl in cap_lines:
                handled_lines.add(id(cl))
            for bc_col in bar_cols:
                handled_collections.add(id(bc_col))
            if data_line is not None:
                handled_lines.add(id(data_line))
                ys = [float(v) for v in data_line.get_ydata()]
                yerr_vals = None
                ew_pt = 0.75
                ec_hex = _rgba_to_hex(data_line.get_color())
                if len(bar_cols) > 0:
                    segs = bar_cols[-1].get_segments()
                    if len(segs) == len(ys):
                        yerr_vals = [round(abs(float(s[1][1] - s[0][1])) / 2.0, 6) for s in segs]
                    lws = bar_cols[-1].get_linewidths()
                    if len(lws) > 0:
                        ew_pt = float(lws[0])
                    ecs = bar_cols[-1].get_colors()
                    if len(ecs) > 0:
                        ec_hex = _rgba_to_hex(ecs[0])
                ser = _line2d_to_series(data_line, label_override=c.get_label())
                ser["yerr"] = yerr_vals
                ser["errorbar_width_pt"] = ew_pt
                ser["errorbar_cap_pt"] = float(cap_lines[0].get_markersize()) if len(cap_lines) > 0 else 0.0
                ser["errorbar_color"] = ec_hex
                ser["_mpl_id"] = id(c)
                ser["_mpl_line_id"] = id(data_line)
                fg_series.append(ser)

        # 3) Standalone Line2D objects
        for ln in ax.lines:
            if id(ln) in handled_lines or not ln.get_visible():
                continue
            xs = [float(v) for v in ln.get_xdata()]
            ys = [float(v) for v in ln.get_ydata()]
            if len(xs) == 0:
                continue
            lbl = ln.get_label() or ""
            mk = ln.get_marker()
            has_marker = mk not in (None, "None", "none", "", " ")
            if len(xs) == 2 and lbl.startswith("_") and not has_marker:
                if abs(ys[0] - ys[1]) < 1e-12 and (
                    (xs[0] <= 0.01 and xs[1] >= 0.99 and ln.get_transform() != ax.transData)
                    or (abs(xs[0] - xlim[0]) < 1e-6 and abs(xs[1] - xlim[1]) < 1e-6)
                ):
                    ref_lines.append(
                        {
                            "kind": "hline",
                            "value": ys[0],
                            "color": _rgba_to_hex(ln.get_color()),
                            "line_width_pt": float(ln.get_linewidth()),
                            "line_style": ln.get_linestyle(),
                        }
                    )
                    continue
                if abs(xs[0] - xs[1]) < 1e-12 and (
                    (ys[0] <= 0.01 and ys[1] >= 0.99 and ln.get_transform() != ax.transData)
                    or (abs(ys[0] - ylim[0]) < 1e-6 and abs(ys[1] - ylim[1]) < 1e-6)
                ):
                    ref_lines.append(
                        {
                            "kind": "vline",
                            "value": xs[0],
                            "color": _rgba_to_hex(ln.get_color()),
                            "line_width_pt": float(ln.get_linewidth()),
                            "line_style": ln.get_linestyle(),
                        }
                    )
                    continue
            ser = _line2d_to_series(ln)
            ser["_mpl_id"] = id(ln)
            fg_series.append(ser)

        # 4) PathCollections (`ax.scatter`)
        for coll in ax.collections:
            if id(coll) in handled_collections or not coll.get_visible():
                continue
            if isinstance(coll, PathCollection):
                offs = coll.get_offsets()
                if len(offs) == 0:
                    continue
                xs = [float(pt[0]) for pt in offs]
                ys = [float(pt[1]) for pt in offs]
                fcs = coll.get_facecolors()
                ecs = coll.get_edgecolors()
                szs = coll.get_sizes()
                fc_hex = _rgba_to_hex(fcs[0]) if len(fcs) > 0 else "#CB0505"
                ec_hex = _rgba_to_hex(ecs[0]) if len(ecs) > 0 else fc_hex
                sym_pt = round(math.sqrt(float(szs[0])), 2) if len(szs) > 0 and szs[0] > 0 else 5.5
                lbl = coll.get_label() or ""
                main_color = ec_hex if fc_hex == "none" else fc_hex
                lws = coll.get_linewidths()
                mew_pt = float(lws[0]) if len(lws) > 0 else 0.7
                fg_series.append(
                    {
                        "kind": "scatter",
                        "label": "" if lbl.startswith("_") else lbl,
                        "x": xs,
                        "y": ys,
                        "color": main_color if main_color != "none" else "#CB0505",
                        "marker": coll._ORIG_MARKER if hasattr(coll, "_ORIG_MARKER") else "o",
                        "symbol_size_pt": sym_pt,
                        "marker_face_color": fc_hex,
                        "marker_edge_color": ec_hex,
                        "marker_edge_width_pt": mew_pt,
                        "_mpl_id": id(coll),
                    }
                )

        # 4b) Rectangle patches (e.g. `ax.indicate_inset_zoom` zoom box on parent axes)
        for pat in ax.patches:
            if id(pat) in handled_patches or not pat.get_visible():
                continue
            if isinstance(pat, Rectangle) and pat.get_transform() == ax.transData:
                rx0, ry0 = float(pat.get_x()), float(pat.get_y())
                rw, rh = float(pat.get_width()), float(pat.get_height())
                ec = _rgba_to_hex(pat.get_edgecolor())
                if ec != "none" and rw > 0 and rh > 0:
                    lw = float(pat.get_linewidth() or 0.6)
                    ls = pat.get_linestyle() or "--"
                    for x_a, y_a, x_b, y_b in [
                        (rx0, ry0, rx0 + rw, ry0),
                        (rx0 + rw, ry0, rx0 + rw, ry0 + rh),
                        (rx0 + rw, ry0 + rh, rx0, ry0 + rh),
                        (rx0, ry0 + rh, rx0, ry0),
                    ]:
                        ref_lines.append(
                            {"kind": "segment", "x1": x_a, "y1": y_a, "x2": x_b, "y2": y_b, "color": ec, "line_width_pt": lw, "line_style": ls}
                        )

        # Check both legacy `_inset_zoom_indicators` and Matplotlib 3.10+ `ax.artists` InsetIndicator!
        zoom_indicators = list(getattr(ax, "_inset_zoom_indicators", []) or []) + [
            art for art in getattr(ax, "artists", []) if hasattr(art, "rectangle") and hasattr(art, "connectors")
        ]
        seen_ind: set[int] = set()
        for ind in zoom_indicators:
            if id(ind) in seen_ind or not getattr(ind, "get_visible", lambda: True)():
                continue
            seen_ind.add(id(ind))
            rect = getattr(ind, "rectangle", None)
            if rect is not None and rect.get_visible():
                rx0, ry0 = float(rect.get_x()), float(rect.get_y())
                rw, rh = float(rect.get_width()), float(rect.get_height())
                ec = _rgba_to_hex(rect.get_edgecolor())
                if ec != "none" and rw > 0 and rh > 0:
                    lw = float(rect.get_linewidth() or 0.6)
                    ls = rect.get_linestyle() or "--"
                    for x_a, y_a, x_b, y_b in [
                        (rx0, ry0, rx0 + rw, ry0),
                        (rx0 + rw, ry0, rx0 + rw, ry0 + rh),
                        (rx0 + rw, ry0 + rh, rx0, ry0 + rh),
                        (rx0, ry0 + rh, rx0, ry0),
                    ]:
                        ref_lines.append(
                            {"kind": "segment", "x1": x_a, "y1": y_a, "x2": x_b, "y2": y_b, "color": ec, "line_width_pt": lw, "line_style": ls}
                        )
            for conn in getattr(ind, "connectors", []) or []:
                if conn is not None and conn.get_visible():
                    try:
                        p_path = conn.get_path()
                        verts_px = conn.get_transform().transform(p_path.vertices)
                        if len(verts_px) >= 2:
                            p_start = ax.transData.inverted().transform(verts_px[0])
                            p_end = ax.transData.inverted().transform(verts_px[-1])
                            cec = _rgba_to_hex(conn.get_edgecolor())
                            if cec != "none":
                                ref_lines.append(
                                    {
                                        "kind": "segment",
                                        "x1": float(p_start[0]),
                                        "y1": float(p_start[1]),
                                        "x2": float(p_end[0]),
                                        "y2": float(p_end[1]),
                                        "color": cec,
                                        "line_width_pt": float(conn.get_linewidth() or 0.6),
                                        "line_style": conn.get_linestyle() or "--",
                                    }
                                )
                    except Exception:
                        pass

        # Combine series: bands & histograms first (underlay), then foreground lines/scatters/columns
        series_list = band_series + fg_series

        # Register Origin 1-based plot slot within this layer for every series
        slot = 1
        for ser in series_list:
            ser["_origin_slot"] = slot
            for key_id in ("_mpl_id", "_mpl_line_id"):
                if ser.get(key_id):
                    artist_registry[int(ser[key_id])] = (ax_idx, slot, ser.get("label", ""))
            kind = ser.get("kind")
            if kind in ("band", "histogram"):
                slot += 2
            else:
                slot += 1
                yerr = ser.get("yerr")
                if yerr and any(v is not None and float(v) > 0 for v in yerr):
                    slot += 1

        # 5) Axis increments, decimal places & custom ticks
        x_inc: float | None = None
        y_inc: float | None = None
        x_first_tick: float | None = None
        y_first_tick: float | None = None
        x_dec_places: int | None = None
        y_dec_places: int | None = None
        x_custom: list[list[Any]] | None = None
        y_custom: list[list[Any]] | None = None

        if not has_categorical_bars and xscale == "linear":
            xt_vals = [float(v) for v in ax.get_xticks() if xlim[0] - 1e-9 <= v <= xlim[1] + 1e-9]
            xt_lbls = [
                t.get_text().strip().replace("−", "-")
                for v, t in zip(ax.get_xticks(), ax.get_xticklabels())
                if xlim[0] - 1e-9 <= v <= xlim[1] + 1e-9
            ]
            x_dec_places = _detect_fixed_dec_places(xt_lbls)
            unif, inc = _is_nice_uniform_ticks(xt_vals, xlim[0], xlim[1])
            custom_labels = False
            for v, s in zip(xt_vals, xt_lbls):
                if not s:
                    continue
                try:
                    if abs(float(s) - v) > 1e-4:
                        custom_labels = True
                        break
                except ValueError:
                    custom_labels = True
                    break
            if not unif or custom_labels:
                x_custom = [[v, s or f"{v:g}"] for v, s in zip(xt_vals, xt_lbls)]
            else:
                x_inc = inc
                if xt_vals:
                    x_first_tick = xt_vals[0]

        if yscale == "linear":
            yt_vals = [float(v) for v in ax.get_yticks() if ylim[0] - 1e-9 <= v <= ylim[1] + 1e-9]
            yt_lbls = [
                t.get_text().strip().replace("−", "-")
                for v, t in zip(ax.get_yticks(), ax.get_yticklabels())
                if ylim[0] - 1e-9 <= v <= ylim[1] + 1e-9
            ]
            y_dec_places = _detect_fixed_dec_places(yt_lbls)
            unif_y, inc_y = _is_nice_uniform_ticks(yt_vals, ylim[0], ylim[1])
            custom_y = False
            for v, s in zip(yt_vals, yt_lbls):
                if not s:
                    continue
                try:
                    if abs(float(s) - v) > 1e-4:
                        custom_y = True
                        break
                except ValueError:
                    custom_y = True
                    break
            if not unif_y or custom_y:
                y_custom = [[v, s or f"{v:g}"] for v, s in zip(yt_vals, yt_lbls)]
            else:
                y_inc = inc_y
                if yt_vals:
                    y_first_tick = yt_vals[0]

        # 6) Titles, colors & exact rendered title centers
        xlabel_obj = ax.xaxis.label
        ylabel_obj = ax.yaxis.label
        title_pt = float((ylabel_obj.get_fontsize() if twin_of is not None else xlabel_obj.get_fontsize()) or ylabel_obj.get_fontsize() or 9.0)
        fw_t = ylabel_obj.get_fontweight() if twin_of is not None else xlabel_obj.get_fontweight()
        title_bold = fw_t in ("bold", "heavy") or (isinstance(fw_t, (int, float)) and fw_t >= 600)
        xlabel_color = _rgba_to_hex(xlabel_obj.get_color())
        ylabel_color = _rgba_to_hex(ylabel_obj.get_color())

        xb_pos: list[float] | None = None
        if ax.get_xlabel().strip():
            xbb = xlabel_obj.get_window_extent(renderer=renderer)
            xc = ax.transData.inverted().transform((0.5 * (xbb.x0 + xbb.x1), 0.5 * (xbb.y0 + xbb.y1)))
            xb_pos = [float(xc[0]), float(xc[1])]

        yl_pos: list[float] | None = None
        if ax.get_ylabel().strip():
            ybb = ylabel_obj.get_window_extent(renderer=renderer)
            yc = ax.transData.inverted().transform((0.5 * (ybb.x0 + ybb.x1), 0.5 * (ybb.y0 + ybb.y1)))
            yl_pos = [float(yc[0]), float(yc[1])]

        # 7) Legend geometry (defer cross-layer entry resolution until all panels are scanned!)
        leg_dict: dict[str, Any] | None = None
        leg_obj = ax.get_legend()
        if leg_obj is not None and leg_obj.get_visible():
            raw_legend_By_panel[ax_idx] = leg_obj
            bbox_px = leg_obj.get_window_extent(renderer=renderer)
            lbox = getattr(leg_obj, "_legend_box", None)
            if lbox is not None:
                ib = lbox.get_window_extent(renderer=renderer)
                lx0_px, ly1_px = float(ib.x0), float(ib.y1)
            else:
                lx0_px, ly1_px = float(bbox_px.x0), float(bbox_px.y1)
            tl_data = ax.transData.inverted().transform((lx0_px, ly1_px))
            tl_axes = ax.transAxes.inverted().transform((lx0_px, ly1_px))
            leg_texts = leg_obj.get_texts()
            leg_pt = float(leg_texts[0].get_fontsize()) if leg_texts else tick_label_pt
            ncol = int(getattr(leg_obj, "_ncols", getattr(leg_obj, "_ncol", 1)))
            leg_dict = {
                "show": True,
                "frame": bool(leg_obj.get_frame_on()),
                "font_size_pt": leg_pt,
                "ncol": ncol,
                "x_data": float(tl_data[0]),
                "y_data": float(tl_data[1]),
                "x_frac": round(float(tl_axes[0]), 4),
                "y_frac": round(float(tl_axes[1]), 4),
                "explicit_entries": [t.get_text().strip() for t in leg_texts if t.get_text().strip()],
            }

        # 8) Text annotations
        annotations: list[dict[str, Any]] = []
        if ax.get_title().strip():
            t_obj = ax.title
            bb = t_obj.get_window_extent(renderer=renderer)
            tl_d = ax.transData.inverted().transform((bb.x0, bb.y1))
            fw_a = t_obj.get_fontweight()
            annotations.append(
                {
                    "text": ax.get_title().strip(),
                    "coords": "data",
                    "x": float(tl_d[0]),
                    "y": float(tl_d[1]),
                    "font_size_pt": float(t_obj.get_fontsize()),
                    "bold": fw_a in ("bold", "heavy") or (isinstance(fw_a, (int, float)) and fw_a >= 600),
                    "color": _rgba_to_hex(t_obj.get_color()),
                    "rotation": 0.0,
                }
            )

        for tx in ax.texts:
            if not tx.get_visible() or not tx.get_text().strip():
                continue
            bb = tx.get_window_extent(renderer=renderer)
            tl_d = ax.transData.inverted().transform((bb.x0, bb.y1))
            fw_a = tx.get_fontweight()
            is_bold = fw_a in ("bold", "heavy") or (isinstance(fw_a, (int, float)) and fw_a >= 600)
            s_clean = tx.get_text().strip()
            is_panel = len(s_clean) <= 3 and s_clean.strip("()").isalpha() and is_bold
            annotations.append(
                {
                    "text": s_clean,
                    "coords": "data",
                    "x": float(tl_d[0]),
                    "y": float(tl_d[1]),
                    "font_size_pt": float(tx.get_fontsize()),
                    "bold": is_bold,
                    "italic": tx.get_fontstyle() == "italic",
                    "color": _rgba_to_hex(tx.get_color()),
                    "rotation": float(tx.get_rotation()),
                    "is_panel_label": is_panel,
                }
            )

        if has_categorical_bars and bar_containers and len(bar_containers[0].patches) > 0:
            r0 = bar_containers[0].patches[0]
            first_center = float(r0.get_x() + r0.get_width() / 2.0)
            bar_x_shift = 1.0 - first_center
            xlim = [xlim[0] + bar_x_shift, xlim[1] + bar_x_shift]
            for ann_item in annotations:
                if ann_item.get("coords") == "data":
                    ann_item["x"] = float(ann_item["x"]) + bar_x_shift
            if leg_dict and leg_dict.get("x_data") is not None:
                leg_dict["x_data"] = float(leg_dict["x_data"]) + bar_x_shift
            if xb_pos is not None:
                xb_pos[0] += bar_x_shift
            if yl_pos is not None:
                yl_pos[0] += bar_x_shift

        # Strip temporary private mpl IDs before serializing
        for ser in series_list:
            ser.pop("_mpl_id", None)
            ser.pop("_mpl_line_id", None)

        panels.append(
            {
                "box_pct": cur_box,
                "is_twin_right": twin_of is not None,
                "twin_of": twin_of,
                "is_inset": is_inset,
                "xlim": xlim,
                "ylim": ylim,
                "xscale": xscale,
                "yscale": yscale,
                "x_inc": x_inc,
                "y_inc": y_inc,
                "x_first_tick": x_first_tick,
                "y_first_tick": y_first_tick,
                "x_dec_places": x_dec_places,
                "y_dec_places": y_dec_places,
                "x_custom_ticks": x_custom,
                "y_custom_ticks": y_custom,
                "xlabel": ax.get_xlabel(),
                "ylabel": ax.get_ylabel(),
                "xlabel_color": xlabel_color if xlabel_color != "none" else spine_color,
                "ylabel_color": ylabel_color if ylabel_color != "none" else y_axis_color,
                "xb_pos": xb_pos,
                "yl_pos": yl_pos,
                "font": "Arial",
                "axis_color": spine_color,
                "y_axis_color": y_axis_color,
                "frame_closed": frame_closed,
                "frame_thickness_pt": spine_lw,
                "tick_direction": tick_dir,
                "opposite_ticks": opp_ticks,
                "minor_ticks": x_minor_ticks,
                "x_minor_ticks": x_minor_ticks,
                "y_minor_ticks": y_minor_ticks,
                "major_tick_length_pt": maj_len if maj_len > 0 else 4.0,
                "minor_tick_length_pt": max(2.0, maj_len * 0.55),
                "title_size_pt": title_pt,
                "title_bold": title_bold,
                "tick_label_size_pt": tick_label_pt,
                "tick_label_bold": tick_label_bold,
                "series": series_list,
                "ref_lines": ref_lines,
                "legend": leg_dict,
                "annotations": annotations,
            }
        )

    # Resolve legend entries: prefer current panel, then linked twin axes, then global fallback!
    panel_label_lookup: list[dict[str, tuple[int, int]]] = []
    all_label_lookup: dict[str, tuple[int, int]] = {}
    for p_idx, p_dict in enumerate(panels):
        local_map: dict[str, tuple[int, int]] = {}
        for ser in p_dict["series"]:
            slbl = str(ser.get("label") or "").strip()
            if slbl:
                entry = (p_idx + 1, int(ser.get("_origin_slot", 1)))
                if slbl not in local_map:
                    local_map[slbl] = entry
                if slbl not in all_label_lookup:
                    all_label_lookup[slbl] = entry
        panel_label_lookup.append(local_map)
        for ser in p_dict["series"]:
            ser.pop("_origin_slot", None)

    for p_idx in raw_legend_By_panel:
        leg_d = panels[p_idx].get("legend")
        if not leg_d:
            continue
        texts_wanted: list[str] = leg_d.pop("explicit_entries", [])
        # Collect candidate layer maps: self first, then twin children/parent
        twin_idxs = [
            j for j, pd in enumerate(panels)
            if (pd.get("is_twin_right") and pd.get("twin_of") == p_idx)
            or (panels[p_idx].get("is_twin_right") and panels[p_idx].get("twin_of") == j)
        ]
        resolved: list[dict[str, Any]] = []
        for t_str in texts_wanted:
            found = panel_label_lookup[p_idx].get(t_str)
            if found is None:
                for tj in twin_idxs:
                    found = panel_label_lookup[tj].get(t_str)
                    if found is not None:
                        break
            if found is None:
                found = all_label_lookup.get(t_str)
            if found is not None:
                lay_1b, slot_1b = found
                resolved.append({"layer": lay_1b, "slot": slot_1b, "label": t_str})
        if resolved:
            leg_d["explicit_entries"] = resolved

    # Assign figure-level texts
    for ftx in fig.texts:
        if not ftx.get_visible() or not ftx.get_text().strip() or not panels:
            continue
        bb = ftx.get_window_extent(renderer=renderer)
        best_idx = 0
        best_dist = 1e18
        for idx, ax in enumerate(axes_list):
            if panels[idx].get("is_twin_right"):
                continue
            abb = ax.get_window_extent(renderer=renderer)
            d = math.hypot(bb.x0 - abb.x0, bb.y1 - abb.y1)
            if d < best_dist:
                best_dist = d
                best_idx = idx
        tl_d = axes_list[best_idx].transData.inverted().transform((bb.x0, bb.y1))
        fw_a = ftx.get_fontweight()
        is_bold = fw_a in ("bold", "heavy") or (isinstance(fw_a, (int, float)) and fw_a >= 600)
        s_clean = ftx.get_text().strip()
        panels[best_idx]["annotations"].append(
            {
                "text": s_clean,
                "coords": "data",
                "x": float(tl_d[0]),
                "y": float(tl_d[1]),
                "font_size_pt": float(ftx.get_fontsize()),
                "bold": is_bold,
                "italic": ftx.get_fontstyle() == "italic",
                "color": _rgba_to_hex(ftx.get_color()),
                "rotation": float(ftx.get_rotation()),
                "is_panel_label": len(s_clean) <= 3,
            }
        )

    return {
        "name": name,
        "page_width_in": round(float(w_in), 4),
        "page_height_in": round(float(h_in), 4),
        "source_pixel_size": [int(round(fig_w_px)), int(round(fig_h_px))],
        "panels": panels,
    }


def _line2d_to_series(ln: Any, label_override: str | None = None) -> dict[str, Any]:
    ls = ln.get_linestyle()
    mk = ln.get_marker()
    has_line = ls not in (None, "None", "none", "", " ")
    has_marker = mk not in (None, "None", "none", "", " ")
    if has_line and has_marker:
        kind = "line_symbol"
    elif has_marker:
        kind = "scatter"
    else:
        kind = "line"

    c_hex = _rgba_to_hex(ln.get_color())
    if c_hex == "none":
        c_hex = "#231F20"
    mfc = _rgba_to_hex(ln.get_markerfacecolor())
    mec = _rgba_to_hex(ln.get_markeredgecolor())
    lbl = (label_override if label_override is not None else ln.get_label()) or ""
    return {
        "kind": kind,
        "label": "" if lbl.startswith("_") else lbl,
        "x": [float(v) for v in ln.get_xdata()],
        "y": [float(v) for v in ln.get_ydata()],
        "color": c_hex,
        "line_width_pt": float(ln.get_linewidth()),
        "line_style": ls if has_line else "-",
        "marker": str(mk) if has_marker else "o",
        "symbol_size_pt": float(ln.get_markersize()),
        "marker_face_color": mfc,
        "marker_edge_color": mec if mec != "none" else c_hex,
        "marker_edge_width_pt": float(ln.get_markeredgewidth()),
    }
