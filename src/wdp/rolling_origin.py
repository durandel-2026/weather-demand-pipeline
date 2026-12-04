"""Does the weather gain hold when the train/test cut moves? (rolling origin)

Rule fixed before running: for each test year 2018..2025, train on every year before it (2015 up to
the year before) and test on that calendar year (cut at 05:00 UTC on 1 January = midnight fixed EST,
the same convention as the main split). Models: calendar + week of year, with and without Toronto
temperature. The weather gain is stable if it is positive in every test year and the 2023-2025 values
lie inside the range of the earlier years.

Also compares, on the same 2023-2025 hours, the main fixed cut (train 2015-2022 once) with refitting
each year, and splits each year's error into bias (average error) and the spread left after removing it.
Run: python -m wdp.rolling_origin      (after `dbt build`). Explanatory power only; no causal claim.
"""
import json
from datetime import datetime, timezone

import polars as pl

from . import config
from .modeling import TARGET, fit_calendar_baseline, load_mart, predict_calendar_baseline, score
from .season import (fit_season_baseline, fit_season_weather_model, predict_season_baseline,
                     predict_season_weather_model)

FIRST_TEST_YEAR, LAST_TEST_YEAR = 2018, 2025


def year_start(year: int) -> datetime:
    """Midnight fixed EST on 1 January, as a UTC timestamp (the cut convention used everywhere)."""
    return datetime(year, 1, 1, 5, tzinfo=timezone.utc)


def window(mart: pl.DataFrame, test_year: int, train_end_year: int = None):
    """(train, test): train = every hour before `train_end_year` starts (default: the test year),
    test = the test year. Train is always strictly earlier than test."""
    end = train_end_year if train_end_year is not None else test_year
    if end > test_year:
        raise ValueError("training would run into the test year")
    train = mart.filter(pl.col("hour_start_utc") < year_start(end))
    test = mart.filter((pl.col("hour_start_utc") >= year_start(test_year)) & (pl.col("hour_start_utc") < year_start(test_year + 1)))
    return train, test


def week_predictions(train: pl.DataFrame, test: pl.DataFrame) -> dict:
    return {
        "calendar": predict_calendar_baseline(fit_calendar_baseline(train), test)["pred"],
        "week": predict_season_baseline(fit_season_baseline(train, "est_week"), test)["pred"],
        "week_weather": predict_season_weather_model(fit_season_weather_model(train, "est_week"), test)["pred"],
    }


def error_split(actual: pl.Series, predicted: pl.Series) -> dict:
    """RMSE, bias (mean of actual minus predicted) and RMSE after removing the bias."""
    err = actual - predicted
    mse, bias = float((err ** 2).mean()), float(err.mean())
    return {"rmse_mw": mse ** 0.5, "bias_mw": bias, "rmse_without_bias_mw": max(mse - bias ** 2, 0.0) ** 0.5}


def main() -> None:
    mart = load_mart()
    yearly = []
    print("test year | train yrs | hours | R2 week | R2 week+wx | R2 gain | RMSE week -> +wx | RMSE gain | bias best")
    for y in range(FIRST_TEST_YEAR, LAST_TEST_YEAR + 1):
        train, test = window(mart, y)
        p = week_predictions(train, test)
        w, wx = score(test[TARGET], p["week"]), score(test[TARGET], p["week_weather"])
        row = {"test_year": y, "train_years": y - 2015, "hours": test.height,
               "r2_week": w["r2"], "r2_week_weather": wx["r2"], "r2_gain": wx["r2"] - w["r2"],
               "rmse_week": w["rmse_mw"], "rmse_week_weather": wx["rmse_mw"],
               "rmse_gain_pct": 100 * (w["rmse_mw"] - wx["rmse_mw"]) / w["rmse_mw"],
               "bias_best_mw": float((test[TARGET] - p["week_weather"]).mean())}
        yearly.append(row)
        print(f"{y} | {row['train_years']:>2} | {row['hours']:,} | {w['r2']:.3f} | {wx['r2']:.3f} | {row['r2_gain']:+.3f} | "
              f"{w['rmse_mw']:,.0f} -> {wx['rmse_mw']:,.0f} | {row['rmse_gain_pct']:.1f}% | {row['bias_best_mw']:+,.0f}")

    earlier, recent = [r for r in yearly if r["test_year"] < 2023], [r for r in yearly if r["test_year"] >= 2023]
    verdict = {
        "positive_every_year": all(r["r2_gain"] > 0 for r in yearly),
        "recent_r2_gain_inside_earlier_range": all(min(e["r2_gain"] for e in earlier) <= r["r2_gain"] <= max(e["r2_gain"] for e in earlier) for r in recent),
        "recent_rmse_gain_inside_earlier_range": all(min(e["rmse_gain_pct"] for e in earlier) <= r["rmse_gain_pct"] <= max(e["rmse_gain_pct"] for e in earlier) for r in recent),
    }
    print(verdict)

    # Same 2023-2025 hours: the main fixed cut vs refitting each year.
    test_all = mart.filter((pl.col("hour_start_utc") >= year_start(2023)) & (pl.col("hour_start_utc") < year_start(2026)))
    fixed_train = mart.filter(pl.col("hour_start_utc") < year_start(2023))
    fixed = week_predictions(fixed_train, test_all)
    rolling_parts = [week_predictions(*window(mart, y)) for y in (2023, 2024, 2025)]
    rolling = {k: pl.concat([p[k] for p in rolling_parts]) for k in ("week", "week_weather")}
    same_hours = {}
    for name, p in (("fixed_cut", fixed), ("rolling", rolling)):
        w, wx = score(test_all[TARGET], p["week"]), score(test_all[TARGET], p["week_weather"])
        same_hours[name] = {"r2_week": w["r2"], "r2_week_weather": wx["r2"], "r2_gain": wx["r2"] - w["r2"],
                            "rmse_week": w["rmse_mw"], "rmse_week_weather": wx["rmse_mw"],
                            "rmse_gain_pct": 100 * (w["rmse_mw"] - wx["rmse_mw"]) / w["rmse_mw"]}
        print(f"{name:10} 2023-2025 pooled: R2 {w['r2']:.3f} -> {wx['r2']:.3f} ({same_hours[name]['r2_gain']:+.3f}), "
              f"RMSE {w['rmse_mw']:,.0f} -> {wx['rmse_mw']:,.0f} ({same_hours[name]['rmse_gain_pct']:.1f}%)")

    bias_split = {}
    for i, y in enumerate((2023, 2024, 2025)):
        t = window(mart, y)[1]
        bias_split[y] = {"fixed": error_split(t[TARGET], week_predictions(fixed_train, t)["week_weather"]),
                         "rolling": error_split(t[TARGET], rolling_parts[i]["week_weather"])}
        f, r = bias_split[y]["fixed"], bias_split[y]["rolling"]
        print(f"{y}: fixed RMSE {f['rmse_mw']:,.0f} bias {f['bias_mw']:+,.0f} no-bias {f['rmse_without_bias_mw']:,.0f} | "
              f"rolling RMSE {r['rmse_mw']:,.0f} bias {r['bias_mw']:+,.0f} no-bias {r['rmse_without_bias_mw']:,.0f}")

    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results["rolling_origin"] = {"yearly": yearly, "verdict": verdict, "same_hours_2023_2025": same_hours, "bias_split": bias_split}
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
