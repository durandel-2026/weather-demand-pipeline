"""Error breakdown on a tiny frame where the answers are known."""
from datetime import date

import pytest

pl = pytest.importorskip("polars")

from wdp.errors import add_groups, breakdown  # noqa: E402


def frame():
    return pl.DataFrame({
        "est_date": [date(2023, 1, 5), date(2023, 7, 5), date(2024, 12, 31), date(2024, 10, 1)],
        "est_month": [1, 7, 12, 10], "est_hour": [0, 12, 23, 6],
        "ontario_demand_mw": [100.0, 200.0, 300.0, 400.0],
    })


def test_groups_year_season_and_time_of_day():
    g = add_groups(frame())
    assert g["year"].to_list() == [2023, 2023, 2024, 2024]
    assert g["season"].to_list() == ["winter", "summer", "winter", "autumn"]
    assert g["time_of_day"].to_list() == ["1 overnight 0-5", "3 afternoon 12-17", "4 evening 18-23", "2 morning 6-11"]


def test_rmse_mae_and_bias_by_group():
    g = add_groups(frame())
    preds = {k: g["ontario_demand_mw"] - pl.Series([10.0, -20.0, 30.0, -40.0])  # actual - pred = errors
             for k in ("calendar", "calendar_month", "calendar_week", "calendar_weather",
                       "calendar_month_weather", "calendar_week_weather")}
    row = breakdown(g, preds, "year").filter((pl.col("year") == 2023) & (pl.col("model") == "calendar")).row(0, named=True)
    assert row["rows"] == 2
    assert row["bias_mw"] == pytest.approx(-5.0)            # (10 + -20) / 2
    assert row["mae_mw"] == pytest.approx(15.0)             # (10 + 20) / 2
    assert row["rmse_mw"] == pytest.approx((250.0) ** 0.5)  # sqrt((100 + 400) / 2)
