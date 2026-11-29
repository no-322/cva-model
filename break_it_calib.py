"""Scratch: how well-determined are κ and σ?

1. Heatmap of the calibration objective Σ (σ_N^HW − σ_N^mkt)² (bp²) over
   κ in [0.001, 0.15], σ in [0.005, 0.015]  ->  plots/calib_surface.png
   Look for a long flat valley: many (κ, σ) pairs fit about equally well.
2. Calibrate with κ fixed at 0.03 vs κ free, print both.

Run:  python break_it_calib.py   (needs swaption.py, hw.py and calibrate.py done;
      the grid takes ~10-30 s)
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from src import curve
from src.calibrate import calibrate_hw
from src.data import coterminal_10y, load_sofr_curve, short_quotes, swap_quotes
from src.hw import hw_swaption
from src.swaption import forward_swap, implied_normal_vol, swap_legs

c = load_sofr_curve()
curve.bootstrap({**short_quotes(c), **swap_quotes(c)})
vols = coterminal_10y()

# Market inputs that don't depend on (κ, σ): compute once.
legs = []
for T0, tenor, mkt in vols.itertuples(index=False):
    S0, A0 = forward_swap(T0, tenor, curve)
    T0y, _, _ = swap_legs(T0, tenor)
    legs.append((T0, tenor, S0, A0, T0y, mkt))


def objective_bp2(kappa: float, sigma: float) -> float:
    total = 0.0
    for T0, tenor, S0, A0, T0y, mkt in legs:
        price = hw_swaption(T0, tenor, S0, kappa, sigma, curve)
        total += ((implied_normal_vol(price, S0, S0, T0y, A0) - mkt) * 1e4) ** 2
    return total


# ---------- 1. objective surface ----------
kappas = np.linspace(0.001, 0.15, 30)
sigmas = np.linspace(0.005, 0.015, 30)
Z = np.array([[objective_bp2(k, s) for k in kappas] for s in sigmas])

fig, ax = plt.subplots(figsize=(8, 6))
im = ax.pcolormesh(kappas, sigmas * 1e2, np.log10(Z), shading="auto", cmap="viridis_r")
ax.contour(kappas, sigmas * 1e2, np.log10(Z), levels=15, colors="white", linewidths=0.4)
fig.colorbar(im, ax=ax, label="log10 Σ residual² (bp²)")

k_free, s_free, res_free = calibrate_hw(curve, vols)
k_fix, s_fix, res_fix = calibrate_hw(curve, vols, kappa=0.03)
ax.plot(k_free, s_free * 1e2, "r*", ms=14, label=f"κ free: κ={k_free:.3f}, σ={s_free*1e2:.3f}%")
ax.plot(k_fix, s_fix * 1e2, "wo", ms=8, mec="k", label=f"κ = 0.03: σ={s_fix*1e2:.3f}%")
ax.set_xlabel("κ")
ax.set_ylabel("σ (%)")
ax.set_title("HW calibration objective, 10Y co-terminal ATM swaptions")
ax.legend(loc="upper left")

out = Path(__file__).parent / "plots" / "calib_surface.png"
fig.tight_layout()
fig.savefig(out, dpi=150)
print(f"saved {out}\n")

# ---------- 2. κ fixed vs free ----------
print(f"{'':12}{'kappa':>8}{'sigma':>10}{'max|res|':>10}{'rms':>8}   (bp)")
for name, k, s, r in [("kappa free", k_free, s_free, res_free),
                      ("kappa=0.03", k_fix, s_fix, res_fix)]:
    r = np.asarray(r)
    print(f"{name:12}{k:8.4f}{s:10.5f}{np.abs(r).max():10.2f}{np.sqrt(np.mean(r**2)):8.2f}")
print("\nresiduals by swaption (model − market, bp):")
print(f"{'':6}{'free':>8}{'k=0.03':>8}")
for (T0, tenor, *_), a, b in zip(legs, res_free, res_fix):
    print(f"{T0}x{tenor:<4}{a:8.2f}{b:8.2f}")
