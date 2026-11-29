"""European swaptions: forward swap rate, annuity, Bachelier (normal) pricing.

Notation (Sorets MF728/MF772):
    T0        option expiry = swap start
    t_1..t_N  fixed-leg pay dates (annual)
    Δ_i       ACT/360 accrual fraction of period i
    A0        annuity Σ Δ_i DF(0, t_i)
    S0        forward swap rate (DF(0, T0) − DF(0, t_N)) / A0
    K         strike
    σ_N       normal (Bachelier) vol, decimal (100bp = 0.01)
    Φ, φ      standard normal cdf, pdf

All prices are per unit notional.

Time convention: two clocks, same as before.
  - Accruals Δ_i are ACT/360 (they decide cash amounts).
  - Times T0, t_i are years ACT/365 from spot 10/19/2026 (they feed DF and
    the HW model): τ(d) = (d − SPOT).days / 365.

`curve` argument: the curve module (`from src import curve`, after
curve.bootstrap(...)). DF(0, τ) is curve.df_years(τ).
"""

from __future__ import annotations
import src.curve as curve
from scipy.stats import norm
from scipy.optimize import brentq
import numpy as np

SPOT = curve.SPOT


def swap_legs(T0: int, tenor: int) -> tuple[float, list[float], list[float]]:
    """Schedule of a T0 x tenor swap (annual fixed leg).

    Rules:
      - Start date = spot + T0 years, unadjusted: SPOT.replace(year=SPOT.year + T0).
      - Pay dates and Δ_i: curve.schedule(start, tenor) (modified following,
        ACT/360, Δ_1 from the start date).
      - Convert the start date and pay dates to τ = days/365 from SPOT.

    Check: swap_legs(1, 9) -> T0 = 1.0, t_1 = 731/365 (2028-10-19),
           Δ_1 = 366/360 (2028 is a leap year).

    Returns
    -------
    (T0_years, [t_1, ..., t_N], [Δ_1, ..., Δ_N])
    """
    start = SPOT.replace(year= SPOT.year + T0)
    dates, dt = curve.schedule(start, tenor)
    dates_in_years = [(d - SPOT).days / 365 for d in dates]
    T0_in_years = (start - SPOT).days/ 365
    return (T0_in_years, dates_in_years, dt)    


def forward_swap(T0: int, tenor: int, curve) -> tuple[float, float]:
    """Forward swap rate and annuity of the T0 x tenor swap, seen today.

        A0 = Σ_{i=1..N} Δ_i DF(0, t_i)
        S0 = (DF(0, T0) − DF(0, t_N)) / A0

    T0 and tenor are whole years. Use swap_legs for the dates.

    Returns
    -------
    (S0, A0)
    """
    T0_in_years , dates_in_years, dt = swap_legs(T0, tenor)
    A0 = 0
    for i in range(len(dt)):
        A0 += dt[i] * curve.df_years(dates_in_years[i])
    S0 = (curve.df_years(T0_in_years) - curve.df_years(dates_in_years[-1])) / A0
    return (S0, A0)
    


def bachelier(S0: float, K: float, sigma_n: float, T: float, A0: float,
              payer: bool = True) -> float:
    """Normal-model swaption price.

        d        = (S0 − K) / (σ_N √T)
        payer    = A0 [ (S0 − K) Φ(d)  + σ_N √T φ(d) ]
        receiver = A0 [ (K − S0) Φ(−d) + σ_N √T φ(d) ]

    T is the expiry in years (ACT/365). Use scipy.stats.norm for Φ and φ.

    Checks: payer − receiver = A0 (S0 − K).  ATM: A0 σ_N √(T / 2π).
    """
    sig = sigma_n * np.sqrt(T)
    d = (S0 - K) / sig
    if payer:
        swaption = A0 * ((S0 - K) * norm.cdf(d) + sig * norm.pdf(d))
    else:
        swaption = A0 * ((K - S0) * norm.cdf(-d) + sig * norm.pdf(d))
    return swaption

def implied_normal_vol(price: float, S0: float, K: float, T: float, A0: float,
                       payer: bool = True) -> float:
    """σ_N such that bachelier(S0, K, σ_N, T, A0, payer) == price.

    One unknown, one equation: a root-find, not an optimisation.
    The price is increasing in σ_N, so bracket it, e.g. σ_N in [1e-8, 0.1]
    (0.0001bp to 1000bp), and use scipy.optimize.brentq with a tight xtol
    (the round-trip test wants 1e-8).
    """
    def pricer_with_vol(x):
        return bachelier(S0, K, x, T, A0, payer) - price
    impliedVol = brentq(pricer_with_vol, 1e-8, 0.1, xtol = 1e-10)
    return impliedVol

