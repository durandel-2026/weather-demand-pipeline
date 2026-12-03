"""The weather model, on synthetic data where the true effect is known."""
import random

import pytest

pl = pytest.importorskip("polars")

from wdp.weather_model import fit_weather_model, predict_weather_model  # noqa: E402


def synthetic(heat, cool, n_days=60, noise=0.0, seed=1):
    """Demand = calendar cell value + heat*heating + cool*cooling (+ noise)."""
    rnd = random.Random(seed)
    rows = []
    for day in range(n_days):
        dow = day % 7
        for hour in (3, 9, 18):
            temp = rnd.uniform(-20, 35)
            hdd, cdd = max(18 - temp, 0.0), max(temp - 18, 0.0)  # floats: see test_season.py
            cell = 12000 + 100 * dow + 300 * hour
            rows.append({
                "est_dow": dow, "est_hour": hour, "is_holiday": False,
                "heating_degrees": hdd, "cooling_degrees": cdd,
                "ontario_demand_mw": cell + heat * hdd + cool * cdd + rnd.gauss(0, noise),
            })
    return pl.DataFrame(rows)


def test_recovers_known_heating_and_cooling_effects():
    m = fit_weather_model(synthetic(heat=40.0, cool=25.0))
    assert m["heat_mw_per_degree"] == pytest.approx(40.0, abs=1e-6)
    assert m["cool_mw_per_degree"] == pytest.approx(25.0, abs=1e-6)


def test_exact_data_is_predicted_exactly():
    df = synthetic(heat=40.0, cool=25.0)
    out = predict_weather_model(fit_weather_model(df), df)
    assert (out["pred"] - out["ontario_demand_mw"]).abs().max() < 1e-6


def test_no_weather_effect_gives_slopes_near_zero():
    m = fit_weather_model(synthetic(heat=0.0, cool=0.0, noise=50.0, n_days=400))
    assert abs(m["heat_mw_per_degree"]) < 3 and abs(m["cool_mw_per_degree"]) < 3


def test_unseen_calendar_cell_is_an_error():
    train = synthetic(heat=10.0, cool=10.0)
    new = train.head(1).with_columns(pl.lit(23).alias("est_hour"))  # hour 23 never trained
    with pytest.raises(ValueError, match="not seen in training"):
        predict_weather_model(fit_weather_model(train), new)


def test_test_demand_cannot_change_predictions():
    train = synthetic(heat=40.0, cool=25.0)
    test = synthetic(heat=40.0, cool=25.0, seed=2)
    m = fit_weather_model(train)
    a = predict_weather_model(m, test)["pred"].to_list()
    b = predict_weather_model(m, test.with_columns(pl.lit(1e9).alias("ontario_demand_mw")))["pred"].to_list()
    assert a == b


def test_cannot_fit_when_weather_never_varies():
    flat = synthetic(heat=10.0, cool=10.0).with_columns(
        pl.lit(0.0).alias("heating_degrees"), pl.lit(0.0).alias("cooling_degrees"))
    with pytest.raises(ValueError, match="do not vary"):
        fit_weather_model(flat)
