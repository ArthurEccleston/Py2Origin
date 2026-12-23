"""v1.1 Comprehensive Benchmark:
  Panel A: Shaded confidence envelope (`fill_between`) + Zoom Inset (`inset_axes` + zoom box) + LaTeX
  Panel B: Colored Dual-Y axis (`twinx`) + Cross-layer merged legend + LaTeX superscripts/subscripts
  Panel C: Contiguous Grain-Size Histogram (`ax.hist` bars) + Gaussian Fit overlay + LaTeX math annotation
  Panel D: Intentionally colliding legend (`bbox_to_anchor` right on the curve) to test `--auto-layout` self-healing!
"""

import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial"],
    "axes.linewidth": 0.6,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.major.size": 3.6,
    "ytick.major.size": 3.6,
    "xtick.minor.visible": True,
    "ytick.minor.visible": True,
    "xtick.minor.size": 2.0,
    "ytick.minor.size": 2.0,
    "xtick.labelsize": 7.0,
    "ytick.labelsize": 7.0,
    "axes.labelsize": 7.5,
})

fig = plt.figure(figsize=(5.20, 4.20), dpi=300)

boxes = [
    [0.11, 0.57, 0.35, 0.38],  # A
    [0.57, 0.57, 0.33, 0.38],  # B (leaves right margin for right-Y title)
    [0.11, 0.11, 0.35, 0.38],  # C
    [0.57, 0.11, 0.35, 0.38],  # D
]

# --- Panel A: Shaded Envelope (`fill_between`) + Zoom Inset (`inset_axes`) ---
ax1 = fig.add_axes(boxes[0])
eps = np.linspace(0, 3.2, 45)
s_mean = 895 * (1 - np.exp(-eps / 0.72))
s_band = 24 + 10 * np.exp(-eps)
s_ng = 625 * (1 - np.exp(-eps / 0.68))

ax1.fill_between(eps, s_mean - s_band, s_mean + s_band, color="#CB0505", alpha=0.22, edgecolor="none", label=r"$\pm 1\sigma$ band")
ax1.plot(eps, s_mean, color="#CB0505", lw=1.1, label="GSD-113")
ax1.fill_between(eps[:34], s_ng[:34] - 20, s_ng[:34] + 20, color="#231F20", alpha=0.15, edgecolor="none")
ax1.plot(eps[:34], s_ng[:34], color="#231F20", lw=0.9, ls="--", label="NG Cu")

ax1.set_xlim(0, 3.5)
ax1.set_ylim(0, 1000)
ax1.set_xticks([0, 1, 2, 3])
ax1.set_yticks([0, 250, 500, 750, 1000])
ax1.set_xlabel(r"Engineering strain $\varepsilon$ (%)")
ax1.set_ylabel(r"Stress $\sigma$ (MPa)")
ax1.legend(loc="upper left", bbox_to_anchor=(0.03, 0.84), frameon=False, fontsize=6.0)
ax1.text(0.05, 0.90, "A", transform=ax1.transAxes, fontsize=9.0, fontweight="bold")

# Inset zoom on yield transition [0.4..1.2]%
axins = ax1.inset_axes([0.46, 0.13, 0.49, 0.40])
axins.fill_between(eps, s_mean - s_band, s_mean + s_band, color="#CB0505", alpha=0.22, edgecolor="none")
axins.plot(eps, s_mean, color="#CB0505", lw=1.0)
axins.plot(eps[:34], s_ng[:34], color="#231F20", lw=0.8, ls="--")
axins.set_xlim(0.4, 1.2)
axins.set_ylim(300, 780)
axins.set_xticks([0.4, 0.8, 1.2])
axins.set_yticks([400, 600])
axins.tick_params(labelsize=5.5, length=2.5)
ax1.indicate_inset_zoom(axins, edgecolor="#7F7F7F", lw=0.6, ls="--")

# --- Panel B: Colored Dual-Y (`twinx`) + LaTeX negative exponent + merged legend ---
ax2_l = fig.add_axes(boxes[1])
ax2_r = ax2_l.twinx()

j_curr = [350, 450, 550, 650, 750]
uts_v = [690, 795, 892, 865, 780]
elo_v = [2.1, 2.7, 3.3, 3.0, 2.2]

l1 = ax2_l.plot(j_curr, uts_v, "-o", color="#CB0505", lw=1.0, ms=4.2, mfc="#CB0505", mec="#231F20", label=r"$\sigma_{\mathrm{UTS}}$")
l2 = ax2_r.plot(j_curr, elo_v, "--s", color="#00559C", lw=1.0, ms=4.0, mfc="#00559C", mec="#231F20", label=r"$\delta_{\mathrm{f}}$")

ax2_l.set_xlim(300, 800)
ax2_l.set_ylim(600, 960)
ax2_r.set_ylim(1.5, 4.0)
ax2_l.set_xticks([350, 450, 550, 650, 750])
ax2_l.set_yticks([600, 700, 800, 900])
ax2_r.set_yticks([1.5, 2.0, 2.5, 3.0, 3.5, 4.0])

ax2_l.set_xlabel(r"$J$ (mA cm$^{-2}$)")
ax2_l.set_ylabel(r"$\sigma_{\mathrm{UTS}}$ (MPa)", color="#CB0505")
ax2_r.set_ylabel(r"Elongation $\delta_{\mathrm{f}}$ (%)", color="#00559C")
ax2_l.spines["left"].set_edgecolor("#CB0505")
ax2_l.tick_params(axis="y", colors="#CB0505")
ax2_r.spines["right"].set_edgecolor("#00559C")
ax2_r.tick_params(axis="y", colors="#00559C")

lns = l1 + l2
ax2_l.legend(lns, [x.get_label() for x in lns], loc="lower center", frameon=False, fontsize=6.5)
ax2_l.text(0.05, 0.90, "B", transform=ax2_l.transAxes, fontsize=9.0, fontweight="bold")

# --- Panel C: Contiguous Grain-Size Histogram + Gaussian Fit Overlay ---
ax3 = fig.add_axes(boxes[2])
edges = np.array([30, 40, 50, 60, 70, 80, 90, 100], dtype=float)
freq = np.array([4, 14, 31, 26, 15, 7, 3], dtype=float)
centers = 0.5 * (edges[:-1] + edges[1:])
ax3.bar(centers, freq, width=10.0, color="#8FD3FE", edgecolor="#231F20", linewidth=0.6, alpha=0.85, label=" Measured")

fx = np.linspace(26, 104, 60)
fy = 31.8 * np.exp(-0.5 * ((fx - 58.5) / 13.5) ** 2)
ax3.plot(fx, fy, color="#CB0505", lw=1.1, label="Gaussian fit")

ax3.set_xlim(22, 108)
ax3.set_ylim(0, 38)
ax3.set_xticks([30, 50, 70, 90])
ax3.set_yticks([0, 10, 20, 30])
ax3.set_xlabel(r"Grain size $d_{\mathrm{G}}$ (nm)")
ax3.set_ylabel("Frequency (%)")
ax3.legend(loc="upper right", frameon=False, fontsize=6.2)
ax3.text(0.56, 0.68, r"$d_{\mathrm{G}} = 60 \pm 3\ \mathrm{nm}$", transform=ax3.transAxes, fontsize=6.2, color="#CB0505")
ax3.text(0.05, 0.90, "C", transform=ax3.transAxes, fontsize=9.0, fontweight="bold")

# --- Panel D: Hall-Petch with INTENTIONALLY COLLIDING legend right on the line! ---
ax4 = fig.add_axes(boxes[3])
inv_sqrt_d = np.array([0.08, 0.10, 0.12, 0.13, 0.14])
hp_fit_x = np.linspace(0.07, 0.15, 30)
ax4.plot(hp_fit_x, 120 + 5400 * hp_fit_x, "--", color="#7F7F7F", lw=0.8, label="Hall-Petch line")
ax4.plot(inv_sqrt_d, [555, 665, 760, 825, 889], "o", ms=5.0, mfc="#CB0505", mec="#231F20", mew=0.7, label="GSD foils")

ax4.set_xlim(0.065, 0.155)
ax4.set_ylim(450, 980)
ax4.set_xticks([0.08, 0.10, 0.12, 0.14])
ax4.set_yticks([500, 650, 800, 950])
ax4.set_xlabel(r"$d_{\mathrm{G}}^{-1/2}$ (nm$^{-1/2}$)")
ax4.set_ylabel(r"Yield strength $\sigma_{\mathrm{y}}$ (MPa)")
# Deliberately bad placement right over the middle data points (x~0.10..0.13, y~740)!
ax4.legend(loc="upper left", bbox_to_anchor=(0.30, 0.62), frameon=False, fontsize=6.5)
ax4.text(0.05, 0.90, "D", transform=ax4.transAxes, fontsize=9.0, fontweight="bold")
