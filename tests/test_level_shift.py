"""Re-levelling: the offset comes only from earlier years, never from the year predicted."""
import pytest

pl = pytest.importorskip("polars")

from wdp.level_shift import releveled_predictions  # noqa: E402
from wdp.season import fit_season_weather_model  # noqa: E402


def data(level_by_year):
    rows = []
    for year, level in level_by_year.items():
        for week in (1, 2):
            for dow in range(7):
                for hour in (3, 15):
                    temp = 5.0 + 4.0 * ((dow + hour + week) % 5)
                    rows.append({"year": year, "est_week": week, "est_month": 1, "est_dow": dow, "est_hour": hour,
                                 "is_holiday": False, "heating_degrees": max(18 - temp, 0.0),
                                 "cooling_degrees": max(temp - 18, 0.0),
                                 "ontario_demand_mw": 10000.0 + 100 * dow + 50 * hour + level})
    return pl.DataFrame(rows)


def model_and(df):
    return fit_season_weather_model(df.filter(pl.col("year") <= 2020), "est_week")


def test_k_zero_is_the_plain_model():
    df = data({2019: 0, 2020: 0, 2021: 500})
    out = releveled_predictions(model_and(df), df, 2021, 0)
    assert out["offset"][0] == 0.0
    assert (out["ontario_demand_mw"] - out["pred"]).mean() == pytest.approx(500.0, abs=1e-6)


def test_offset_is_the_previous_years_average_error():
    df = data({2019: 0, 2020: 0, 2021: 500, 2022: 500})
    out = releveled_predictions(model_and(df), df, 2022, 1)
    assert out["offset"][0] == pytest.approx(500.0, abs=1e-6)
    assert (out["ontario_demand_mw"] - out["pred"]).abs().max() < 1e-6  # the level step is fully absorbed


def test_k_two_averages_two_previous_years():
    df = data({2019: 0, 2020: 0, 2021: 300, 2022: 900, 2023: 900})
    out = releveled_predictions(model_and(df), df, 2023, 2)
    assert out["offset"][0] == pytest.approx(600.0, abs=1e-6)


def test_predicted_years_own_demand_cannot_change_its_predictions():
    df = data({2019: 0, 2020: 0, 2021: 500, 2022: 500})
    model = model_and(df)
    a = releveled_predictions(model, df, 2022, 1)["pred"].to_list()
    changed = df.with_columns(pl.when(pl.col("year") == 2022).then(1e9).otherwise(pl.col("ontario_demand_mw")).alias("ontario_demand_mw"))
    b = releveled_predictions(model, changed, 2022, 1)["pred"].to_list()
    assert a == b


def test_no_earlier_years_is_an_error():
    df = data({2019: 0, 2020: 0})
    with pytest.raises(ValueError, match="no data in the 1 years before 2019"):
        releveled_predictions(model_and(df), df, 2019, 1)
