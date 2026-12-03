"""Metrics and the calendar baseline, on tiny hand-checkable frames."""
import math

import pytest

pl = pytest.importorskip("polars")

from wdp.modeling import fit_calendar_baseline, predict_calendar_baseline, score  # noqa: E402


def train_frame():
    # Two weekday/hour slots, normal days and one holiday slot.
    return pl.DataFrame({
        "est_dow": [1, 1, 1, 1, 1],
        "est_hour": [9, 9, 9, 10, 9],
        "is_holiday": [False, False, False, False, True],
        "ontario_demand_mw": [100.0, 110.0, 120.0, 200.0, 50.0],
    })


def test_score_perfect_prediction():
    y = pl.Series([1.0, 2.0, 3.0])
    r = score(y, y)
    assert r["rmse_mw"] == 0 and r["mae_mw"] == 0 and r["r2"] == 1


def test_score_known_numbers():
    y = pl.Series([10.0, 20.0, 30.0, 40.0])
    p = pl.Series([12.0, 18.0, 33.0, 37.0])  # errors 2, 2, 3, 3
    r = score(y, p)
    assert r["mae_mw"] == pytest.approx(2.5)
    assert r["rmse_mw"] == pytest.approx(math.sqrt((4 + 4 + 9 + 9) / 4))
    assert r["r2"] == pytest.approx(1 - 26 / 500)  # SST = 225+25+25+225 = 500


def test_score_predicting_the_mean_gives_r2_zero():
    y = pl.Series([1.0, 2.0, 3.0, 4.0])
    assert score(y, pl.Series([2.5] * 4))["r2"] == pytest.approx(0.0)


def test_baseline_is_the_group_average():
    model = fit_calendar_baseline(train_frame())
    new = pl.DataFrame({"est_dow": [1, 1, 1], "est_hour": [9, 10, 9],
                        "is_holiday": [False, False, True]})
    out = predict_calendar_baseline(model, new)
    assert out["pred"].to_list() == [110.0, 200.0, 50.0]
    assert out["used_fallback"].to_list() == [False, False, False]


def test_unseen_combination_falls_back_to_weekday_hour_then_overall():
    model = fit_calendar_baseline(train_frame())
    new = pl.DataFrame({"est_dow": [1, 1, 3], "est_hour": [10, 9, 5],
                        "is_holiday": [True, True, False]})  # (1,10,holiday) unseen; dow 3 unseen
    out = predict_calendar_baseline(model, new)
    assert out["used_fallback"].to_list() == [True, False, True]
    assert out["pred"][0] == 200.0                     # weekday/hour average
    assert out["pred"][2] == pytest.approx(116.0)      # overall training average


def test_test_values_cannot_change_predictions():
    model = fit_calendar_baseline(train_frame())
    base = pl.DataFrame({"est_dow": [1], "est_hour": [9], "is_holiday": [False],
                         "ontario_demand_mw": [1.0]})
    changed = base.with_columns(pl.lit(99999.0).alias("ontario_demand_mw"))
    a = predict_calendar_baseline(model, base)["pred"].to_list()
    b = predict_calendar_baseline(model, changed)["pred"].to_list()
    assert a == b  # prediction uses only the calendar columns and the training fit
