"""5-Dimensional Deep Verification & 3-Panel Pixel Diff Heatmap Diagnostic Engine.

Checks:
  1. Property readback parity: layer count, xlim/ylim, quantized title sizes, independent X/Y minor
     ticks, and fixed decimal places (trailing zero preservation).
  2. Axis frame pixel alignment: verifies each subplot's 4 frame borders match within <= 3 px.
  3. Data-point pixel ink/color hit rate across all curves and scatter points.
  4. Layout collision & clipping warnings: detects curves crossing into legend boxes or text touching borders.
  5. Smoothed pixel-level visual fidelity score (filters 1-px font hinting noise to highlight real layout,
     tick, symbol, or label discrepancies) + 3-panel `[Reference | Origin | Pixel Diff Heatmap]` image.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .renderer import ORIGIN_PT_SCALE
from .session import quantize_half_pt


def _hex_to_rgb(h: str) -> tuple[int, int, int] | None:
    if not h or h.lower() in ("none", "transparent"):
        return None
    s = h.lstrip("#")
    if len(s) != 6:
        return None
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _detect_frame_edges(gray: np.ndarray, exp_l: int, exp_t: int, exp_r: int, exp_b: int, tol: int = 18) -> dict[str, int | None]:
    """Locate dark axis frame lines near expected pixel coordinates."""
    h, w = gray.shape
    dark = gray < 140
    span_w = max(10, exp_r - exp_l)
    span_h = max(10, exp_b - exp_t)

    def _best_col(cx: int) -> int | None:
        lo, hi = max(0, cx - tol), min(w, cx + tol + 1)
        y0, y1 = max(0, exp_t), min(h, exp_b)
        if lo >= hi or y0 >= y1:
            return None
        counts = dark[y0:y1, lo:hi].sum(axis=0)
        best = int(np.argmax(counts))
        return (lo + best) if counts[best] > span_h * 0.45 else None

    def _best_row(cy: int) -> int | None:
        lo, hi = max(0, cy - tol), min(h, cy + tol + 1)
        x0, x1 = max(0, exp_l), min(w, exp_r)
        if lo >= hi or x0 >= x1:
            return None
        counts = dark[lo:hi, x0:x1].sum(axis=1)
        best = int(np.argmax(counts))
        return (lo + best) if counts[best] > span_w * 0.45 else None

    return {
        "left": _best_col(exp_l),
        "right": _best_col(exp_r),
        "top": _best_row(exp_t),
        "bottom": _best_row(exp_b),
    }


def verify_render_result(
    ir: dict[str, Any],
    render_res: dict[str, Any],
    ref_png_path: str | Path | None = None,
    comparison_png_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run 5-dimensional deep verification and build a 3-panel diagnostic image."""
    snap = render_res.get("snapshot", {})
    orig_png = Path(render_res["png_path"])
    im_orig = Image.open(orig_png).convert("RGB")
    img_w, img_h = im_orig.size
    arr_orig = np.asarray(im_orig, dtype=np.int32)
    gray_orig = np.asarray(im_orig.convert("L"), dtype=np.int32)

    has_ref = bool(ref_png_path and Path(ref_png_path).is_file())
    im_ref: Image.Image | None = None
    gray_ref: np.ndarray | None = None
    if has_ref:
        im_ref = Image.open(Path(ref_png_path)).convert("RGB")
        if im_ref.size != im_orig.size:
            im_ref = im_ref.resize(im_orig.size, Image.Resampling.LANCZOS)
        gray_ref = np.asarray(im_ref.convert("L"), dtype=np.int32)

    issues: list[str] = []
    layout_warnings: list[str] = []
    panel_checks: list[dict[str, Any]] = []

    expected_panels = ir.get("panels", [])
    actual_layers = snap.get("layers", [])
    if len(actual_layers) != len(expected_panels):
        issues.append(f"Layer count mismatch: expected {len(expected_panels)}, got {len(actual_layers)}")

    total_pts = 0
    hit_pts = 0

    for idx, pan in enumerate(expected_panels):
        if idx >= len(actual_layers):
            break
        lay = actual_layers[idx]
        is_twin = bool(pan.get("is_twin_right", False))
        has_bars = any(s.get("kind") in ("column", "stacked_column") for s in pan.get("series", []))

        # 1. Readback checks: xlim, ylim, title fsize, X/Y minor ticks, X/Y decimal places
        xlim = pan.get("xlim")
        ylim = pan.get("ylim")
        if xlim and not is_twin:
            gx0, gx1 = lay["x"].get("from"), lay["x"].get("to")
            if gx0 is not None and abs(gx0 - xlim[0]) > 1e-3 * max(1.0, abs(xlim[0])):
                issues.append(f"Panel {idx + 1} x.from mismatch: expected {xlim[0]}, got {gx0}")
            if gx1 is not None and abs(gx1 - xlim[1]) > 1e-3 * max(1.0, abs(xlim[1])):
                issues.append(f"Panel {idx + 1} x.to mismatch: expected {xlim[1]}, got {gx1}")
        if ylim:
            gy0, gy1 = lay["y"].get("from"), lay["y"].get("to")
            if gy0 is not None and abs(gy0 - ylim[0]) > 1e-3 * max(1.0, abs(ylim[0])):
                issues.append(f"Panel {idx + 1} y.from mismatch: expected {ylim[0]}, got {gy0}")
            if gy1 is not None and abs(gy1 - ylim[1]) > 1e-3 * max(1.0, abs(ylim[1])):
                issues.append(f"Panel {idx + 1} y.to mismatch: expected {ylim[1]}, got {gy1}")

        exp_tpt = quantize_half_pt(float(pan.get("title_size_pt", 7.5)) * ORIGIN_PT_SCALE)
        if pan.get("xlabel") and not is_twin:
            got_xb = lay["titles"].get("xb_fsize")
            if got_xb is not None and abs(got_xb - exp_tpt) > 0.15:
                issues.append(f"Panel {idx + 1} xb.fsize mismatch: expected {exp_tpt}, got {got_xb}")

        if not is_twin:
            exp_xminor = 0 if has_bars else int(pan.get("x_minor_ticks", pan.get("minor_ticks", 0)))
            exp_yminor = int(pan.get("y_minor_ticks", pan.get("minor_ticks", 0)))
            got_xminor = lay["x"].get("minorticks")
            got_yminor = lay["y"].get("minorticks")
            if got_xminor is not None and int(round(got_xminor)) != exp_xminor:
                issues.append(f"Panel {idx + 1} X minor ticks mismatch: expected {exp_xminor}, got {int(round(got_xminor))}")
            if got_yminor is not None and int(round(got_yminor)) != exp_yminor:
                issues.append(f"Panel {idx + 1} Y minor ticks mismatch: expected {exp_yminor}, got {int(round(got_yminor))}")

            if not has_bars and pan.get("x_dec_places") is not None:
                got_xd = lay["x"].get("label_decPlaces")
                if got_xd is not None and int(round(got_xd)) != int(pan["x_dec_places"]):
                    issues.append(f"Panel {idx + 1} X decimal places mismatch: expected {pan['x_dec_places']}, got {got_xd}")
            if pan.get("y_dec_places") is not None:
                got_yd = lay["y"].get("label_decPlaces")
                if got_yd is not None and int(round(got_yd)) != int(pan["y_dec_places"]):
                    issues.append(f"Panel {idx + 1} Y decimal places mismatch: expected {pan['y_dec_places']}, got {got_yd}")

        # 2. Frame pixel alignment check (if reference PNG exists)
        geom = lay["geometry_pct"]
        L = geom["left"] / 100.0
        T = geom["top"] / 100.0
        W = geom["width"] / 100.0
        H = geom["height"] / 100.0
        exp_l = int(round(L * img_w))
        exp_r = int(round((L + W) * img_w))
        exp_t = int(round(T * img_h))
        exp_b = int(round((T + H) * img_h))

        frame_max_shift_px = 0
        if gray_ref is not None:
            e_orig = _detect_frame_edges(gray_orig, exp_l, exp_t, exp_r, exp_b)
            e_ref = _detect_frame_edges(gray_ref, exp_l, exp_t, exp_r, exp_b)
            for side in ("left", "right", "top", "bottom"):
                vo, vr = e_orig[side], e_ref[side]
                if vo is not None and vr is not None:
                    shift = abs(vo - vr)
                    frame_max_shift_px = max(frame_max_shift_px, shift)
                    if shift > 3:
                        issues.append(f"Panel {idx + 1} {side} axis border shifted by {shift} px (ref={vr}, origin={vo})")

        # 3. Data-point pixel hit check + 4. Legend-curve overlap check
        p_hits = 0
        p_total = 0
        x0 = lay["x"].get("from")
        x1 = lay["x"].get("to")
        y0 = lay["y"].get("from")
        y1 = lay["y"].get("to")
        if (
            pan.get("xscale", "linear") == "linear"
            and pan.get("yscale", "linear") == "linear"
            and None not in (x0, x1, y0, y1)
            and abs(x1 - x0) > 1e-12
            and abs(y1 - y0) > 1e-12
        ):
            rad = max(8, int(round(img_w * 0.012)))
            leg = pan.get("legend")
            leg_box_data: tuple[float, float, float, float] | None = None
            if leg and leg.get("show") and leg.get("x_data") is not None and leg.get("y_data") is not None:
                n_entries = sum(1 for s in pan.get("series", []) if s.get("label") and not str(s["label"]).startswith("_"))
                lx0 = float(leg["x_data"])
                ly1 = float(leg["y_data"])
                # Approximate legend width/height in data units for curve-crossing warning
                lx1 = lx0 + 0.28 * abs(x1 - x0)
                ly0 = ly1 - min(0.45, 0.075 * max(1, n_entries)) * abs(y1 - y0)
                leg_box_data = (min(lx0, lx1), max(lx0, lx1), min(ly0, ly1), max(ly0, ly1))

            for ser in pan.get("series", []):
                if ser.get("kind") in ("column", "stacked_column", "histogram", "band"):
                    continue
                rgb = _hex_to_rgb(ser.get("color", ""))
                if rgb is None:
                    continue
                xs = ser.get("x", [])
                ys = ser.get("y", [])
                if leg_box_data is not None:
                    bx0, bx1, by0, by1 = leg_box_data
                    crossed = any(
                        xv is not None and yv is not None and bx0 <= xv <= bx1 and by0 <= yv <= by1
                        for xv, yv in zip(xs, ys)
                    )
                    if crossed:
                        layout_warnings.append(
                            f"Panel {idx + 1}: series {ser.get('label') or ser.get('color')!r} passes through legend area "
                            "(inherited from source legend placement; change legend loc if undesired)."
                        )

                step = max(1, len(xs) // 25)
                for xv, yv in list(zip(xs, ys))[::step]:
                    if xv is None or yv is None or math.isnan(xv) or math.isnan(yv):
                        continue
                    if not (min(x0, x1) <= xv <= max(x0, x1) and min(y0, y1) <= yv <= max(y0, y1)):
                        continue
                    px = int(round((L + (xv - x0) / (x1 - x0) * W) * img_w))
                    py = int(round((T + (1.0 - (yv - y0) / (y1 - y0)) * H) * img_h))
                    x_lo, x_hi = max(0, px - rad), min(img_w, px + rad + 1)
                    y_lo, y_hi = max(0, py - rad), min(img_h, py + rad + 1)
                    patch = arr_orig[y_lo:y_hi, x_lo:x_hi]
                    if patch.size == 0:
                        continue
                    p_total += 1
                    dist_color = np.sqrt(np.sum((patch - np.array(rgb, dtype=np.int32)) ** 2, axis=-1))
                    non_white = np.any(patch < 225, axis=-1)
                    if float(np.min(dist_color)) < 95.0 or bool(np.any(non_white)):
                        p_hits += 1

        total_pts += p_total
        hit_pts += p_hits
        panel_checks.append(
            {
                "panel": idx + 1,
                "plots_in_origin": len(lay.get("plots", [])),
                "frame_max_shift_px": frame_max_shift_px,
                "points_checked": p_total,
                "points_hit": p_hits,
                "hit_rate": round(p_hits / p_total, 3) if p_total > 0 else 1.0,
            }
        )

    # Check canvas border clipping (ink touching outer 2 px of exported PNG)
    border_ink = (
        int((gray_orig[:2, :] < 200).sum())
        + int((gray_orig[-2:, :] < 200).sum())
        + int((gray_orig[:, :2] < 200).sum())
        + int((gray_orig[:, -2:] < 200).sum())
    )
    if border_ink > 12:
        layout_warnings.append(f"Outer 2-px canvas edge has {border_ink} dark pixels (text or axis may be clipped).")

    overall_hit_rate = round(hit_pts / total_pts, 4) if total_pts > 0 else 1.0
    if total_pts >= 5 and overall_hit_rate < 0.85:
        issues.append(f"Low pixel hit rate ({overall_hit_rate:.1%}); check layer geometry or axis range.")

    # 5. Smoothed pixel-level visual fidelity metrics + 3-panel Diff Heatmap
    comp_saved: str | None = None
    visual_metrics: dict[str, Any] | None = None
    if im_ref is not None:
        out_cmp = (
            Path(comparison_png_path).resolve()
            if comparison_png_path
            else orig_png.with_name(orig_png.stem + "_compare.png")
        )
        origin_ver = render_res.get("origin_version") or snap.get("origin_version") or ""
        origin_label = f"Origin {origin_ver}" if origin_ver and origin_ver != "generic" else "Origin"
        comp_saved, visual_metrics = build_diagnostic_triptych(im_ref, im_orig, out_cmp, origin_label=origin_label)

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "layout_warnings": layout_warnings,
        "origin_image_size_px": [img_w, img_h],
        "overall_point_hit_rate": overall_hit_rate,
        "visual_fidelity": visual_metrics,
        "panels": panel_checks,
        "comparison_png": comp_saved,
    }


def build_diagnostic_triptych(
    im_ref: Image.Image,
    im_orig: Image.Image,
    out_png: Path,
    origin_label: str = "Origin",
) -> tuple[str, dict[str, Any]]:
    """Build 3-panel `[Reference (Matplotlib) | Origin | Pixel Diff Heatmap]` and compute fidelity metrics."""
    # Gaussian blur (radius=1.4) absorbs 1-px FreeType vs GDI font hinting differences while preserving real layout shifts
    sm_ref = np.asarray(im_ref.filter(ImageFilter.GaussianBlur(radius=1.4)), dtype=np.float32)
    sm_orig = np.asarray(im_orig.filter(ImageFilter.GaussianBlur(radius=1.4)), dtype=np.float32)

    diff_rgb = np.max(np.abs(sm_ref - sm_orig), axis=-1)  # 0..255 per pixel
    mean_abs_diff = float(np.mean(diff_rgb))
    sig_mask = diff_rgb > 48.0
    sig_diff_pct = round(float(np.mean(sig_mask)) * 100.0, 3)
    # Visual match score (100 = identical, penalized by significant structural/layout mismatch)
    match_score = round(max(0.0, 100.0 - sig_diff_pct * 2.5), 2)

    # Render clean Diff Heatmap: faint ghost of reference + bright magenta/red where pixels diverge
    gray_bg = np.asarray(im_ref.convert("L"), dtype=np.float32)
    ghost = 255.0 - (255.0 - gray_bg) * 0.16
    heat = np.stack([ghost, ghost, ghost], axis=-1)

    # Soft yellow-orange for minor 28..48 glyph kerning differences; vivid red-magenta for >48 real differences
    minor_mask = (diff_rgb > 28.0) & (~sig_mask)
    heat[minor_mask] = np.array([255.0, 190.0, 70.0], dtype=np.float32)
    strength = np.clip((diff_rgb[sig_mask] - 48.0) / 140.0, 0.35, 1.0)[:, None]
    heat[sig_mask] = (1.0 - strength) * np.array([255.0, 120.0, 130.0]) + strength * np.array([220.0, 10.0, 60.0])
    im_diff = Image.fromarray(np.clip(heat, 0, 255).astype(np.uint8), mode="RGB")

    w, h = im_orig.size
    header_h = max(46, h // 16)
    gap = max(14, h // 45)
    pad = gap
    canvas_w = pad * 2 + w * 3 + gap * 2
    canvas_h = header_h + h + pad

    canvas = Image.new("RGB", (canvas_w, canvas_h), (244, 246, 249))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arialbd.ttf", size=max(15, header_h // 2))
    except Exception:
        font = ImageFont.load_default()

    y_txt = header_h // 5
    draw.text((pad + 6, y_txt), f"1. Reference (Matplotlib) [{w}x{h}]", fill=(35, 31, 32), font=font)
    draw.text((pad + w + gap + 6, y_txt), f"2. {origin_label} (.opju) [{w}x{h}]", fill=(180, 15, 20), font=font)
    draw.text(
        (pad + (w + gap) * 2 + 6, y_txt),
        f"3. Diff Heatmap (Match: {match_score}% | Diff>48: {sig_diff_pct}%)",
        fill=(140, 20, 90),
        font=font,
    )

    canvas.paste(im_ref, (pad, header_h))
    canvas.paste(im_orig, (pad + w + gap, header_h))
    canvas.paste(im_diff, (pad + (w + gap) * 2, header_h))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)

    metrics = {
        "visual_match_score": match_score,
        "significant_diff_pixel_pct": sig_diff_pct,
        "mean_abs_diff_0_255": round(mean_abs_diff, 3),
    }
    return str(out_png), metrics
