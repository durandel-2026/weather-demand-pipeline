import datetime as dt

import pytest

pl = pytest.importorskip("polars")

from wdp.level_shift import releveled_predictions  # noqa: E402
from wdp.level_shift_oos import MAX_K, offset_out_of_sample, score_year, training_stop  # noqa: E402
from wdp.modeling import TARGET  # noqa: E402
from wdp.season import fit_season_weather_model  # noqa: E402


def errors(by_year: dict) -> "pl.DataFrame":
    return pl.DataFrame({"year": list(by_year), "err": [float(v) for v in by_year.values()]})


def test_offset_averages_the_previous_k_years_and_k_zero_is_no_offset():
    e = errors({2017: 100, 2018: 300})
    assert offset_out_of_sample(e, 2019, 0) == 0.0
    assert offset_out_of_sample(e, 2019, 1) == 300.0
    assert offset_out_of_sample(e, 2019, 2) == 200.0


def test_offset_refuses_years_the_frozen_model_was_trained_on():
    e = errors({2016: 0, 2017: 100, 2018: 300})
    assert training_stop(2019) == 2019 - MAX_K          # trained on years before 2017
    with pytest.raises(ValueError, match="trained on"):
        offset_out_of_sample(e, 2019, 3)               # would use 2016, inside training
    with pytest.raises(ValueError, match="no data"):
        offset_out_of_sample(errors({2010: 1.0}), 2019, 1)


def synthetic_mart(shift_from: int = 2017, shift_mw: float = 800.0) -> "pl.DataFrame":
    """Hourly 2015-2019 (fixed EST days): a steady pattern, plus a level jump from `shift_from` on.
    Demand does not depend on the weather columns except through a small heating term."""
    t = pl.datetime_range(dt.datetime(2015, 1, 1), dt.datetime(2019, 12, 31, 23), "1h", eager=True).alias("t")
    df = pl.DataFrame(t)
    doy, hour = pl.col("t").dt.ordinal_day(), pl.col("t").dt.hour()
    temp = 9 + 14 * ((doy - 100) * 2 * 3.14159265 / 365).sin() + 3 * (hour * 2 * 3.14159265 / 24).sin()
    return df.with_columns(
        pl.col("t").dt.date().alias("est_date"), pl.col("t").dt.year().alias("year"), hour.alias("est_hour"),
        (pl.col("t").dt.weekday() % 7).alias("est_dow"), pl.lit(False).alias("is_holiday"),
        (((doy - 1) // 7) + 1).clip(upper_bound=52).alias("est_week"),
        (18 - temp).clip(lower_bound=0).alias("heating_degrees"), (temp - 18).clip(lower_bound=0).alias("cooling_degrees"),
        temp.alias("temp_c"),
    ).with_columns(
        (14000 + 2000 * (pl.col("est_hour") * 2 * 3.14159265 / 24).sin() - 500 * (pl.col("est_dow") % 6 == 0).cast(pl.Float64)
         + 100 * pl.col("heating_degrees") + pl.when(pl.col("year") >= shift_from).then(shift_mw).otherwise(0.0)).alias(TARGET)
    )


def test_out_of_sample_offset_recovers_a_level_jump_that_the_in_sample_offset_undershoots():
    mart = synthetic_mart(shift_from=2017, shift_mw=800.0)
    new = score_year(mart, 2019)                         # frozen on 2015-2016, offset from 2018 (out of sample)
    assert new[0]["offset_mw"] == 0.0
    assert new[1]["offset_mw"] == pytest.approx(800.0, abs=30.0)       # the jump, recovered
    assert new[1]["rmse_mw"] < 0.2 * new[0]["rmse_mw"]                  # and it removes almost all the error
    # the old way: model fitted on every year before 2019 (it has seen the jump in 2017 and 2018), offset from 2018
    model = fit_season_weather_model(mart.filter(pl.col("year") < 2019), "est_week")
    old_offset = float(releveled_predictions(model, mart, 2019, 1)["offset"][0])
    assert abs(old_offset) < 0.75 * new[1]["offset_mw"]                 # in-sample offset is much smaller
