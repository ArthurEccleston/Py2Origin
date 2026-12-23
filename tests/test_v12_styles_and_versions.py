import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from origin_kit.auto_layout import avoid_legend_collisions_in_ir
from origin_kit.renderer import apply_style_overlay, list_available_styles
from origin_kit.session import OriginSession, load_habits
from origin_kit.versions import (
    CONFIG_LOCAL_PATH,
    infer_version_from_file_and_path,
    infer_version_from_org_ver,
    normalize_version_key,
    resolve_target_executable,
    set_origin_target,
    get_origin_target,
)


def test_only_international_journals_and_ppt() -> None:
    styles = list_available_styles()
    assert set(styles) == {"science", "nature", "acs", "wiley", "elsevier", "ppt"}, styles
    habits_text = json.dumps(load_habits(), ensure_ascii=False).lower()
    for banned in ("thesis", "毕业", "硕博", "学位论文", "宋体", "simsun", "gb/t", "国标", "cnki"):
        assert banned not in habits_text, f"Found disallowed domestic preset token: {banned}"
    print("[PASS] test_only_international_journals_and_ppt")


def _sample_ir() -> dict:
    return {
        "name": "TestFig",
        "panels": [
            {
                "xlabel": "Strain (%)",
                "ylabel": "Stress (MPa)",
                "xlim": [0, 4],
                "ylim": [0, 1000],
                "series": [
                    {"kind": "line", "label": "S1", "x": [0, 2, 4], "y": [0, 400, 800], "color": "#112233"},
                    {"kind": "scatter", "label": "S2", "x": [0, 2, 4], "y": [50, 350, 600], "color": "#445566", "marker_face_color": "none"},
                ],
                "legend": {"show": True, "x_frac": 0.55, "y_frac": 0.25},
                "annotations": [{"text": "(A)", "coords": "axes_frac", "x": 0.04, "y": 0.94, "is_panel_label": True}],
            },
            {
                "xlabel": "Time (s)",
                "ylabel": "Current (mA)",
                "xlim": [0, 10],
                "ylim": [0, 50],
                "y_axis_color": "#00559C",
                "ylabel_color": "#00559C",
                "series": [{"kind": "line", "label": "I1", "x": [0, 5, 10], "y": [10, 20, 40], "color": "#AA0000"}],
                "legend": {"show": True, "x_frac": 0.15, "y_frac": 0.85},
                "annotations": [{"text": "B", "coords": "axes_frac", "x": 0.04, "y": 0.94, "is_panel_label": True}],
            },
            {
                "is_twin_right": True,
                "twin_of": 1,
                "ylabel": "Voltage (V)",
                "y_axis_color": "#008844",
                "ylabel_color": "#008844",
                "xlim": [0, 10],
                "ylim": [0, 5],
                "series": [{"kind": "line", "label": "V1", "x": [0, 5, 10], "y": [1, 3, 4], "color": "#008844"}],
                "annotations": [],
            },
        ],
    }


def test_international_style_overlays() -> None:
    base = _sample_ir()

    # Nature: open L-frame, outward ticks, outside lowercase a/b, auto preset -> 1x2
    nat = apply_style_overlay(base, "nature", "auto", recolor=True)
    assert nat["applied_preset"] == "1x2"
    p0, p1, ptwin = nat["panels"]
    assert p0["frame_closed"] is False
    assert p0["tick_direction"] == "out"
    assert p0["annotations"][0]["text"] == "a"
    assert p0["annotations"][0]["x"] < 0 and p0["annotations"][0]["y"] > 1.0
    assert p1["annotations"][0]["text"] == "b"
    assert p0["series"][0]["color"] == "#E64B35"
    # Hollow marker face_color stays 'none'
    assert p0["series"][1]["marker_face_color"] == "none"
    # Twin-right panel & its base panel keep semantic colors even with recolor=True
    assert ptwin["y_axis_color"] == "#008844"
    assert p1["y_axis_color"] == "#00559C"
    assert ptwin["box_pct"] == p1["box_pct"]

    # ACS: inside lowercase (a)
    acs = apply_style_overlay(base, "acs", "1x2")
    assert acs["panels"][0]["annotations"][0]["text"] == "(a)"
    assert acs["panels"][0]["annotations"][0]["x"] > 0
    assert acs["panels"][0]["frame_closed"] is True

    # Wiley: outside lowercase (a)
    wiley = apply_style_overlay(base, "wiley", "1x2")
    assert wiley["panels"][0]["annotations"][0]["text"] == "(a)"
    assert wiley["panels"][0]["annotations"][0]["x"] < 0

    # Elsevier: 4-side inward ticks (opposite_ticks=True)
    els = apply_style_overlay(base, "elsevier", "1x2")
    assert els["panels"][0]["opposite_ticks"] is True
    assert els["panels"][0]["annotations"][0]["text"] == "(a)"

    # Science: inside uppercase A/B
    sci = apply_style_overlay(base, "science", "1x2")
    assert sci["panels"][0]["annotations"][0]["text"] == "A"
    assert sci["panels"][1]["annotations"][0]["text"] == "B"
    assert sci["panels"][0]["annotations"][0]["x"] > 0

    # Ensure auto_layout safely ignores outside-frame annotations without crashing
    actions = avoid_legend_collisions_in_ir(nat)
    assert isinstance(actions, list)
    print("[PASS] test_international_style_overlays")


def test_version_helpers_and_switcher() -> None:
    assert normalize_version_key("auto") == "auto"
    assert normalize_version_key("Origin 2025b") == "2025b"
    assert normalize_version_key("OriginPro2025b") == "2025b"
    assert normalize_version_key("10.25") == "2025b"
    assert infer_version_from_org_ver(10.0) == "2023"
    assert infer_version_from_org_ver(10.100178) == "2024"
    assert infer_version_from_org_ver(10.2512) == "2025b"
    assert infer_version_from_file_and_path("10.0.0.154", r"C:\Program Files\OriginLab\Origin2023\Origin64.exe") == "2023"
    assert infer_version_from_file_and_path("10.1.0.178", r"D:\Origin\Origin64.exe") == "2024"
    assert infer_version_from_file_and_path("10.2.5.100", r"C:\Program Files\OriginLab\Origin2025b\Origin64.exe") == "2025b"

    # Non-existent 2025b target resolution should cleanly report found=False with bind suggestion
    res = resolve_target_executable(
        {"version": "2025b", "exe_path": None, "known_paths": {}},
        installations=[
            {
                "version_key": "2023",
                "display_name": "OriginPro 2023",
                "exe_path": r"C:\Program Files\OriginLab\Origin2023\Origin64.exe",
                "file_version": "10.0.0.154",
                "is_com_default": True,
                "is_running": False,
            }
        ],
    )
    assert res["found"] is False
    assert "2025b" in res["suggested_cmd"]

    # Env var override priority test (without leaving dirty config)
    orig_backup = CONFIG_LOCAL_PATH.read_text(encoding="utf-8") if CONFIG_LOCAL_PATH.is_file() else None
    old_env = os.environ.get("ORIGIN_VERSION")
    try:
        os.environ["ORIGIN_VERSION"] = "2025b"
        assert get_origin_target()["version"] == "2025b"
        assert get_origin_target(override_version="2023")["version"] == "2023"
        del os.environ["ORIGIN_VERSION"]
        set_origin_target(version="2025b")
        assert get_origin_target()["version"] == "2025b"
        # Attempting to connect to unbound 2025b must raise FileNotFoundError, never silently attach to 2023!
        sess = OriginSession(origin_version="2025b")
        try:
            sess.connect()
            raise AssertionError("Expected FileNotFoundError when connecting to unbound 2025b")
        except FileNotFoundError as exc:
            assert "2025b" in str(exc)
    finally:
        if old_env is None:
            os.environ.pop("ORIGIN_VERSION", None)
        else:
            os.environ["ORIGIN_VERSION"] = old_env
        if orig_backup is not None:
            CONFIG_LOCAL_PATH.write_text(orig_backup, encoding="utf-8")
        elif CONFIG_LOCAL_PATH.exists():
            CONFIG_LOCAL_PATH.unlink()

    print("[PASS] test_version_helpers_and_switcher")


if __name__ == "__main__":
    test_only_international_journals_and_ppt()
    test_international_style_overlays()
    test_version_helpers_and_switcher()
    print("ALL V1.2 UNIT TESTS PASSED!")
