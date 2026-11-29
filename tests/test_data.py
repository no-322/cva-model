import pytest

from src.data import load_sofr_curve, swap_quotes


@pytest.fixture(scope="module")
def curve_df():
    return load_sofr_curve()


def test_shape_and_columns(curve_df):
    assert list(curve_df.columns) == ["tenor", "rate", "bbg_df"]
    assert len(curve_df) == 32


def test_rates_are_decimal(curve_df):
    assert (curve_df["rate"] < 1).all()


def test_1y_row(curve_df):
    row = curve_df.set_index("tenor").loc["1Y"]
    assert row["rate"] == pytest.approx(0.044897, abs=1e-12)
    assert row["bbg_df"] == pytest.approx(0.956049, abs=1e-12)


def test_swap_quotes_keys(curve_df):
    q = swap_quotes(curve_df)
    assert list(q) == list(range(1, 11))
    assert q[10] == pytest.approx(0.046792, abs=1e-12)


def test_swpm_cashflows():
    from src.data import load_swpm_cashflows
    cf = load_swpm_cashflows()
    assert all(len(cf[k]) == 10 for k in ("fixed", "float", "net"))
    assert cf["net"]["pv"].sum() == pytest.approx(-1_404_200.87, abs=0.01)
    for leg in ("fixed", "float"):
        f = cf[leg]
        assert ((f["coupon"] + f["principal"]) - f["payment"]).abs().max() < 1e-6
    assert cf["fixed"]["coupon"].iloc[0] == pytest.approx(4_563_853.54, abs=0.01)


def test_atm_vols():
    from src.data import load_atm_vols
    v = load_atm_vols()
    assert list(v.columns) == ["expiry_years", "tenor_years", "normal_vol"]
    assert len(v) == 21 * 15
    first = v.iloc[0]   # 1Mo x 1Yr
    assert first["expiry_years"] == pytest.approx(1 / 12)
    assert first["tenor_years"] == 1.0
    assert first["normal_vol"] == pytest.approx(0.009722)


def test_coterminal_10y():
    from src.data import coterminal_10y
    c = coterminal_10y()
    assert list(zip(c["expiry_years"], c["tenor_years"])) == [(e, 10 - e) for e in range(1, 10)]
    assert c["normal_vol"].iloc[0] == pytest.approx(0.010027)   # 1x9 = 100.27bp
    assert c["normal_vol"].iloc[-1] == pytest.approx(0.009470)  # 9x1 = 94.70bp
