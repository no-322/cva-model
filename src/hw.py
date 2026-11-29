"""Hull–White one-factor short-rate model, fitted to today's SOFR curve.

Notation (Sorets MF728/MF772):
    dr_t = κ(θ_t − r_t) dt + σ dW_t
    κ        mean-reversion speed
    σ        short-rate volatility
    θ_t      time-dependent level, chosen so the model reprices DF(0, T)
    f(0, t)  instantaneous forward from today's curve
    r_t = x_t + α(t),  dx_t = −κ x_t dt + σ dW_t,  x_0 = 0
    Z(t, T)  model ZCB price at t for maturity T, given r_t

Time t, T are floats: years ACT/365 from spot 2026-10-19.

`curve` argument: the curve module (`from src import curve`, after
curve.bootstrap(...)). Use curve.df_years(t) for DF(0, t) and
curve.forward(t) for f(0, t).
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm
from scipy.optimize import brentq
from src.curve import df_years
from src.swaption import swap_legs


def B(t: float, T: float, kappa: float) -> float:
    """B(t, T) = (1 − e^{−κ(T − t)}) / κ.

    B(t, t) = 0.  As κ -> 0, B -> T − t.
    """
    tau = T - t
    if abs(kappa) < 1e-8:
        B_t = tau
    else:
        B_t = (1 - np.exp(- kappa * tau)) / kappa
    return B_t


def hw_zcb(t: float, T: float, r_t: float | np.ndarray,
           kappa: float, sigma: float, curve) -> float | np.ndarray:
    """Z(t, T) given the short rate r_t.

        Z(t, T) = DF(0, T)/DF(0, t) · exp( B f(0, t)
                                            − σ²/(4κ) (1 − e^{−2κt}) B²
                                            − B r_t )
    with B = B(t, T, κ).

    r_t may be a numpy array (one short rate per simulated path). Then
    return an array of the same shape. Don't loop over paths.

    Checks: Z(t, t) = 1.  Z(0, T) = DF(0, T) when r_0 = f(0, 0).
    """
    df_t = curve.df_years(t)
    df_T = curve.df_years(T)
    B_t = B(t, T, kappa)
    Z = (df_T / df_t) * np.exp( B_t * curve.forward(t) - (sigma**2 / (4 * kappa)) * (1 - np.exp(- 2 * kappa * t)) * (B_t**2) - B_t * r_t )
    return Z


def alpha(t: float, kappa: float, sigma: float, curve) -> float:
    """α(t) = f(0, t) + σ²/(2κ²) (1 − e^{−κt})².

    The deterministic part of r_t = x_t + α(t). α(0) = f(0, 0).
    """
    alpha_t = curve.forward(t) + (sigma**2 / (2 * kappa ** 2)) * ( 1 - np.exp(- kappa * t)) ** 2
    return alpha_t


def theta(t: float, kappa: float, sigma: float, curve, h: float = 1e-4) -> float:
    """θ_t = f(0, t) + (1/κ) ∂f/∂t + σ²/(2κ²) (1 − e^{−2κt}).

    ∂f/∂t by central difference: (f(0, t + h) − f(0, t − h)) / (2h).
    """
    df_by_dt = (curve.forward(t + h) - curve.forward(t - h)) / (2 * h)

    theta_t = curve.forward(t) + (1 / kappa) * df_by_dt + (sigma**2 / (2* kappa**2)) * ( 1- np.exp(-2 * kappa * t))
    return theta_t


# ---------- options on ZCBs and swaptions (Jamshidian) ----------
# Here T0 in hw_zcb_put is a float (years ACT/365). In jamshidian_rstar and
# hw_swaption, T0 and tenor are whole years, as in src.swaption.swap_legs.


def hw_zcb_put(T0: float, T: float, K: float, kappa: float, sigma: float, curve) -> float:
    """Today's price of a European put, expiring T0, on the ZCB Z(T0, T), strike K.

        σ_p = σ √((1 − e^{−2κT0}) / (2κ)) · B(T0, T)
        h   = ln( DF(0, T) / (K DF(0, T0)) ) / σ_p + σ_p / 2
        ZBP = K DF(0, T0) Φ(−h + σ_p) − DF(0, T) Φ(−h)

    T0, T in years ACT/365, DF(0, ·) = curve.df_years(·).

    The matching call (ZCB put-call parity):
        ZBC = ZBP + DF(0, T) − K DF(0, T0)
    """
    DF_T0 = curve.df_years(T0)
    DF_T = curve.df_years(T)
    sigmaPut = sigma * np.sqrt(((1 - np.exp(-2 * kappa * T0))) / (2 * kappa)) * B(T0, T, kappa)
    h = (np.log( DF_T / (K * DF_T0)) / sigmaPut ) + sigmaPut/2
    ZBP = K * DF_T0 * norm.cdf(-h + sigmaPut) - DF_T * norm.cdf(-h)
    return ZBP


def jamshidian_rstar(T0: int, tenor: int, K: float, kappa: float, sigma: float,
                     curve) -> float:
    """The short rate r* at T0 that puts the coupon bond exactly at par.

    Coupon bond of the T0 x tenor swap (dates from src.swaption.swap_legs):
        c_i = K Δ_i,  plus 1 on the last coupon (the notional)
    Solve for r*:
        Σ_i c_i Z(T0, t_i; r*) = 1          (Z = hw_zcb)

    The left side is decreasing in r, so it's a 1-D root-find
    (scipy.optimize.brentq, bracket e.g. [−1, 1], tight xtol).
    """
    
    T0_in_years, dates_in_years, dt = swap_legs(T0 , tenor)
    def price_optimizer(r_star):
        accumulatedNPV = 0
        for i in range(len(dt)):
            c_i = K * dt[i] * hw_zcb(T0_in_years , dates_in_years[i], r_star, kappa, sigma, curve)
            accumulatedNPV += c_i
        accumulatedNPV += 1 * hw_zcb  (T0_in_years , dates_in_years[-1], r_star, kappa, sigma, curve)
        return accumulatedNPV - 1
    r_star = brentq(price_optimizer, -1, 1, xtol = 1e-12)
    return r_star


def hw_swaption(T0: int, tenor: int, K: float, kappa: float, sigma: float, curve,
                payer: bool = True) -> float:
    """HW price of a European swaption, expiry T0, on a `tenor`-year swap, strike K.

    Jamshidian: a payer swaption is a put on the coupon bond with strike 1.
    In one-factor HW every Z(T0, t_i; r) falls as r rises, so the put on the
    bond splits into a sum of puts on the individual ZCBs:
        r*   = jamshidian_rstar(...)
        K_i  = Z(T0, t_i; r*)
        payer    = Σ c_i ZBP(T0, t_i, K_i)
        receiver = Σ c_i ZBC(T0, t_i, K_i)      (ZBC from the parity in hw_zcb_put)

    Per unit notional. Check: payer − receiver = A0 (S0 − K).
    """
    r_star = jamshidian_rstar(T0 , tenor, K, kappa, sigma, curve)
    T0_in_years, dates_in_years, dt = swap_legs(T0 , tenor)
    swaption = 0
    for i in range(len(dt)):
        c_i = K * dt[i]
        K_i = hw_zcb(T0_in_years, dates_in_years[i], r_star, kappa, sigma, curve)
        if i == len(dt) - 1:
            c_i += 1
        if payer:
            swaption += c_i * hw_zcb_put(T0_in_years, dates_in_years[i], K_i, kappa, sigma, curve)
        else:
            swaption += c_i * (hw_zcb_put(T0_in_years, dates_in_years[i], K_i, kappa, sigma, curve) + curve.df_years(dates_in_years[i]) - K_i * curve.df_years(T0_in_years))
    return swaption
