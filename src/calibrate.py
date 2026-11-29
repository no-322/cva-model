"""Calibrate Hull–White (κ, σ) to the 10Y co-terminal ATM swaptions.

Notation (Sorets MF728/MF772):
    σ_N^mkt   market ATM normal vol (src.data.coterminal_10y)
    σ_N^HW    HW normal vol: price the swaption with hw_swaption at K = S0,
              then back out the vol with implied_normal_vol
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from src.swaption import forward_swap, implied_normal_vol, swap_legs
from src.hw import hw_swaption


def calibrate_hw(curve, vols: pd.DataFrame, kappa: float | None = None
                 ) -> tuple[float, float, np.ndarray]:
    """Fit HW to the co-terminal ATM swaptions.

    vols  : DataFrame from src.data.coterminal_10y()
            (expiry_years, tenor_years, normal_vol), 9 rows.
    kappa : None -> fit κ and σ.  A number -> keep κ fixed, fit σ only.

    For each swaption (T0, tenor):
        S0, A0     = forward_swap(T0, tenor, curve)
        price      = hw_swaption(T0, tenor, S0, κ, σ, curve)        (ATM payer)
        σ_N^HW     = implied_normal_vol(price, S0, S0, T0_years, A0)
                     (T0_years from swap_legs, ACT/365)
    Minimise Σ (σ_N^HW − σ_N^mkt)² over the 9 swaptions.

    Tips:
      - scipy.optimize.least_squares takes the residual vector, not the sum.
      - Work in bp (residual × 1e4) so the numbers aren't tiny.
      - Keep κ > 0: B(t, T) divides by κ. Start near κ = 0.03, σ = 0.01.

    Returns
    -------
    (kappa, sigma, residuals_bp)  residuals_bp = (σ_N^HW − σ_N^mkt) × 1e4, length 9
    """

    def residuals(x):
        k, sigma = (x[0], x[1]) if kappa is None else (kappa, x[0])
        res = []
        for expiryYears, tenorYears, normalVol in vols.itertuples(index= False):
            S0, A0 = forward_swap(expiryYears, tenorYears, curve)
            T0y = swap_legs(expiryYears, tenorYears)[0]
            price = hw_swaption(expiryYears, tenorYears, S0, k, sigma, curve)
            vol_hw = implied_normal_vol(price, S0, S0, T0y, A0)
            res.append((vol_hw - normalVol) * 1e4)
        return np.array(res)

    if kappa is None:
        result = least_squares(residuals, [0.03, 0.01], bounds=([1e-4, 1e-4], [1, 0.1]))
        return result.x[0], result.x[1], result.fun
    result = least_squares(residuals, [0.01], bounds=([1e-4], [0.1]))
    return kappa, result.x[0], result.fun


