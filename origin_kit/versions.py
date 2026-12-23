"""Cross-version Origin discovery, version quirks table, target switcher (incl. 2025b), and doctor diagnostics."""

from __future__ import annotations

import ctypes
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
KIT_ROOT = PACKAGE_DIR.parent
CONFIG_LOCAL_PATH = KIT_ROOT / "config.local.json"
HABITS_PATH = PACKAGE_DIR / "habits.json"
TEMPLATES_DIR = KIT_ROOT / "templates"

_COMMON_QUIRKS: list[str] = [
    "layer.fixed=1; layer.factor=1; is required so resizing page width does not shrink fonts/lines.",
    "Physical pt must be scaled by 1000/576 when page.unit=0 and page.width=inches*1000.",
    "Never set layer.x2.showLabels=0 or layer.x2.majorTicks=0 (wipes tick numbers on all 4 axes); use layer.x2.ticks=0.",
    "To display ticks on opposite top/right spines (e.g. Elsevier), set layer.x2.showAxes=3; layer.y2.showAxes=3; (showAxes=1 draws spine line only).",
    "Never call doc -ddde (triggers blocking UAC #32770 modal dialog).",
    "Never combine multiple -flags in a single `set <plot>` command (silently resets color to black).",
    "Use `plotxy` with comma-separated columns !(1,2,3) and plot:=203/213 for columns+errorbars.",
    "Pass type='tif' (not 'tiff') to save_fig to avoid silent extension normalization.",
    "Check decoded pixel arrays instead of PNG file bytes when testing LabTalk property effects.",
]

VERSION_PROFILES: dict[str, dict[str, Any]] = {
    "2020": {
        "key": "2020",
        "display_name": "OriginPro 2020",
        "ver_range": [9.70, 9.749],
        "default_dir_names": ["Origin2020", "OriginPro2020"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": False,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": _COMMON_QUIRKS + ["Older 9.7 line/symbol gap setting may ignore system.symbol.lineGap."],
    },
    "2021": {
        "key": "2021",
        "display_name": "OriginPro 2021",
        "ver_range": [9.80, 9.849],
        "default_dir_names": ["Origin2021", "OriginPro2021"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": list(_COMMON_QUIRKS),
    },
    "2022": {
        "key": "2022",
        "display_name": "OriginPro 2022",
        "ver_range": [9.90, 9.949],
        "default_dir_names": ["Origin2022", "OriginPro2022"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": list(_COMMON_QUIRKS),
    },
    "2023": {
        "key": "2023",
        "display_name": "OriginPro 2023",
        "ver_range": [10.00, 10.049],
        "default_dir_names": ["Origin2023", "OriginPro2023"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": _COMMON_QUIRKS
        + [
            "Verified primary baseline on this kit (FileVersion 10.0.0.154).",
            "system.symbol.lineGap defaults to 30.0 (white gap before symbols); renderer explicitly sets 0.",
            "template_saveas uses template:= and filepath:= (not filename:=).",
            "COM LocalServer32 may be registered under WOW6432Node (32-bit registry view).",
        ],
    },
    "2023b": {
        "key": "2023b",
        "display_name": "OriginPro 2023b",
        "ver_range": [10.05, 10.099],
        "default_dir_names": ["Origin2023b", "OriginPro2023b"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": list(_COMMON_QUIRKS),
    },
    "2024": {
        "key": "2024",
        "display_name": "OriginPro 2024",
        "ver_range": [10.10, 10.149],
        "default_dir_names": ["Origin2024", "OriginPro2024", "Origin"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": _COMMON_QUIRKS
        + [
            "Verified on dual-install machines (org_ver=10.100178, e.g., D:\\Origin\\Origin64.exe).",
            "Any op.xxx() call before op.attach() triggers lazy OriginExt.Application() and may launch the COM-default version.",
            "plot.change_data requires keyword arguments (x='C', y='D'); positional args raise TypeError.",
            "hidden=True pages are omitted from op.pages(); hold object refs to clean up, and do not read obj.lname after destroy().",
        ],
    },
    "2024b": {
        "key": "2024b",
        "display_name": "OriginPro 2024b",
        "ver_range": [10.15, 10.199],
        "default_dir_names": ["Origin2024b", "OriginPro2024b"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": list(_COMMON_QUIRKS),
    },
    "2025": {
        "key": "2025",
        "display_name": "OriginPro 2025",
        "ver_range": [10.20, 10.249],
        "default_dir_names": ["Origin2025", "OriginPro2025"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": list(_COMMON_QUIRKS),
    },
    "2025b": {
        "key": "2025b",
        "display_name": "OriginPro 2025b",
        "ver_range": [10.25, 10.299],
        "default_dir_names": ["Origin2025b", "OriginPro2025b"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": _COMMON_QUIRKS
        + [
            "On dual-install machines, COM registry LocalServer32 may point to Origin2025b even when another version is used interactively.",
            "Always launch target Origin64.exe first and verify op.org_ver() falls in [10.25, 10.299] after attach().",
            "Verify template_saveas and system.symbol.lineGap behavior after first connection on a live Origin 2025b host via `doctor --probe-com`.",
        ],
    },
    "2026": {
        "key": "2026",
        "display_name": "OriginPro 2026",
        "ver_range": [10.30, 10.399],
        "default_dir_names": ["Origin2026", "OriginPro2026"],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": list(_COMMON_QUIRKS),
    },
    "generic": {
        "key": "generic",
        "display_name": "Origin (Generic)",
        "ver_range": [0.0, 99.9],
        "default_dir_names": [],
        "pt_scale": 1000.0 / 576.0,
        "supports_symbol_line_gap": True,
        "requires_layer_fixed_factor": True,
        "tif_export_type": "tif",
        "quirks": list(_COMMON_QUIRKS),
    },
}

SELECTABLE_VERSION_KEYS = ["auto", "2020", "2021", "2022", "2023", "2023b", "2024", "2024b", "2025", "2025b", "2026"]


def normalize_version_key(raw: str | None) -> str:
    """Normalize user-provided Origin version strings (e.g. 'Origin 2025b', '10.25') to canonical keys."""
    if raw is None:
        return "auto"
    s = str(raw).strip().lower()
    if not s or s in ("auto", "default", "com"):
        return "auto"
    # Direct key match
    if s in VERSION_PROFILES:
        return s
    # Strip prefixes like "originpro", "origin", whitespace, underscores, dashes
    compact = re.sub(r"^(originpro|origin)", "", s)
    compact = re.sub(r"[\s_\-]+", "", compact)
    if compact in VERSION_PROFILES:
        return compact
    # Numeric org_ver fallback (e.g. "10.25", "10.100178")
    try:
        return infer_version_from_org_ver(float(compact))
    except ValueError:
        pass
    raise ValueError(f"Unsupported Origin version specifier {raw!r}; expected one of: {SELECTABLE_VERSION_KEYS}")


def infer_version_from_org_ver(org_ver: float | None) -> str:
    """Map Origin's numeric op.org_ver() (e.g. 10.0, 10.100178, 10.25) to a version key."""
    if org_ver is None:
        return "generic"
    v = float(org_ver)
    for key, prof in VERSION_PROFILES.items():
        if key == "generic":
            continue
        lo, hi = prof["ver_range"]
        if lo <= v <= hi:
            return key
    return "generic"


def infer_version_from_file_and_path(file_version: str | None, exe_path: str | None = None) -> str:
    """Infer Origin version key from PE FileVersion (e.g. '10.0.0.154') and/or directory name."""
    if exe_path:
        path_norm = exe_path.lower()
        # Match longer keys first (e.g. 2025b before 2025)
        for key in sorted((k for k in VERSION_PROFILES if k != "generic"), key=len, reverse=True):
            if re.search(rf"origin(?:pro)?[\s_\-]*{re.escape(key)}(?:[^0-9a-z]|$)", path_norm):
                return key
    if file_version:
        parts = file_version.split(".")
        if len(parts) >= 2:
            try:
                major = int(parts[0])
                minor = int(parts[1])
                build = int(parts[2]) if len(parts) >= 3 else 0
                # Origin PE FileVersion uses e.g. 10.0.0.154 (2023), 10.1.0.x (2024), 10.2.5.x (2025b)
                pseudo = major + minor * 0.1 + (0.05 if build >= 5 else 0.0)
                if pseudo >= 9.0:
                    return infer_version_from_org_ver(pseudo)
            except ValueError:
                pass
    return "generic"


def get_version_profile(version_key: str | None) -> dict[str, Any]:
    key = version_key or "generic"
    if key in VERSION_PROFILES:
        return dict(VERSION_PROFILES[key])
    try:
        nk = normalize_version_key(key)
        return dict(VERSION_PROFILES.get(nk, VERSION_PROFILES["generic"]))
    except ValueError:
        return dict(VERSION_PROFILES["generic"])


def resolve_long_path(path_str: str) -> str:
    """Expand Windows 8.3 short paths (e.g. C:\\PROGRA~1\\ORIGIN~1\\...) into full long paths."""
    if not path_str:
        return ""
    cleaned = path_str.strip().strip('"')
    if os.name != "nt":
        return cleaned
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetLongPathNameW(cleaned, buf, len(buf))
        if n and n < len(buf):
            return buf.value
    except Exception:
        pass
    return cleaned


def _extract_exe_from_local_server(cmd: str) -> str:
    s = (cmd or "").strip()
    if not s:
        return ""
    if s.startswith('"'):
        end = s.find('"', 1)
        return s[1:end] if end > 1 else s.strip('"')
    # Handle unquoted path with arguments like /Automation
    m = re.match(r"^(.*?\.exe)\b", s, flags=re.IGNORECASE)
    return m.group(1).strip() if m else s.split()[0]


def get_exe_file_version(exe_path: str | Path) -> str | None:
    """Read PE FileVersion string (e.g. '10.0.0.154') on Windows via win32api."""
    if os.name != "nt":
        return None
    p = Path(exe_path)
    if not p.is_file():
        return None
    try:
        import win32api

        info = win32api.GetFileVersionInfo(str(p), "\\")
        ms, ls = info["FileVersionMS"], info["FileVersionLS"]
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return None


def _norm_exe_key(path_str: str) -> str:
    if not path_str:
        return ""
    try:
        return os.path.normcase(str(Path(resolve_long_path(path_str)).resolve()))
    except Exception:
        return os.path.normcase(os.path.normpath(path_str))


def same_exe_path(a: str | Path | None, b: str | Path | None) -> bool:
    if not a or not b:
        return False
    return _norm_exe_key(str(a)) == _norm_exe_key(str(b))


def get_com_registry_info() -> dict[str, Any]:
    """Query HKCR COM registration for Origin ProgIDs across both 64-bit and 32-bit registry views."""
    result: dict[str, Any] = {"progids": {}, "default_exe_path": None, "default_version_key": None}
    if os.name != "nt":
        return result
    import winreg

    for prog in ("Origin.ApplicationSI", "Origin.Application", "Origin.ApplicationCOMSI"):
        entry: dict[str, Any] = {"clsid": None, "local_server_raw": None, "exe_path": None, "registry_view": None, "exists": False}
        try:
            k = winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog}\CLSID")
            clsid = winreg.QueryValueEx(k, "")[0]
            winreg.CloseKey(k)
            entry["clsid"] = clsid
        except OSError as exc:
            entry["error"] = str(exc)
            result["progids"][prog] = entry
            continue

        for view_name, flag in (
            ("64-bit", winreg.KEY_READ | winreg.KEY_WOW64_64KEY),
            ("32-bit", winreg.KEY_READ | winreg.KEY_WOW64_32KEY),
        ):
            try:
                k2 = winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32", 0, flag)
                raw = winreg.QueryValueEx(k2, "")[0]
                winreg.CloseKey(k2)
                exe_raw = _extract_exe_from_local_server(str(raw))
                exe_long = resolve_long_path(exe_raw)
                exists = Path(exe_long).is_file() if exe_long else False
                fver = get_exe_file_version(exe_long) if exists else None
                vkey = infer_version_from_file_and_path(fver, exe_long) if exe_long else "generic"
                entry.update(
                    {
                        "local_server_raw": str(raw),
                        "exe_path": exe_long,
                        "registry_view": view_name,
                        "exists": exists,
                        "file_version": fver,
                        "version_key": vkey,
                    }
                )
                break
            except OSError:
                continue

        result["progids"][prog] = entry

    si = result["progids"].get("Origin.ApplicationSI", {})
    if si.get("exe_path"):
        result["default_exe_path"] = si["exe_path"]
        result["default_version_key"] = si.get("version_key")
    return result


def list_running_origin_processes() -> list[dict[str, Any]]:
    """Return all running Origin64.exe processes with PID, long exe path, PE version, and inferred version key."""
    if os.name != "nt":
        return []
    procs: list[dict[str, Any]] = []
    try:
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='Origin64.exe'\" | "
                "ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)\" }",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        ).stdout
    except Exception:
        return procs

    for line in out.splitlines():
        if "|" not in line:
            continue
        pid_s, _, raw_path = line.partition("|")
        try:
            pid = int(pid_s.strip())
        except ValueError:
            continue
        long_path = resolve_long_path(raw_path.strip())
        fver = get_exe_file_version(long_path) if long_path else None
        vkey = infer_version_from_file_and_path(fver, long_path) if long_path else "generic"
        procs.append(
            {
                "pid": pid,
                "exe_path": long_path,
                "file_version": fver,
                "version_key": vkey,
                "display_name": get_version_profile(vkey)["display_name"],
            }
        )
    return procs


def load_local_config() -> dict[str, Any]:
    if not CONFIG_LOCAL_PATH.is_file():
        return {}
    try:
        return json.loads(CONFIG_LOCAL_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_local_config(cfg: dict[str, Any]) -> None:
    CONFIG_LOCAL_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _default_target_block() -> dict[str, Any]:
    return {
        "version": "auto",
        "exe_path": None,
        "strict_version_check": True,
        "known_paths": {"2025b": None},
    }


def get_origin_target(
    override_version: str | None = None,
    override_exe: str | None = None,
    override_strict: bool | None = None,
) -> dict[str, Any]:
    """Resolve effective Origin target configuration.

    Priority: explicit args > env vars > config.local.json['origin_target'] > default ('auto').
    """
    cfg = load_local_config()
    stored = dict(_default_target_block())
    raw_stored = cfg.get("origin_target")
    if isinstance(raw_stored, dict):
        kp = dict(stored["known_paths"])
        if isinstance(raw_stored.get("known_paths"), dict):
            kp.update(raw_stored["known_paths"])
        stored.update(raw_stored)
        stored["known_paths"] = kp

    env_ver = os.environ.get("ORIGIN_KIT_VERSION") or os.environ.get("ORIGIN_VERSION")
    env_exe = (
        os.environ.get("ORIGIN_KIT_EXE")
        or os.environ.get("ORIGIN_EXE")
        or os.environ.get("ORIGIN_BRIDGE_EXE")
    )

    source = "default"
    version_raw = stored.get("version", "auto")
    exe_raw = stored.get("exe_path")
    if raw_stored:
        source = "config.local.json"
    if env_ver or env_exe:
        source = "env"
        if env_ver:
            version_raw = env_ver
        if env_exe:
            exe_raw = env_exe
    if override_version is not None or override_exe is not None:
        source = "override"
        if override_version is not None:
            version_raw = override_version
        if override_exe is not None:
            exe_raw = override_exe

    ver_key = normalize_version_key(version_raw)
    strict = bool(stored.get("strict_version_check", True)) if override_strict is None else bool(override_strict)
    exe_clean = resolve_long_path(exe_raw) if exe_raw else None

    return {
        "version": ver_key,
        "exe_path": exe_clean,
        "strict_version_check": strict,
        "known_paths": dict(stored.get("known_paths", {"2025b": None})),
        "source": source,
    }


def set_origin_target(
    version: str | None = None,
    exe_path: str | None = None,
    strict_version_check: bool | None = None,
    register_known: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Persist Origin target switching preferences in config.local.json (preserving python_exe/kit_root)."""
    cfg = load_local_config()
    cur = dict(_default_target_block())
    raw_stored = cfg.get("origin_target")
    if isinstance(raw_stored, dict):
        kp = dict(cur["known_paths"])
        if isinstance(raw_stored.get("known_paths"), dict):
            kp.update(raw_stored["known_paths"])
        cur.update(raw_stored)
        cur["known_paths"] = kp

    if version is not None:
        norm_ver = normalize_version_key(version)
        cur["version"] = norm_ver
        # Clear stale explicit exe_path when switching versions unless a new exe_path is supplied
        if exe_path is None:
            cur["exe_path"] = None

    if exe_path is not None:
        resolved = resolve_long_path(exe_path) if exe_path.strip() else None
        cur["exe_path"] = resolved
        if resolved and cur.get("version") and cur["version"] != "auto":
            cur["known_paths"][cur["version"]] = resolved

    if register_known is not None:
        rk_ver = normalize_version_key(register_known[0])
        if rk_ver == "auto":
            raise ValueError("Cannot register known_path for 'auto'; pass a concrete version like '2025b'.")
        cur["known_paths"][rk_ver] = resolve_long_path(register_known[1])

    if strict_version_check is not None:
        cur["strict_version_check"] = bool(strict_version_check)

    cfg["origin_target"] = cur
    save_local_config(cfg)
    return get_origin_target()


def discover_origin_installations(
    extra_paths: list[str] | None = None,
    com_info: dict[str, Any] | None = None,
    running: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Scan registry, known config paths, running processes, and common install roots for Origin64.exe."""
    com = com_info if com_info is not None else get_com_registry_info()
    procs = running if running is not None else list_running_origin_processes()
    com_default_exe = com.get("default_exe_path") or ""
    running_keys = {_norm_exe_key(p["exe_path"]) for p in procs if p.get("exe_path")}

    candidate_exes: list[str] = []
    empty_shells: list[str] = []
    seen_shells: set[str] = set()

    if com_default_exe:
        candidate_exes.append(com_default_exe)
    for p in procs:
        if p.get("exe_path"):
            candidate_exes.append(p["exe_path"])

    target = get_origin_target()
    if target.get("exe_path"):
        candidate_exes.append(target["exe_path"])
    for kp in (target.get("known_paths") or {}).values():
        if kp:
            candidate_exes.append(str(kp))
    for ep in extra_paths or []:
        if ep:
            candidate_exes.append(str(ep))

    # Common Windows install roots
    scan_roots = [
        Path(r"C:\Program Files\OriginLab"),
        Path(r"C:\Program Files (x86)\OriginLab"),
        Path(r"D:\OriginLab"),
        Path(r"E:\OriginLab"),
    ]
    for root in scan_roots:
        if not root.is_dir():
            continue
        try:
            for child in sorted(root.iterdir()):
                if not child.is_dir() or "origin" not in child.name.lower():
                    continue
                exe = child / "Origin64.exe"
                if exe.is_file():
                    candidate_exes.append(str(exe))
                else:
                    norm_dir = os.path.normcase(str(child))
                    if norm_dir not in seen_shells:
                        seen_shells.add(norm_dir)
                        empty_shells.append(str(child))
        except OSError:
            pass

    for direct in (Path(r"D:\Origin"), Path(r"E:\Origin")):
        if direct.is_dir() and (direct / "Origin64.exe").is_file():
            candidate_exes.append(str(direct / "Origin64.exe"))
    for drive in (Path(r"D:\\"), Path(r"E:\\")):
        if not drive.is_dir():
            continue
        try:
            for child in sorted(drive.iterdir()):
                if child.is_dir() and re.match(r"^origin(?:pro)?\d{4}b?$", child.name, re.IGNORECASE):
                    exe = child / "Origin64.exe"
                    if exe.is_file():
                        candidate_exes.append(str(exe))
        except OSError:
            pass

    found: list[dict[str, Any]] = []
    seen_exe: set[str] = set()
    for raw in candidate_exes:
        long_p = resolve_long_path(raw)
        if not long_p:
            continue
        p = Path(long_p)
        if not p.is_file():
            continue
        k = _norm_exe_key(long_p)
        if k in seen_exe:
            continue
        seen_exe.add(k)
        fver = get_exe_file_version(long_p)
        vkey = infer_version_from_file_and_path(fver, long_p)
        found.append(
            {
                "version_key": vkey,
                "display_name": get_version_profile(vkey)["display_name"],
                "exe_path": str(p.resolve()),
                "file_version": fver,
                "is_com_default": same_exe_path(long_p, com_default_exe),
                "is_running": k in running_keys,
            }
        )

    found.sort(key=lambda item: (item["version_key"], item["exe_path"]))
    return found, empty_shells


def resolve_target_executable(
    target: dict[str, Any],
    installations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resolve the concrete Origin64.exe path and version profile for a target block."""
    ver = target.get("version", "auto")
    explicit_exe = target.get("exe_path")
    known_paths = target.get("known_paths") or {}

    if installations is None:
        installations, _ = discover_origin_installations()

    # Case 1: explicit exe_path provided
    if explicit_exe:
        p = Path(resolve_long_path(explicit_exe))
        if p.is_file():
            fver = get_exe_file_version(p)
            inferred = infer_version_from_file_and_path(fver, str(p))
            eff_ver = ver if ver != "auto" else inferred
            return {
                "found": True,
                "version_key": eff_ver,
                "exe_path": str(p.resolve()),
                "file_version": fver,
                "profile": get_version_profile(eff_ver),
                "reason": "explicit_exe_path",
            }
        return {
            "found": False,
            "version_key": ver,
            "exe_path": str(p),
            "file_version": None,
            "profile": get_version_profile(ver),
            "reason": f"Configured exe_path does not exist: {p}",
            "suggested_cmd": (
                f'origin_kit target --version {ver} --exe "C:\\path\\to\\Origin64.exe"'
                if ver != "auto"
                else 'origin_kit target --version auto'
            ),
        }

    # Case 2: auto -> follow COM default or first discovered install
    if ver == "auto":
        com_def = next((i for i in installations if i.get("is_com_default")), None)
        chosen = com_def or (installations[0] if installations else None)
        if chosen:
            return {
                "found": True,
                "version_key": chosen["version_key"],
                "exe_path": chosen["exe_path"],
                "file_version": chosen.get("file_version"),
                "profile": get_version_profile(chosen["version_key"]),
                "reason": "com_default" if com_def else "first_discovered_install",
            }
        return {
            "found": False,
            "version_key": "generic",
            "exe_path": None,
            "file_version": None,
            "profile": get_version_profile("generic"),
            "reason": "No Origin64.exe installation detected on this machine.",
            "suggested_cmd": 'origin_kit target --version 2025b --exe "C:\\path\\to\\Origin2025b\\Origin64.exe"',
        }

    # Case 3: explicit version (e.g. '2025b') -> check known_paths first, then discovered installs
    kp = known_paths.get(ver)
    if kp and Path(resolve_long_path(kp)).is_file():
        p = Path(resolve_long_path(kp)).resolve()
        fver = get_exe_file_version(p)
        return {
            "found": True,
            "version_key": ver,
            "exe_path": str(p),
            "file_version": fver,
            "profile": get_version_profile(ver),
            "reason": "known_paths",
        }

    match = next((i for i in installations if i.get("version_key") == ver), None)
    if match:
        return {
            "found": True,
            "version_key": ver,
            "exe_path": match["exe_path"],
            "file_version": match.get("file_version"),
            "profile": get_version_profile(ver),
            "reason": "discovered_install",
        }

    available = [f"{i['version_key']} ({i['exe_path']})" for i in installations]
    avail_hint = ", ".join(available) if available else "none"
    return {
        "found": False,
        "version_key": ver,
        "exe_path": None,
        "file_version": None,
        "profile": get_version_profile(ver),
        "reason": f"Origin {ver} was not found automatically. Discovered installs: {avail_hint}",
        "suggested_cmd": f'origin_kit target --version {ver} --exe "C:\\path\\to\\Origin{ver}\\Origin64.exe"',
    }


def _check_python_deps() -> dict[str, Any]:
    deps: dict[str, Any] = {}
    for mod_name in ("originpro", "OriginExt", "win32com", "matplotlib", "PIL", "numpy"):
        try:
            m = importlib.import_module(mod_name)
            ver = getattr(m, "__version__", None) or getattr(m, "VERSION", None) or "installed"
            deps[mod_name] = {"ok": True, "version": str(ver)}
        except Exception as exc:
            deps[mod_name] = {"ok": False, "error": str(exc)}
    return {
        "executable": sys.executable,
        "version": sys.version.split()[0],
        "dependencies": deps,
        "all_ok": all(v["ok"] for v in deps.values()),
    }


def _check_styles_and_templates() -> dict[str, Any]:
    styles_info: dict[str, Any] = {}
    if HABITS_PATH.is_file():
        habits = json.loads(HABITS_PATH.read_text(encoding="utf-8"))
        for name, st in habits.get("styles", {}).items():
            styles_info[name] = {
                "presets": list(st.get("presets", {}).keys()),
                "frame_closed": st.get("frame_closed"),
                "tick_direction": st.get("tick_direction"),
                "panel_label_case": st.get("panel_label_case"),
                "panel_label_inside": st.get("panel_label_inside"),
                "panel_label_parens": st.get("panel_label_parens", False),
            }
    idx_file = TEMPLATES_DIR / "index.json"
    tpl_total = 0
    tpl_present = 0
    missing_tpl: list[str] = []
    if idx_file.is_file():
        items = json.loads(idx_file.read_text(encoding="utf-8"))
        tpl_total = len(items)
        for item in items:
            raw_otpu = str(item.get("otpu_path", ""))
            otpu = Path(raw_otpu) if raw_otpu else Path()
            if raw_otpu and not otpu.is_absolute():
                otpu = (KIT_ROOT / otpu).resolve()
            if (not raw_otpu or not otpu.is_file()) and item.get("slug"):
                otpu = TEMPLATES_DIR / f"{item['slug']}.otpu"
            if otpu.is_file():
                tpl_present += 1
            else:
                missing_tpl.append(item.get("slug", str(otpu)))
    return {
        "styles": styles_info,
        "templates_indexed": tpl_total,
        "templates_present": tpl_present,
        "templates_missing": missing_tpl,
    }


def run_doctor(probe_com: bool = False) -> dict[str, Any]:
    """Run full environment, COM registry, multi-version conflict, template, and 2025b switcher diagnostics."""
    py_info = _check_python_deps()
    com_info = get_com_registry_info()
    running = list_running_origin_processes()
    installs, empty_shells = discover_origin_installations(com_info=com_info, running=running)
    target = get_origin_target()
    resolved = resolve_target_executable(target, installations=installs)
    tpl_info = _check_styles_and_templates()

    target_2025b = resolve_target_executable(
        {"version": "2025b", "exe_path": None, "known_paths": target.get("known_paths", {})},
        installations=installs,
    )

    recommendations: list[str] = []
    status = "ok"

    if not py_info["all_ok"]:
        status = "error"
        missing = [k for k, v in py_info["dependencies"].items() if not v["ok"]]
        recommendations.append(f"Install missing Python packages: {', '.join(missing)}")

    if not resolved["found"]:
        status = "error"
        recommendations.append(resolved["reason"])
        if resolved.get("suggested_cmd"):
            recommendations.append(f"Bind executable or switch back: {resolved['suggested_cmd']}")

    if empty_shells:
        if status == "ok":
            status = "warning"
        recommendations.append(
            f"Detected empty shell Origin directorie(s) without Origin64.exe: {', '.join(empty_shells)}"
        )

    # Check multi-version conflict between running processes and active target
    if resolved["found"] and running:
        target_exe = resolved["exe_path"]
        running_target = any(same_exe_path(p["exe_path"], target_exe) for p in running)
        other_running = [p for p in running if not same_exe_path(p["exe_path"], target_exe)]
        if other_running and not running_target:
            status = "warning"
            others = ", ".join(f"{p['display_name']} (PID {p['pid']})" for p in other_running)
            recommendations.append(
                f"Version conflict: target is {resolved['profile']['display_name']}, "
                f"but running instance is {others}. Close the other Origin before switching."
            )

    if tpl_info["templates_missing"]:
        if status == "ok":
            status = "warning"
        recommendations.append(
            f"Missing .otpu template files ({len(tpl_info['templates_missing'])}); run `origin_kit templates build`."
        )

    com_probe: dict[str, Any] | None = None
    if probe_com:
        from .session import OriginSession

        sess = OriginSession(visible=True, persistent=True)
        try:
            sess.connect()
            import originpro as op

            com_probe = {
                "ok": True,
                "org_ver": sess.org_ver,
                "connected_version": sess.version_key,
                "display_name": sess.version_profile.get("display_name"),
                "exe_dir": op.path("e"),
                "uff_dir": op.path("u"),
                "error": None,
            }
        except Exception as exc:
            status = "error"
            com_probe = {"ok": False, "error": str(exc)}
            recommendations.append(f"COM probe failed: {exc}")
        finally:
            sess.close(exit_origin=False)

    return {
        "status": status,
        "python": py_info,
        "com_registry": com_info,
        "installations": installs,
        "empty_shell_dirs": empty_shells,
        "running_processes": running,
        "target": {
            "config": target,
            "resolved": {k: v for k, v in resolved.items() if k != "profile"},
            "display_name": resolved["profile"]["display_name"],
            "quirks": resolved["profile"].get("quirks", []),
        },
        "switch_entry_2025b": {
            "ready": target_2025b["found"],
            "exe_path": target_2025b.get("exe_path"),
            "switch_cmd": 'origin_kit target --version 2025b',
            "bind_cmd": 'origin_kit target --version 2025b --exe "C:\\Program Files\\OriginLab\\Origin2025b\\Origin64.exe"',
        },
        "styles_and_templates": tpl_info,
        "com_probe": com_probe,
        "recommendations": recommendations,
    }


def format_doctor_report(report: dict[str, Any]) -> str:
    """Format doctor JSON report into a clean human-readable summary."""
    lines = [f"=== Py2Origin Doctor [{report['status'].upper()}] ==="]
    py = report["python"]
    lines.append(f"Python: {py['version']} ({py['executable']})")
    dep_items = [
        f"{k}={'OK(' + v['version'] + ')' if v['ok'] else 'MISSING'}"
        for k, v in py["dependencies"].items()
    ]
    lines.append("  Deps: " + ", ".join(dep_items))

    com = report["com_registry"]
    si = com.get("progids", {}).get("Origin.ApplicationSI", {})
    lines.append(
        f"COM Default (Origin.ApplicationSI): "
        f"{si.get('exe_path') or 'NOT FOUND'} "
        f"[view={si.get('registry_view')}, ver={si.get('version_key')}, fileVer={si.get('file_version')}]"
    )

    lines.append(f"Installed Origin versions ({len(report['installations'])}):")
    for inst in report["installations"]:
        tags = []
        if inst["is_com_default"]:
            tags.append("COM-default")
        if inst["is_running"]:
            tags.append("running")
        tag_str = f" [{', '.join(tags)}]" if tags else ""
        lines.append(
            f"  - {inst['display_name']} ({inst['version_key']}): {inst['exe_path']} "
            f"(FileVer={inst.get('file_version')}){tag_str}"
        )
    if report["empty_shell_dirs"]:
        lines.append("Empty shell dirs: " + ", ".join(report["empty_shell_dirs"]))

    tgt = report["target"]
    lines.append(
        f"Active Target: version={tgt['config']['version']} (source={tgt['config']['source']}) "
        f"-> {tgt['display_name']} | found={tgt['resolved']['found']} | exe={tgt['resolved'].get('exe_path')}"
    )

    sw = report["switch_entry_2025b"]
    lines.append(
        f"Origin 2025b Switch Entry: {'READY (' + str(sw['exe_path']) + ')' if sw['ready'] else 'NOT INSTALLED / UNBOUND'}"
    )
    if not sw["ready"]:
        lines.append(f"  Bind when available: {sw['bind_cmd']}")

    st = report["styles_and_templates"]
    lines.append(
        f"Styles ({len(st['styles'])}): {', '.join(st['styles'].keys())} | "
        f"Templates: {st['templates_present']}/{st['templates_indexed']} present"
    )

    if report.get("com_probe") is not None:
        cp = report["com_probe"]
        if cp.get("ok"):
            lines.append(
                f"COM Probe: OK -> {cp['display_name']} (org_ver={cp['org_ver']}, exe_dir={cp['exe_dir']})"
            )
        else:
            lines.append(f"COM Probe: FAILED -> {cp.get('error')}")

    if report["recommendations"]:
        lines.append("Recommendations:")
        for rec in report["recommendations"]:
            lines.append(f"  * {rec}")

    return "\n".join(lines)
