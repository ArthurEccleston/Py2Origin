import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from origin_kit.latex_to_origin import latex_to_origin

CASES = [
    (r"$\sigma_{\mathrm{UTS}}$ (MPa)", r"σ\-(UTS) (MPa)"),
    (r"$J$ (mA cm$^{-2}$)", r"\i(J) (mA cm\+(-2))"),
    (r"$d_{\mathrm{G}}^{-1/2}$ (nm$^{-0.5}$)", r"\i(d)\-(G)\+(-1/2) (nm\+(-0.5))"),
    (r"$2\theta$ ($^\circ$)", r"2θ (°)"),
    (r"Annealed at $150^\circ$C for $t = 10$ min", r"Annealed at 150°C for \i(t) = 10 min"),
    (r"$\Delta H / R T$ ($\pm 5\%$)", r"Δ \i(H) / \i(R) \i(T) (± 5%)"),
    (r"Grain size $d_{\mathrm{G}} \approx 60\ \mathrm{nm}$", r"Grain size \i(d)\-(G) ≈ 60 nm"),
]

for src, expected in CASES:
    got = latex_to_origin(src)
    print(f"{src!r}\n  -> {got!r}")
    assert got == expected, f"Expected {expected!r}, got {got!r}"

print("ALL LATEX TRANSLATION TESTS PASSED!")
