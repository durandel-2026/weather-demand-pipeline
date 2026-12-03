"""Calendar + month baseline, on synthetic data where the true effects are known."""
from datetime import datetime, timezone

import pytest

pl = pytest.importorskip("polars")

from wdp.modeling import add_est_month  # noqa: E402
from wdp.season import fit_season_baseline, predict_season_baseline  # noqa: E402


def cell_value(dow, hour):
    return 12000 + 100 * dow + 300 * hour


def month_value(month):
    return 50 * (month - 6) ** 2  # a U-shaped year


def synthetic(skip=None):
    rows = []
    for month in range(1, 13):
        for dow in range(7):
            for hour in (3, 9, 18):
                if skip == (month, dow, hour):
                    continue
                rows.append({"est_month": month, "est_dow": dow, "est_hour": hour, "is_holiday": False,
                             "ontario_demand_mw": cell_value(dow, hour) + month_value(month)})
    return pl.DataFrame(rows)


def fit(df):
    return fit_season_baseline(df)  # est_month is already in the synthetic frames


def test_est_month_follows_the_est_clock():
    # 2023-02-01 03:00 UTC is still 22:00 on Jan 31 in EST; 05:00 UTC is Feb 1 00:00 EST
    df = pl.DataFrame({"hour_start_utc": [datetime(2023, 2, 1, 3, tzinfo=timezone.utc),
                                          datetime(2023, 2, 1, 5, tzinfo=timezone.utc)]},
                      schema_overrides={"hour_start_utc": pl.Datetime("us", "UTC")})
    assert add_est_month(df)["est_month"].to_list() == [1, 2]


def test_exact_additive_data_is_predicted_exactly():
    df = synthetic()
    out = predict_season_baseline(fit(df), df)
    assert (out["pred"] - out["ontario_demand_mw"]).abs().max() < 1e-6


def test_unseen_cell_month_pair_is_predicted_by_adding_the_two_effects():
    held_out = (7, 2, 9)  # this weekday/hour never appears in July in training
    model = fit(synthetic(skip=held_out))
    target = synthetic().filter((pl.col("est_month") == 7) & (pl.col("est_dow") == 2) & (pl.col("est_hour") == 9))
    out = predict_season_baseline(model, target)
    assert out["pred"][0] == pytest.approx(cell_value(2, 9) + month_value(7), abs=1e-6)


def test_unseen_cell_is_an_error():
    model = fit(synthetic())
    new = synthetic().head(1).with_columns(pl.lit(23).alias("est_hour"))
    with pytest.raises(ValueError, match="not seen in training"):
        predict_season_baseline(model, new)


def test_test_demand_cannot_change_predictions():
    model = fit(synthetic())
    test = synthetic()
    a = predict_season_baseline(model, test)["pred"].to_list()
    b = predict_season_baseline(model, test.with_columns(pl.lit(1e9).alias("ontario_demand_mw")))["pred"].to_list()
    assert a == b
