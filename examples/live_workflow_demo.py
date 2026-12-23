import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.sans-serif": ["Arial"],
    "axes.linewidth": 0.6,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.minor.visible": True,
    "ytick.minor.visible": True,
    "xtick.labelsize": 7.0,
    "ytick.labelsize": 7.0,
    "axes.labelsize": 7.5,
})

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(4.75, 2.15), dpi=300)
fig.subplots_adjust(left=0.11, right=0.97, bottom=0.20, top=0.92, wspace=0.30)

# Panel A: Galvanostatic polarization curves
t = np.linspace(0, 45, 50)
ax1.plot(t, -0.185 - 0.018 * np.exp(-t / 4.0), color="#231F20", lw=0.9, ls="--", label="Additive-free")
ax1.plot(t, -0.225 - 0.015 * np.exp(-t / 5.0), color="#00559C", lw=1.0, label="PEG + Cl⁻")
ax1.plot(t, -0.268 - 0.012 * np.exp(-t / 6.0), color="#CB0505", lw=1.1, label="GSD optimal")
ax1.set_xlim(0, 45)
ax1.set_ylim(-0.31, -0.16)
ax1.set_xticks([0, 15, 30, 45])
ax1.set_yticks([-0.30, -0.25, -0.20, -0.15])
ax1.set_xlabel("Deposition time (s)")
ax1.set_ylabel("Potential (V vs. Cu)")
ax1.legend(loc="lower right", frameon=False, fontsize=6.5)
ax1.text(0.05, 0.89, "A", transform=ax1.transAxes, fontsize=9.0, fontweight="bold")

# Panel B: Strength vs additive concentration with error bars
conc = [0, 2, 4, 6, 8, 10]
uts = [385, 590, 745, 892, 860, 810]
err = [18, 22, 19, 14, 20, 25]
ax2.errorbar(conc, uts, yerr=err, fmt="-o", color="#CB0505", lw=1.0, ms=4.5,
             mfc="#CB0505", mec="#231F20", elinewidth=0.6, capsize=2.5, label="As-deposited")
ax2.axhline(850, color="#7F7F7F", lw=0.6, ls="--")
ax2.set_xlim(-0.8, 10.8)
ax2.set_ylim(300, 1000)
ax2.set_xticks([0, 2, 4, 6, 8, 10])
ax2.set_yticks([400, 600, 800, 1000])
ax2.set_xlabel("Additive conc. (mg/L)")
ax2.set_ylabel("Tensile strength (MPa)")
ax2.legend(loc="lower right", frameon=False, fontsize=6.5)
ax2.text(0.05, 0.89, "B", transform=ax2.transAxes, fontsize=9.0, fontweight="bold")
