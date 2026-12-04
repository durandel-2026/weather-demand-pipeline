import pytest

from wdp.rolling_intervals import bootstrap, gains


def day(n, ea, eb):
    """One day of n hours where model a is off by +/-ea and model b by +/-eb alternately (mean error 0)."""
    return (n, 0.0, n * ea * ea, 0.0, n * eb * eb)


def test_gain_matches_the_rmse_ratio_and_removing_an_offset_changes_only_the_second():
    days = [day(24, 10.0, 5.0)] * 3
    assert gains(days) == pytest.approx((50.0, 50.0))
    # add a constant error of +10 to model a only: n, sum e, sum e^2
    shifted = [(24, 24 * 10.0, 24 * (100 + 100), 0.0, 24 * 25.0)] * 3
    scored, removed = gains(shifted)
    assert removed == pytest.approx(50.0)          # the offset is taken out
    assert scored > 50.0                           # as scored, a's extra error makes weather look better


def test_bootstrap_is_repeatable_and_the_interval_contains_the_point():
    days = [day(24, 10.0 + i % 3, 5.0 + i % 2) for i in range(60)]
    a, b = bootstrap(days, reps=200, seed=1), bootstrap(days, reps=200, seed=1)
    assert a == b
    s = a["scored"]
    assert s["ci95_low"] <= s["gain_pct"] <= s["ci95_high"]


def test_identical_days_give_a_zero_width_interval():
    out = bootstrap([day(24, 8.0, 4.0)] * 10, reps=100, seed=1)["scored"]
    assert out["ci95_low"] == pytest.approx(out["ci95_high"])


def test_day_rows_come_back_in_the_same_order_whatever_the_row_order():
    pl = pytest.importorskip("polars")
    import datetime as dt
    from wdp.rolling_intervals import day_rows
    from wdp.modeling import TARGET
    days = [dt.date(2024, 1, d) for d in range(1, 11)]
    test = pl.DataFrame({"est_date": [d for d in days for _ in range(3)], TARGET: [100.0 + i for i in range(30)]})
    pw, px = pl.Series([90.0] * 30), pl.Series([95.0] * 30)
    a = day_rows(test, pw, px)
    b = day_rows(test.with_row_index().sort(pl.col("index").reverse()).drop("index"), pw, px)
    assert a == b and a == sorted(a)
