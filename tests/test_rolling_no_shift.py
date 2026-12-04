import pytest

pl = pytest.importorskip("polars")

from wdp.rolling_no_shift import gain_without_bias, verdict  # noqa: E402


def test_a_constant_offset_is_removed_and_does_not_change_the_no_bias_gain():
    actual = pl.Series([10.0, 20.0, 30.0, 40.0])
    week = pl.Series([12.0, 18.0, 33.0, 37.0])          # spread errors 2,-2,3,-3
    wx = pl.Series([10.5, 19.5, 30.5, 39.5])            # spread errors 0.5 each way
    g0 = gain_without_bias(actual, week, wx)
    g1 = gain_without_bias(actual + 100, week, wx)       # same shape, level shifted by 100 for both
    assert g1["bias_week"] == pytest.approx(g0["bias_week"] + 100)
    assert g1["gain_pct"] != pytest.approx(g0["gain_pct"])      # the shift changes the plain gain...
    assert g1["gain_pct_no_bias"] == pytest.approx(g0["gain_pct_no_bias"])  # ...but not the one without bias


def test_verdict_needs_every_recent_year_inside_the_earlier_range():
    base = {2018: 40.0, 2019: 36.0, 2020: 34.0, 2021: 43.0, 2022: 38.0}
    ok = verdict({**base, 2023: 35.0, 2024: 39.0, 2025: 42.0})
    assert ok["supported"] and ok["earlier_range_pct"] == [34.0, 43.0]
    bad = verdict({**base, 2023: 27.0, 2024: 39.0, 2025: 42.0})
    assert not bad["supported"] and bad["recent_inside"][2023] is False
