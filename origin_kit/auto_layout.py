"""Smart layout collision avoidance (legend vs data) and post-render canvas clipping auto-healer."""

from __future__ import annotations

import re
from .latex_to_origin import latex_to_origin


def _visible_text_len(raw: str) -> int:
    """Estimate visible rendered character count after stripping LaTeX/Origin formatting escapes."""
    rich = latex_to_origin(str(raw))
    # Strip \i(...), \b(...), \+(...), \-(...) wrappers while keeping inner text
    prev = None
    while prev != rich:
        prev = rich
        rich = re.sub(r"\\[ib+\-]\(([^()]*)\)", r"\1", rich)
    return max(1, len(rich.strip()))
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


def _to_norm(val: float, a0: float, a1: float, is_log: bool) -> float:
    if is_log and val > 0 and a0 > 0 and a1 > 0:
        la0, la1 = math.log10(a0), math.log10(a1)
        if abs(la1 - la0) < 1e-12:
            return 0.5
        return (math.log10(val) - la0) / (la1 - la0)
    if abs(a1 - a0) < 1e-12:
        return 0.5
    return (val - a0) / (a1 - a0)


def _from_norm(frac: float, a0: float, a1: float, is_log: bool) -> float:
    if is_log and a0 > 0 and a1 > 0:
        la0, la1 = math.log10(a0), math.log10(a1)
        return 10.0 ** (la0 + frac * (la1 - la0))
    return a0 + frac * (a1 - a0)


def _rasterize_segment(grid: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> None:
    gh, gw = grid.shape
    steps = max(4, int(max(abs(x1 - x0) * gw, abs(y1 - y0) * gh) * 2.0))
    for k in range(steps + 1):
        t = k / float(steps)
        xf = x0 + t * (x1 - x0)
        yf = y0 + t * (y1 - y0)
        if 0.0 <= xf <= 1.0 and 0.0 <= yf <= 1.0:
            gx = min(gw - 1, max(0, int(xf * gw)))
            gy = min(gh - 1, max(0, int(yf * gh)))
            grid[gy, gx] = 1


def avoid_legend_collisions_in_ir(ir: dict[str, Any], force_check: bool = True) -> list[str]:
    """Check every panel's legend against plotted data and relocate to nearest clean whitespace if overlapping."""
    actions: list[str] = []
    panels = ir.get("panels", [])
    gw, gh = 48, 48

    for pi, pan in enumerate(panels):
        leg = pan.get("legend")
        if not leg or not leg.get("show", True):
            continue

        xlim = pan.get("xlim")
        ylim = pan.get("ylim")
        if not xlim or not ylim:
            continue
        x0, x1 = float(xlim[0]), float(xlim[1])
        y0, y1 = float(ylim[0]), float(ylim[1])
        xlog = pan.get("xscale") == "log"
        ylog = pan.get("yscale") == "log"

        # Build occupancy grid in normalized [0..1] x [0..1] (y=0 bottom, y=1 top)
        occ = np.zeros((gh, gw), dtype=np.uint8)

        # Mark any child `is_inset` panels overlapping this panel as obstacles (with padding for inset tick labels!)
        p_box = pan.get("box_pct", [18.0, 6.0, 76.0, 76.0])
        pl0, pt0, pw0, ph0 = float(p_box[0]), float(p_box[1]), max(1e-6, float(p_box[2])), max(1e-6, float(p_box[3]))
        for other_i, other in enumerate(panels):
            if other_i == pi or not other.get("is_inset"):
                continue
            ob = other.get("box_pct", [0, 0, 0, 0])
            # Check if `other` is inside `pan`
            if ob[0] >= pl0 and ob[1] >= pt0 and (ob[0] + ob[2]) <= (pl0 + pw0 + 1.0) and (ob[1] + ob[3]) <= (pt0 + ph0 + 1.0):
                ix0_f = max(0.0, (float(ob[0]) - pl0) / pw0 - 0.10)
                ix1_f = min(1.0, (float(ob[0] + ob[2]) - pl0) / pw0 + 0.03)
                # Note: top% runs downward from top, whereas grid y runs upward from bottom (0..1)
                iy1_f = min(1.0, 1.0 - (float(ob[1]) - pt0) / ph0 + 0.04)
                iy0_f = max(0.0, 1.0 - (float(ob[1] + ob[3]) - pt0) / ph0 - 0.10)
                gx0 = max(0, min(gw - 1, int(ix0_f * gw)))
                gx1 = max(0, min(gw - 1, int(math.ceil(ix1_f * gw))))
                gy0 = max(0, min(gh - 1, int(iy0_f * gh)))
                gy1 = max(0, min(gh - 1, int(math.ceil(iy1_f * gh))))
                occ[gy0 : gy1 + 1, gx0 : gx1 + 1] = 1

        # Include series from this panel AND any twin_right panel sharing this frame
        related_panels = [(pan, x0, x1, y0, y1, xlog, ylog)]
        for other in panels:
            if other.get("is_twin_right") and other.get("twin_of") == pi:
                ox = other.get("xlim") or xlim
                oy = other.get("ylim") or ylim
                related_panels.append(
                    (
                        other,
                        float(ox[0]),
                        float(ox[1]),
                        float(oy[0]),
                        float(oy[1]),
                        other.get("xscale") == "log",
                        other.get("yscale") == "log",
                    )
                )

        all_labels: list[str] = []
        for rpan, rx0, rx1, ry0, ry1, rxlog, rylog in related_panels:
            for ser in rpan.get("series", []):
                lbl = str(ser.get("label") or "").strip()
                if lbl and not lbl.startswith("_"):
                    all_labels.append(lbl)
                kind = ser.get("kind", "line")
                if kind == "histogram":
                    for b in ser.get("bins", []):
                        bx0 = _to_norm(float(b[0]), rx0, rx1, rxlog)
                        bx1 = _to_norm(float(b[1]), rx0, rx1, rxlog)
                        by1 = _to_norm(float(b[2]), ry0, ry1, rylog)
                        by0 = _to_norm(0.0, ry0, ry1, rylog)
                        gx0 = max(0, min(gw - 1, int(min(bx0, bx1) * gw)))
                        gx1 = max(0, min(gw - 1, int(max(bx0, bx1) * gw)))
                        gy0 = max(0, min(gh - 1, int(min(by0, by1) * gh)))
                        gy1 = max(0, min(gh - 1, int(max(by0, by1) * gh)))
                        occ[gy0 : gy1 + 1, gx0 : gx1 + 1] = 1
                elif kind in ("column", "stacked_column"):
                    xs = ser.get("x", [])
                    ys = ser.get("y", [])
                    for idx_b, yv in enumerate(ys):
                        if yv is None:
                            continue
                        xv = float(idx_b + 1) if len(xs) == len(ys) else float(idx_b + 1)
                        bx0 = _to_norm(xv - 0.32, rx0, rx1, rxlog)
                        bx1 = _to_norm(xv + 0.32, rx0, rx1, rxlog)
                        by1 = _to_norm(float(yv), ry0, ry1, rylog)
                        by0 = _to_norm(0.0, ry0, ry1, rylog)
                        gx0 = max(0, min(gw - 1, int(min(bx0, bx1) * gw)))
                        gx1 = max(0, min(gw - 1, int(max(bx0, bx1) * gw)))
                        gy0 = max(0, min(gh - 1, int(min(by0, by1) * gh)))
                        gy1 = max(0, min(gh - 1, int(max(by0, by1) * gh)))
                        occ[gy0 : gy1 + 1, gx0 : gx1 + 1] = 1
                elif kind == "band":
                    xs = ser.get("x", [])
                    ylo = ser.get("y_low", [])
                    yhi = ser.get("y_high", [])
                    for k in range(len(xs)):
                        xf = _to_norm(float(xs[k]), rx0, rx1, rxlog)
                        yl_f = _to_norm(float(ylo[k]), ry0, ry1, rylog)
                        yh_f = _to_norm(float(yhi[k]), ry0, ry1, rylog)
                        _rasterize_segment(occ, xf, yl_f, xf, yh_f)
                else:
                    xs = ser.get("x", [])
                    ys = ser.get("y", [])
                    prev_pt: tuple[float, float] | None = None
                    for xv, yv in zip(xs, ys):
                        if xv is None or yv is None or math.isnan(xv) or math.isnan(yv):
                            prev_pt = None
                            continue
                        xf = _to_norm(float(xv), rx0, rx1, rxlog)
                        yf = _to_norm(float(yv), ry0, ry1, rylog)
                        if 0.0 <= xf <= 1.0 and 0.0 <= yf <= 1.0:
                            occ[min(gh - 1, max(0, int(yf * gh))), min(gw - 1, max(0, int(xf * gw)))] = 1
                        if kind in ("line", "line_symbol") and prev_pt is not None:
                            _rasterize_segment(occ, prev_pt[0], prev_pt[1], xf, yf)
                        prev_pt = (xf, yf)

            # Also rasterize reference lines / zoom-indicator connector lines so legends avoid crossing them
            for rl in rpan.get("ref_lines", []):
                if rl.get("kind") == "segment":
                    sx0 = _to_norm(float(rl["x1"]), rx0, rx1, rxlog)
                    sy0 = _to_norm(float(rl["y1"]), ry0, ry1, rylog)
                    sx1 = _to_norm(float(rl["x2"]), rx0, rx1, rxlog)
                    sy1 = _to_norm(float(rl["y2"]), ry0, ry1, rylog)
                    _rasterize_segment(occ, sx0, sy0, sx1, sy1)

            # Also mark existing panel letters / annotations inside the frame so legend never covers 'A', 'B', etc.
            # Skip outside-frame labels (e.g. Nature x=-0.19, y=1.07).
            for ann in rpan.get("annotations", []):
                if ann.get("coords") == "axes_frac":
                    axf, ayf = float(ann["x"]), float(ann["y"])
                else:
                    axf = _to_norm(float(ann["x"]), rx0, rx1, rxlog)
                    ayf = _to_norm(float(ann["y"]), ry0, ry1, rylog)
                if not (0.0 <= axf <= 1.0 and 0.0 <= ayf <= 1.0):
                    continue
                gx0 = max(0, min(gw - 1, int(axf * gw)))
                gx1 = max(0, min(gw - 1, int((axf + 0.10) * gw)))
                gy0 = max(0, min(gh - 1, int((ayf - 0.10) * gh)))
                gy1 = max(0, min(gh - 1, int(ayf * gh)))
                occ[gy0 : gy1 + 1, gx0 : gx1 + 1] = 1

        if leg.get("explicit_entries"):
            all_labels = [str(e.get("label", "")) for e in leg["explicit_entries"]]
        if not all_labels:
            continue

        # Dilate obstacle grid by 1 cell for clean breathing margin
        dilated = occ.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                shifted = np.zeros_like(occ)
                sy_src = slice(max(0, -dy), gh - max(0, dy))
                sy_dst = slice(max(0, dy), gh - max(0, -dy))
                sx_src = slice(max(0, -dx), gw - max(0, dx))
                sx_dst = slice(max(0, dx), gw - max(0, -dx))
                shifted[sy_dst, sx_dst] = occ[sy_src, sx_src]
                dilated = np.maximum(dilated, shifted)

        ncol = max(1, int(leg.get("ncol", 1)))
        n_rows = (len(all_labels) + ncol - 1) // ncol
        max_chars = max((_visible_text_len(s) for s in all_labels), default=6)
        # Estimate normalized width & height of legend block relative to panel box
        box_w_in = float(ir.get("page_width_in", 4.5)) * (float(pan.get("box_pct", [18, 6, 76, 76])[2]) / 100.0)
        box_h_in = float(ir.get("page_height_in", 3.5)) * (float(pan.get("box_pct", [18, 6, 76, 76])[3]) / 100.0)
        fpt = float(leg.get("font_size_pt", 6.5))
        est_w_in = ncol * (0.22 + max_chars * (fpt * 0.46 / 72.0))
        est_h_in = n_rows * (fpt * 1.32 / 72.0)
        wf = min(0.65, max(0.16, est_w_in / max(0.8, box_w_in)))
        hf = min(0.60, max(0.08, est_h_in / max(0.8, box_h_in)))

        # Current top-left normalized position
        if leg.get("x_data") is not None and leg.get("y_data") is not None:
            cur_fx = _to_norm(float(leg["x_data"]), x0, x1, xlog)
            cur_fy = _to_norm(float(leg["y_data"]), y0, y1, ylog)
        else:
            cur_fx = float(leg.get("x_frac", 0.58))
            cur_fy = float(leg.get("y_frac", 0.90))

        def _box_hits(fx_tl: float, fy_tl: float, grid_arr: np.ndarray) -> int:
            gx0 = max(0, min(gw - 1, int(fx_tl * gw)))
            gx1 = max(0, min(gw, int(math.ceil((fx_tl + wf) * gw))))
            gy0 = max(0, min(gh - 1, int((fy_tl - hf) * gh)))
            gy1 = max(0, min(gh, int(math.ceil(fy_tl * gh))))
            if gx1 <= gx0 or gy1 <= gy0:
                return 999
            return int(grid_arr[gy0:gy1, gx0:gx1].sum())

        raw_hits = _box_hits(cur_fx, cur_fy, occ)
        if raw_hits == 0 and not (cur_fx + wf > 0.99 or cur_fy - hf < 0.01):
            continue  # Already completely collision-free!

        # Search candidate positions on a fine grid for minimum collision & closest to original preference
        margin = 0.04
        best_pos = (cur_fx, cur_fy)
        best_score = (raw_hits, _box_hits(cur_fx, cur_fy, dilated), 0.0)

        fx_cands = np.linspace(margin, max(margin, 1.0 - wf - margin), 19)
        fy_cands = np.linspace(min(1.0 - margin, hf + margin), 1.0 - margin, 19)
        for cfy in fy_cands:
            for cfx in fx_cands:
                h_raw = _box_hits(float(cfx), float(cfy), occ)
                h_dil = _box_hits(float(cfx), float(cfy), dilated)
                dist = math.hypot(float(cfx) - cur_fx, float(cfy) - cur_fy)
                # Prefer canonical corners slightly if dist is tied
                cand_score = (h_raw, h_dil, round(dist, 4))
                if cand_score < best_score:
                    best_score = cand_score
                    best_pos = (float(cfx), float(cfy))

        if best_pos != (cur_fx, cur_fy) and best_score[0] < raw_hits:
            new_fx, new_fy = best_pos
            leg["x_frac"] = round(new_fx, 4)
            leg["y_frac"] = round(new_fy, 4)
            leg["x_data"] = _from_norm(new_fx, x0, x1, xlog)
            leg["y_data"] = _from_norm(new_fy, y0, y1, ylog)
            msg = (
                f"Panel {pi + 1}: auto-relocated legend from ({cur_fx:.2f}, {cur_fy:.2f}) "
                f"to ({new_fx:.2f}, {new_fy:.2f}) (overlap cells {raw_hits} -> {best_score[0]})."
            )
            actions.append(msg)

    return actions


def heal_canvas_clipping(
    sess: Any,
    g: Any,
    ir: dict[str, Any],
    out_png_path: Path,
    export_w_px: int,
) -> list[str]:
    """Inspect outer 3-px border of exported PNG; if axis title touches edge, nudge inward and re-export."""
    actions: list[str] = []
    if not out_png_path.is_file():
        return actions

    for attempt in range(2):
        gray = np.asarray(Image.open(out_png_path).convert("L"), dtype=np.int32)
        left_ink = int((gray[:, :3] < 190).sum())
        right_ink = int((gray[:, -3:] < 190).sum())
        bottom_ink = int((gray[-3:, :] < 190).sum())
        if left_ink <= 10 and right_ink <= 10 and bottom_ink <= 10:
            break

        panels = ir.get("panels", [])
        changed = False
        if left_ink > 10 and panels:
            # Find leftmost panel(s)
            min_l = min(p.get("box_pct", [18, 6, 76, 76])[0] for p in panels if not p.get("is_twin_right"))
            for idx, p in enumerate(panels):
                if not p.get("is_twin_right") and abs(p.get("box_pct", [18])[0] - min_l) < 2.0:
                    g[idx].activate()
                    sess.exec_lt(f"page.active={idx + 1};")
                    cur_x = sess.get_float("yl.x")
                    x0, x1 = sess.get_float("layer.x.from") or 0.0, sess.get_float("layer.x.to") or 1.0
                    if cur_x is not None:
                        new_x = cur_x + 0.03 * (x1 - x0)
                        sess.exec_lt(f"yl.x={new_x};")
                        actions.append(f"Panel {idx + 1}: nudged left Y-title inward to prevent left-edge clipping.")
                        changed = True

        if bottom_ink > 10 and panels:
            max_b = max(
                p.get("box_pct", [18, 6, 76, 76])[1] + p.get("box_pct", [18, 6, 76, 76])[3]
                for p in panels
                if not p.get("is_twin_right")
            )
            for idx, p in enumerate(panels):
                b_end = p.get("box_pct", [18, 6, 76, 76])[1] + p.get("box_pct", [18, 6, 76, 76])[3]
                if not p.get("is_twin_right") and abs(b_end - max_b) < 2.0:
                    g[idx].activate()
                    sess.exec_lt(f"page.active={idx + 1};")
                    cur_y = sess.get_float("xb.y")
                    y0, y1 = sess.get_float("layer.y.from") or 0.0, sess.get_float("layer.y.to") or 1.0
                    if cur_y is not None:
                        new_y = cur_y + 0.03 * (y1 - y0)
                        sess.exec_lt(f"xb.y={new_y};")
                        actions.append(f"Panel {idx + 1}: nudged bottom X-title upward to prevent bottom-edge clipping.")
                        changed = True

        if right_ink > 10 and panels:
            for idx, p in enumerate(panels):
                if p.get("is_twin_right"):
                    g[idx].activate()
                    sess.exec_lt(f"page.active={idx + 1};")
                    cur_rx = sess.get_float("yr.x")
                    x0, x1 = sess.get_float("layer.x.from") or 0.0, sess.get_float("layer.x.to") or 1.0
                    if cur_rx is not None:
                        new_rx = cur_rx - 0.03 * (x1 - x0)
                        sess.exec_lt(f"yr.x={new_rx};")
                        actions.append(f"Panel {idx + 1}: nudged right YR-title inward to prevent right-edge clipping.")
                        changed = True

        if not changed:
            break
        sess.exec_lt("doc -uw;")
        g.save_fig(str(out_png_path), type="png", replace=True, width=export_w_px)

    return actions
