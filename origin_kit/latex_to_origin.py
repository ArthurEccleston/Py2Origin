"""Recursive LaTeX math ($...$) to Origin LabTalk Rich-Text Escape Translator.

Translates Matplotlib / LaTeX scientific strings such as:
  - r"$\\sigma_{\\mathrm{UTS}}$ (MPa)"       -> "\\i(σ)\\-(UTS) (MPa)"
  - r"$J$ (mA cm$^{-2}$)"                    -> "\\i(J) (mA cm\\+(-2))"
  - r"$d_{\\mathrm{G}}^{-1/2}$ (nm$^{-0.5}$)" -> "\\i(d)\\-(G)\\+(-1/2) (nm\\+(-0.5))"
  - r"$2\\theta$ ($^\\circ$)"                -> "2\\i(θ) (°)"
  - r"Annealed at $150^\\circ$C"             -> "Annealed at 150°C"
into clean Origin LabTalk escape sequences (`\\+(...)`, `\\-(...)`, `\\i(...)`, `\\b(...)` + Unicode Greek/math).
"""

from __future__ import annotations

import re

GREEK_And_SYMBOLS: dict[str, str] = {
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "Gamma": "Γ",
    "delta": "δ",
    "Delta": "Δ",
    "epsilon": "ε",
    "varepsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "vartheta": "θ",
    "Theta": "Θ",
    "kappa": "κ",
    "lambda": "λ",
    "Lambda": "Λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "Xi": "Ξ",
    "pi": "π",
    "Pi": "Π",
    "rho": "ρ",
    "varrho": "ρ",
    "sigma": "σ",
    "Sigma": "Σ",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "φ",
    "varphi": "φ",
    "Phi": "Φ",
    "chi": "χ",
    "psi": "ψ",
    "Psi": "Ψ",
    "omega": "ω",
    "Omega": "Ω",
    # Operators & units
    "pm": "±",
    "mp": "∓",
    "times": "×",
    "cdot": "·",
    "circ": "°",
    "AA": "Å",
    "approx": "≈",
    "sim": "~",
    "leq": "≤",
    "le": "≤",
    "geq": "≥",
    "ge": "≥",
    "neq": "≠",
    "ne": "≠",
    "infty": "∞",
    "rightarrow": "→",
    "to": "→",
    "leftarrow": "←",
    "leftrightarrow": "↔",
    "partial": "∂",
    "nabla": "∇",
    "degree": "°",
    "%": "%",
    "_": "_",
}

SPACE_COMMANDS: dict[str, str] = {
    ",": " ",
    ";": " ",
    ":": " ",
    " ": " ",
    "!": "",
    "quad": " ",
    "qquad": "  ",
}

FONT_MODES: dict[str, str] = {
    "mathrm": "upright",
    "text": "upright",
    "textrm": "upright",
    "mathsf": "upright",
    "operatorname": "upright",
    "mathbf": "bold",
    "textbf": "bold",
    "bm": "bold",
    "mathit": "italic",
    "textit": "italic",
}


def latex_to_origin(text: str) -> str:
    """Convert a string possibly containing `$...$` LaTeX math spans into Origin rich-text syntax."""
    if not text:
        return ""
    # Replace escaped dollar \$ temporarily
    s = str(text).replace("\\$", "\x00DOLLAR\x00")
    if "$" not in s and "\\" not in s:
        return s.replace("\x00DOLLAR\x00", "$")

    # Split by $...$ math regions
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "$":
            j = s.find("$", i + 1)
            if j != -1:
                math_body = s[i + 1 : j]
                out.append(_convert_math_expr(math_body, mode="math"))
                i = j + 1
                continue
        # Outside $...$: still handle standalone \circ / \pm / \AA / \mu if user omitted $
        if s[i] == "\\":
            cmd, next_i = _read_command(s, i)
            if cmd in GREEK_And_SYMBOLS:
                out.append(GREEK_And_SYMBOLS[cmd])
                i = next_i
                continue
        out.append(s[i])
        i += 1

    res = "".join(out).replace("\x00DOLLAR\x00", "$")
    # Merge adjacent \i(a)\i(b) -> \i(ab) for cleaner Origin strings
    res = re.sub(r"\\i\(([^()\\]+)\)\\i\(([^()\\]+)\)", r"\\i(\1\2)", res)
    return res


def _read_command(s: str, pos: int) -> tuple[str, int]:
    """Read a backslash command starting at `s[pos] == '\\'`."""
    n = len(s)
    if pos + 1 >= n:
        return "", pos + 1
    ch = s[pos + 1]
    if not ch.isalpha():
        return ch, pos + 2
    j = pos + 1
    while j < n and s[j].isalpha():
        j += 1
    return s[pos + 1 : j], j


def _read_group(s: str, pos: int) -> tuple[str, int]:
    """Read either a `{...}` balanced group or a single token/command starting at `pos`."""
    n = len(s)
    while pos < n and s[pos] == " ":
        pos += 1
    if pos >= n:
        return "", pos
    if s[pos] == "{":
        depth = 1
        j = pos + 1
        while j < n and depth > 0:
            if s[j] == "{" and (j == 0 or s[j - 1] != "\\"):
                depth += 1
            elif s[j] == "}" and (j == 0 or s[j - 1] != "\\"):
                depth -= 1
            j += 1
        return s[pos + 1 : j - 1] if depth == 0 else s[pos + 1 : j], j
    if s[pos] == "\\":
        cmd, j = _read_command(s, pos)
        if cmd in FONT_MODES and j < n and s[j] == "{":
            grp, k = _read_group(s, j)
            return f"\\{cmd}{{{grp}}}", k
        return f"\\{cmd}", j
    # For unbraced `^-2` or `^+2`, capture sign + digits together
    if s[pos] in "+-" and pos + 1 < n and s[pos + 1].isdigit():
        j = pos + 1
        while j < n and s[j].isdigit():
            j += 1
        return s[pos:j], j
    return s[pos], pos + 1


def _convert_math_expr(expr: str, mode: str = "math") -> str:
    """Recursively convert inside a LaTeX math span.

    mode:
      - 'math': single Latin variables italicized via \\i(...), numbers/operators upright
      - 'upright': inside \\mathrm / \\text (no auto-italics)
      - 'bold': inside \\mathbf
      - 'italic': inside \\mathit
    """
    out: list[str] = []
    i = 0
    n = len(expr)

    while i < n:
        ch = expr[i]
        if ch == "{":
            grp, next_i = _read_group(expr, i)
            out.append(_convert_math_expr(grp, mode=mode))
            i = next_i
            continue

        if ch in ("^", "_"):
            is_sup = ch == "^"
            grp, next_i = _read_group(expr, i + 1)
            # Subscripts that are multi-letter uppercase words like _{UTS} or _{max} are conventionally upright
            sub_mode = mode
            if not is_sup and mode == "math" and len(grp) >= 2 and grp.isalpha():
                sub_mode = "upright"
            inner = _convert_math_expr(grp, mode=sub_mode)
            if is_sup and inner.strip() == "°":
                out.append("°")
            elif inner:
                tag = "\\+" if is_sup else "\\-"
                out.append(f"{tag}({inner})")
            i = next_i
            continue

        if ch == "\\":
            cmd, next_i = _read_command(expr, i)
            if cmd in ("left", "right", "limits", "displaystyle", "textstyle"):
                i = next_i
                continue
            if cmd in SPACE_COMMANDS:
                out.append(SPACE_COMMANDS[cmd])
                i = next_i
                continue
            if cmd in FONT_MODES:
                target_mode = FONT_MODES[cmd]
                grp, k = _read_group(expr, next_i)
                converted = _convert_math_expr(grp, mode="upright" if target_mode in ("upright", "bold") else "italic")
                if target_mode == "bold" and converted:
                    out.append(f"\\b({converted})")
                elif target_mode == "italic" and converted:
                    out.append(f"\\i({converted})")
                else:
                    out.append(converted)
                i = k
                continue
            if cmd == "frac":
                num_g, k1 = _read_group(expr, next_i)
                den_g, k2 = _read_group(expr, k1)
                num_s = _convert_math_expr(num_g, mode=mode)
                den_s = _convert_math_expr(den_g, mode=mode)
                n_wrap = f"({num_s})" if len(num_s) > 2 else num_s
                d_wrap = f"({den_s})" if len(den_s) > 2 else den_s
                out.append(f"{n_wrap}/{d_wrap}")
                i = k2
                continue
            if cmd == "sqrt":
                rad_g, k1 = _read_group(expr, next_i)
                out.append(f"√({_convert_math_expr(rad_g, mode=mode)})")
                i = k1
                continue
            if cmd in GREEK_And_SYMBOLS:
                sym = GREEK_And_SYMBOLS[cmd]
                # Lowercase Greek physical variables in math mode: keep clean Unicode (or italic if desired;
                # Arial Unicode Greek glyphs α, σ, ε, θ look crisp and standard in Origin without \i slant distortion)
                out.append(sym)
                i = next_i
                continue
            # Unknown command: emit name literally
            out.append(cmd)
            i = next_i
            continue

        # Plain characters inside math mode
        if ch.isalpha() and mode == "math":
            # Collect contiguous alphabetic run
            j = i + 1
            while j < n and expr[j].isalpha():
                j += 1
            word = expr[i:j]
            # Standard math functions stay upright; variables become italic
            if word in ("sin", "cos", "tan", "log", "ln", "exp", "min", "max", "lim"):
                out.append(word)
            else:
                out.append(f"\\i({word})")
            i = j
            continue

        out.append(ch)
        i += 1

    return "".join(out)
