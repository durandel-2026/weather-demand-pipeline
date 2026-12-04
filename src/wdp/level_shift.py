"""Demand has been running above the model since 2022. Does re-levelling fix it?

The best model (calendar + week + weather) is fitted once on the training years. Its
predictions for a year are then shifted by a constant: the model's average error over the
previous k calendar years (k = 0 is the plain model). The constant uses actual demand from
BEFORE the year being predicted, never from the year itself.

Honest selection: k is chosen on validation years (2020-2022, model trained only on the
years before each one), by lowest average RMSE. Only then is it scored once on the test
years 2023-2025. Run: python -m wdp.level_shift      (after `dbt build`)
Explanatory power only: a constant shift says nothing about why demand moved.
"""
import json

import polars as pl

from . import config
from .modeling import TARGET, load_mart, score
from .season import fit_season_weather_model, predict_season_weather_model
from .split import time_split

SEASON = "est_week"
CANDIDATE_K = (0, 1, 2)  # 0 = no re-levelling; k = average error of the previous k years
VALIDATION_YEARS = (2020, 2021, 2022)
TEST_YEARS = (2023, 2024, 2025)


def releveled_predictions(model: dict, data: pl.DataFrame, year: int, k: int) -> pl.DataFrame:
    """Rows of `year` with `pred` = model prediction + average error over the k previous years."""
    pred = predict_season_weather_model(model, data)["pred"]
    err = data.with_columns((pl.col(TARGET) - pred).alias("err"))
    offset = 0.0
    if k:
        past = err.filter(pl.col("year").is_between(year - k, year - 1))
        if past.height == 0:
            raise ValueError(f"no data in the {k} years before {year}")
        offset = float(past["err"].mean())
    out = data.with_columns((pred + offset).alias("pred"), pl.lit(offset).alias("offset"))
    return out.filter(pl.col("year") == year)


def score_year(data: pl.DataFrame, model: dict, year: int, k: int) -> dict:
    out = releveled_predictions(model, data, year, k)
    s = score(out[TARGET], out["pred"])
    s["bias_mw"] = float((out[TARGET] - out["pred"]).mean())
    s["offset_mw"] = float(out["offset"][0])
    return s


def main() -> None:
    mart = load_mart().with_columns(pl.col("est_date").dt.year().alias("year"))
    _, test = time_split(mart)
    if mart.filter(pl.col("year").is_in(TEST_YEARS)).height != test.height:
        raise SystemExit("test years do not match the configured time split")

    print("Validation (model trained on the years before each year)")
    val = {k: [] for k in CANDIDATE_K}
    for y in VALIDATION_YEARS:
        model = fit_season_weather_model(mart.filter(pl.col("year") < y), SEASON)
        for k in CANDIDATE_K:
            val[k].append(score_year(mart, model, y, k))
    for k in CANDIDATE_K:
        mean_rmse = sum(s["rmse_mw"] for s in val[k]) / len(val[k])
        print(f"  k={k}: RMSE by year " + ", ".join(f"{y}: {s['rmse_mw']:,.0f}" for y, s in zip(VALIDATION_YEARS, val[k]))
              + f" | mean {mean_rmse:,.0f} MW")
    best_k = min(CANDIDATE_K, key=lambda k: sum(s["rmse_mw"] for s in val[k]))
    print(f"chosen on validation: k={best_k}")

    print("\nTest (model trained on 2015-2022, never refitted)")
    model = fit_season_weather_model(mart.filter(pl.col("year") < TEST_YEARS[0]), SEASON)
    results = {"chosen_k": best_k, "validation": {str(k): val[k] for k in CANDIDATE_K}, "test": {}}
    print(f"(every candidate is shown; only k={best_k} was chosen without looking at these years)")
    for k in CANDIDATE_K:
        rows = [score_year(mart, model, y, k) for y in TEST_YEARS]
        results["test"][str(k)] = rows
        for y, s in zip(TEST_YEARS, rows):
            print(f"  k={k} {y}: RMSE {s['rmse_mw']:>6,.0f} | MAE {s['mae_mw']:>6,.0f} | bias {s['bias_mw']:>+6,.0f} | offset {s['offset_mw']:>+6,.0f}")
        sse = sum(s["rmse_mw"] ** 2 * s["rows"] for s in rows)
        n = sum(s["rows"] for s in rows)
        print(f"  k={k} all test hours: RMSE {(sse / n) ** 0.5:,.0f} MW" + ("  <- chosen on validation" if k == best_k else ""))
        results["test"][f"{k}_overall_rmse"] = (sse / n) ** 0.5

    path = config.DATA / "model_results.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    saved["level_shift"] = results
    path.write_text(json.dumps(saved, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
