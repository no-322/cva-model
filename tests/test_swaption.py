import math

import numpy as np
import pytest

from src import curve
from src.calibrate import calibrate_hw
from src.data import coterminal_10y, load_sofr_curve, short_quotes, swap_quotes
from src.hw import hw_swaption, hw_zcb, jamshidian_rstar
from src.swaption import bachelier, forward_swap, implied_normal_vol, swap_legs

KAPPA, SIGMA = 0.03, 0.0095
EXPIRY, TENOR = 3, 7          # 3x7 swaption for the pricing tests

_c = load_sofr_curve()
QUOTES = {**short_quotes(_c), **swap_quotes(_c)}


@pytest.fixture(autouse=True)
def base_curve():
    curve.bootstrap(QUOTES)


@pytest.fixture
def fwd():
    """(S0, A0, T0_years) of the 3x7 swap."""
    S0, A0 = forward_swap(EXPIRY, TENOR, curve)
    T0, _, _ = swap_legs(EXPIRY, TENOR)
    return S0, A0, T0


# ---------- schedule and forward swap ----------

def test_swap_legs_1x9():
    T0, ts, dts = swap_legs(1, 9)
    assert T0 == 1.0
    assert len(ts) == len(dts) == 9
    assert ts[0] == pytest.approx(731 / 365)
    assert dts[0] == pytest.approx(366 / 360)


def test_forward_swap_sanity():
    """Sanity: S0 is a plausible rate, A0 is a bit below the tenor (9 years)."""
    S0, A0 = forward_swap(1, 9, curve)
    assert 0.02 < S0 < 0.07
    assert 6 < A0 < 9


# ---------- Bachelier ----------

@pytest.mark.parametrize("dK", [-0.01, 0.0, 0.004])
def test_bachelier_put_call_parity(fwd, dK):
    S0, A0, T0 = fwd
    K = S0 + dK
    pay = bachelier(S0, K, 0.0098, T0, A0, payer=True)
    rec = bachelier(S0, K, 0.0098, T0, A0, payer=False)
    assert pay - rec == pytest.approx(A0 * (S0 - K), abs=1e-14)


def test_bachelier_atm_formula(fwd):
    S0, A0, T0 = fwd
    assert bachelier(S0, S0, 0.0098, T0, A0) == pytest.approx(
        A0 * 0.0098 * math.sqrt(T0 / (2 * math.pi)), rel=1e-12)


@pytest.mark.parametrize("sigma_n", [0.005, 0.0098, 0.015])
@pytest.mark.parametrize("dK", [-0.005, 0.0, 0.005])
def test_implied_vol_round_trip(fwd, sigma_n, dK):
    S0, A0, T0 = fwd
    K = S0 + dK
    price = bachelier(S0, K, sigma_n, T0, A0)
    assert implied_normal_vol(price, S0, K, T0, A0) == pytest.approx(sigma_n, abs=1e-8)


# ---------- Hull–White swaptions ----------

@pytest.mark.parametrize("dK", [-0.01, 0.0, 0.004])
def test_hw_swaption_put_call_parity(fwd, dK):
    S0, A0, _ = fwd
    K = S0 + dK
    pay = hw_swaption(EXPIRY, TENOR, K, KAPPA, SIGMA, curve, payer=True)
    rec = hw_swaption(EXPIRY, TENOR, K, KAPPA, SIGMA, curve, payer=False)
    assert pay - rec == pytest.approx(A0 * (S0 - K), abs=1e-10)


@pytest.mark.parametrize("dK", [-0.005, 0.0, 0.005])
def test_hw_swaption_zero_vol_is_intrinsic(fwd, dK):
    """σ -> 0: no optionality left, the swaption is worth its intrinsic value."""
    S0, A0, _ = fwd
    K = S0 + dK
    pay = hw_swaption(EXPIRY, TENOR, K, KAPPA, 1e-8, curve, payer=True)
    rec = hw_swaption(EXPIRY, TENOR, K, KAPPA, 1e-8, curve, payer=False)
    assert pay == pytest.approx(A0 * max(S0 - K, 0.0), abs=1e-6)   # notional 1
    assert rec == pytest.approx(A0 * max(K - S0, 0.0), abs=1e-6)


@pytest.mark.parametrize("dK", [-0.01, 0.0, 0.004])
def test_jamshidian_rstar_puts_bond_at_par(fwd, dK):
    S0, _, _ = fwd
    K = S0 + dK
    r_star = jamshidian_rstar(EXPIRY, TENOR, K, KAPPA, SIGMA, curve)
    T0, ts, dts = swap_legs(EXPIRY, TENOR)
    c = [K * d for d in dts]
    c[-1] += 1.0
    bond = sum(ci * hw_zcb(T0, ti, r_star, KAPPA, SIGMA, curve) for ci, ti in zip(c, ts))
    assert bond == pytest.approx(1.0, abs=1e-12)


# ---------- calibration ----------
# HW1F with constant σ has 2 parameters for 9 vols. The market vols fall
# 100.27 -> 94.70bp with a kink at 8x2, and the best fit leaves ~3bp max /
# ~2bp rms. So the target is max < 4bp, rms < 2.5bp, not 1bp.
MAX_RES_BP, RMS_RES_BP = 4.0, 2.5


@pytest.fixture(scope="module")
def calib():
    curve.bootstrap(QUOTES)
    return calibrate_hw(curve, coterminal_10y())


def test_calibration_fit(calib):
    kappa, sigma, res = calib
    res = np.asarray(res)
    print(f"\ncalibrated kappa = {kappa:.4f} (Bloomberg 0.03), sigma = {sigma:.5f}")
    print("residuals (bp):", np.round(res, 2))
    assert len(res) == 9
    assert np.abs(res).max() < MAX_RES_BP
    assert np.sqrt(np.mean(res ** 2)) < RMS_RES_BP


def test_calibration_kappa_range(calib):
    kappa, sigma, _ = calib
    assert 0.0 <= kappa <= 0.2
    assert sigma > 0


def test_calibration_fixed_kappa():
    kappa, sigma, res = calibrate_hw(curve, coterminal_10y(), kappa=0.03)
    print(f"\nkappa fixed at 0.03 -> sigma = {sigma:.5f}, max |res| = {np.abs(res).max():.2f}bp")
    assert kappa == 0.03
    assert np.abs(np.asarray(res)).max() < MAX_RES_BP
