"""Science Fig. 2 style 2x2 multi-panel Matplotlib benchmark script.

Covers:
  Panel A: Multi-series solid/dashed curves + direct annotations
  Panel B: Column chart with black edges + error bars + dashed reference line
  Panel C: Multi-group scatter (filled + black-edged, hollow rings) + borderless legend
  Panel D: Line+symbol temporal stability curve + rotated annotation
"""

import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial"],
    "axes.linewidth": 0.6,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.major.size": 3.8,
    "ytick.major.size": 3.8,
    "xtick.minor.visible": True,
    "ytick.minor.visible": True,
    "xtick.minor.size": 2.0,
    "ytick.minor.size": 2.0,
    "xtick.labelsize": 7.0,
    "ytick.labelsize": 7.0,
    "axes.labelsize": 7.5,
})

fig = plt.figure(figsize=(4.75, 4.00), dpi=300)

# Explicit clean 2x2 boxes matching Science layout
boxes = [
    [0.12, 0.57, 0.36, 0.38],  # A (top-left)
    [0.60, 0.57, 0.36, 0.38],  # B (top-right)
    [0.12, 0.11, 0.36, 0.38],  # C (bottom-left)
    [0.60, 0.11, 0.36, 0.38],  # D (bottom-right)
]

# --- Panel A: Engineering stress-strain curves ---
ax1 = fig.add_axes(boxes[0])
eps1 = np.linspace(0, 3.2, 40)
ax1.plot(eps1, 910 * (1 - np.exp(-eps1 / 0.85)), color="#CB0505", lw=1.1, label="GSD-113")
eps2 = np.linspace(0, 2.9, 36)
ax1.plot(eps2, 775 * (1 - np.exp(-eps2 / 0.80)), color="#EA644B", lw=1.0, label="GSD-68")
eps3 = np.linspace(0, 1.8, 25)
ax1.plot(eps3, 720 * (1 - np.exp(-eps3 / 0.72)), color="#00559C", lw=1.0, label="RD Cu")
eps4 = np.linspace(0, 2.4, 30)
ax1.plot(eps4, 640 * (1 - np.exp(-eps4 / 0.75)), color="#231F20", lw=0.9, ls="--", label="NG Cu")
ax1.set_xlim(0, 4.0)
ax1.set_ylim(0, 1000)
ax1.set_xticks([0, 1, 2, 3, 4])
ax1.set_yticks([0, 200, 400, 600, 800, 1000])
ax1.set_xlabel("Engineering strain (%)")
ax1.set_ylabel("Engineering stress (MPa)")
ax1.legend(loc="lower right", frameon=False, fontsize=6.5)
ax1.text(0.05, 0.90, "A", transform=ax1.transAxes, fontsize=9.0, fontweight="bold", color="#231F20")

# --- Panel B: Column + error bars + reference line ---
ax2 = fig.add_axes(boxes[1])
cats = ["NG", "RD", "GSD-68", "GSD-113"]
uts = [630, 701, 761, 889]
errs = [27, 12, 27, 18]
x_pos = np.arange(len(cats))
ax2.bar(x_pos, uts, width=0.55, yerr=errs, capsize=2.5, color="#EA644B", edgecolor="#231F20", linewidth=0.6,
        error_kw={"elinewidth": 0.6, "ecolor": "#231F20"})
ax2.axhline(700, color="#7F7F7F", lw=0.6, ls="--")
ax2.set_xticks(x_pos)
ax2.set_xticklabels(cats)
ax2.set_ylim(0, 1050)
ax2.set_yticks([0, 200, 400, 600, 800, 1000])
ax2.set_xlabel("Foil architecture")
ax2.set_ylabel("UTS (MPa)")
ax2.text(0.05, 0.90, "B", transform=ax2.transAxes, fontsize=9.0, fontweight="bold", color="#231F20")

# --- Panel C: Multi-group scatter (filled + black edge vs hollow circles) ---
ax3 = fig.add_axes(boxes[2])
ax3.plot([3.2, 2.9, 2.8], [889, 761, 688], ls="None", marker="o", ms=5.2,
         mfc="#CB0505", mec="#231F20", mew=0.6, label="GSD Cu")
ax3.plot([1.8], [701], ls="None", marker="s", ms=5.0,
         mfc="#00559C", mec="#231F20", mew=0.6, label="RD Cu")
ax3.plot([1.5, 2.1, 2.6, 3.4, 4.1, 4.8], [520, 460, 390, 340, 310, 260], ls="None", marker="o", ms=4.8,
         mfc="none", mec="#00559C", mew=0.7, label="Conventional Cu")
ax3.set_xlim(0, 6.0)
ax3.set_ylim(0, 1000)
ax3.set_xticks([0, 1, 2, 3, 4, 5, 6])
ax3.set_yticks([0, 200, 400, 600, 800, 1000])
ax3.set_xlabel("Elongation (%)")
ax3.set_ylabel("UTS (MPa)")
ax3.legend(loc="lower left", frameon=False, fontsize=6.5)
ax3.text(0.05, 0.90, "C", transform=ax3.transAxes, fontsize=9.0, fontweight="bold", color="#231F20")

# --- Panel D: Line+symbol stability + rotated text ---
ax4 = fig.add_axes(boxes[3])
t_hr = [0, 24, 120, 360, 720, 1000]
h_gsd = [2.72, 2.70, 2.69, 2.71, 2.70, 2.69]
h_ng = [1.95, 1.38, 1.18, 1.15, 1.14, 1.13]
ax4.errorbar(t_hr, h_gsd, yerr=[0.08]*6, fmt="-o", color="#CB0505", lw=1.0, ms=4.2,
             mfc="#CB0505", mec="#231F20", elinewidth=0.6, capsize=2, label="GSD-113")
ax4.errorbar(t_hr, h_ng, yerr=[0.07]*6, fmt="-s", color="#231F20", lw=1.0, ms=4.0,
             mfc="#231F20", mec="#231F20", elinewidth=0.6, capsize=2, label="NG Cu")
ax4.set_xlim(-50, 1080)
ax4.set_ylim(0.8, 3.1)
ax4.set_xticks([0, 200, 400, 600, 800, 1000])
ax4.set_yticks([1.0, 1.5, 2.0, 2.5, 3.0])
ax4.set_xlabel("Storage time (h)")
ax4.set_ylabel("Hardness (GPa)")
ax4.legend(loc="center right", frameon=False, fontsize=6.5)
ax4.text(0.05, 0.90, "D", transform=ax4.transAxes, fontsize=9.0, fontweight="bold", color="#231F20")

if __name__ == "__main__":
    plt.show()
