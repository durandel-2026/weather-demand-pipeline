"""Calendar + month baseline, on synthetic data where the true effects are known."""
import pytest

pl = pytest.importorskip("polars")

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


# ---- season + weather ------------------------------------------------------------------
import math  # noqa: E402
import random  # noqa: E402

from wdp.season import fit_season_weather_model, predict_season_weather_model  # noqa: E402
from wdp.weather_model import fit_weather_model  # noqa: E402


def seasonal_temp(month):
    return 10 - 18 * math.cos(2 * math.pi * (month - 1) / 12)  # about -8 C in Jan, 28 C in Jul


def weather_frame(demand_fn, noise=4.0, seed=1):
    """Every month x weekday x hour, five times, with temperature = season + independent noise."""
    rnd = random.Random(seed)
    rows = []
    for month in range(1, 13):
        for dow in range(7):
            for hour in (3, 9, 18):
                for _ in range(5):
                    temp = seasonal_temp(month) + rnd.uniform(-noise, noise)
                    # 0.0, not 0: a whole-number 0 in the first rows makes Polars guess an integer
                    # column and silently truncate every later decimal.
                    hdd, cdd = max(18 - temp, 0.0), max(temp - 18, 0.0)
                    rows.append({"est_month": month, "est_dow": dow, "est_hour": hour, "is_holiday": False,
                                 "heating_degrees": hdd, "cooling_degrees": cdd,
                                 "ontario_demand_mw": demand_fn(month, dow, hour, hdd, cdd)})
    return pl.DataFrame(rows)


def test_season_weather_recovers_known_slopes_and_predicts_exactly():
    df = weather_frame(lambda m, d, h, hdd, cdd: cell_value(d, h) + month_value(m) + 40 * hdd + 25 * cdd)
    model = fit_season_weather_model(df)
    assert model["heat_mw_per_degree"] == pytest.approx(40.0, abs=1e-6)
    assert model["cool_mw_per_degree"] == pytest.approx(25.0, abs=1e-6)
    out = predict_season_weather_model(model, df)
    assert (out["pred"] - out["ontario_demand_mw"]).abs().max() < 1e-6


def test_a_pure_seasonal_pattern_earns_the_weather_no_credit():
    # Demand depends on the month only. Temperature follows the month too, but has nothing
    # to do with demand beyond that.
    df = weather_frame(lambda m, d, h, hdd, cdd: cell_value(d, h) + 800 * math.cos(2 * math.pi * (m - 1) / 12))
    with_month = fit_season_weather_model(df)
    assert abs(with_month["heat_mw_per_degree"]) < 1e-6 and abs(with_month["cool_mw_per_degree"]) < 1e-6
    without_month = fit_weather_model(df)  # no month term: season leaks into the weather slopes
    assert abs(without_month["heat_mw_per_degree"]) > 10


def test_cannot_fit_when_temperature_is_fully_determined_by_the_month():
    df = weather_frame(lambda m, d, h, hdd, cdd: cell_value(d, h) + month_value(m), noise=0.0)
    with pytest.raises(ValueError, match="do not vary"):
        fit_season_weather_model(df)


def test_season_weather_test_demand_cannot_change_predictions():
    df = weather_frame(lambda m, d, h, hdd, cdd: cell_value(d, h) + month_value(m) + 40 * hdd + 25 * cdd)
    model = fit_season_weather_model(df)
    test = weather_frame(lambda m, d, h, hdd, cdd: 0.0, seed=2)
    a = predict_season_weather_model(model, test)["pred"].to_list()
    b = predict_season_weather_model(model, test.with_columns(pl.lit(1e9).alias("ontario_demand_mw")))["pred"].to_list()
    assert a == b


def test_season_weather_unseen_cell_is_an_error():
    df = weather_frame(lambda m, d, h, hdd, cdd: cell_value(d, h) + month_value(m))
    model = fit_season_weather_model(df)
    with pytest.raises(ValueError, match="not seen in training"):
        predict_season_weather_model(model, df.head(1).with_columns(pl.lit(23).alias("est_hour")))


def test_week_season_is_exact_and_matches_month_when_the_season_column_is_the_same():
    df = synthetic().with_columns(pl.col("est_month").alias("est_week"))  # same grouping, new column name
    by_week = predict_season_baseline(fit_season_baseline(df, "est_week"), df)["pred"].to_list()
    by_month = predict_season_baseline(fit_season_baseline(df), df)["pred"].to_list()
    assert by_week == pytest.approx(by_month, abs=1e-9)


def test_finer_season_captures_a_week_pattern_a_month_cannot():
    # Two weeks per month; the second week is always 100 MW higher than the first.
    halves = [synthetic().with_columns((pl.col("est_month") * 2 + k).alias("est_week"),
                                       (pl.col("ontario_demand_mw") + 100 * k).alias("ontario_demand_mw"))
              for k in (0, 1)]
    df = pl.concat(halves)
    err = lambda col: (predict_season_baseline(fit_season_baseline(df, col), df)["pred"] - df["ontario_demand_mw"]).abs().max()
    assert err("est_week") < 1e-6
    assert err("est_month") == pytest.approx(50, abs=1e-6)  # the month averages the two weeks: off by 50 each way


def test_missing_season_column_is_a_clear_error():
    with pytest.raises(ValueError, match="est_week is missing"):
        fit_season_baseline(synthetic(), "est_week")
