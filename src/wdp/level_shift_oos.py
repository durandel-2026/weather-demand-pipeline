"""Re-levelling with out-of-sample offsets: a redo of the validation in wdp.level_shift.

The flaw in wdp.level_shift: in the validation years the model is fitted on every year before the
target year, and the offset is the model's average error over the previous k years. Those years are
inside the model's training data, so the errors are in-sample (the fit has partly absorbed them) and
the offset undershoots. That can make k = 0 look best, whatever the data would say out of sample.
(The test years are mixed: 2023's offset comes from 2022, in the training years; 2024 and 2025's come
from 2023 and 2024, which are not.)

Design, fixed before running:
  - For each target year Y, freeze the model on the years before Y - MAX_K (MAX_K = 2). Every offset
    year (Y-k .. Y-1, k <= 2) is then after the model's training data, so its error is out of sample.
  - All candidates k = 0, 1, 2 use that same frozen model, so they differ only in the offset
    (k = 0 is the plain frozen model). Same model: calendar + week of year + Toronto temperature.
  - k is chosen on validation years 2020-2022 by lowest mean RMSE (the same rule as before),
    then scored once on the test years 2023-2025.
  - The headline results do NOT change: the main model is still fitted once on 2015-2022. This only
    says whether re-levelling would have been chosen, and how it would have scored, with honest offsets.
Limits: frozen models see fewer years (3 for 2020, 6 for 2023), so their plain RMSE is higher than the
main model's; compare k within a row, not against the main table. Three validation years. Explanatory
power only; a constant shift says nothing about why demand moved.
Run: python -m wdp.level_shift_oos      (after `dbt build`)
"""
import json

import polars as pl

from . import config
from .modeling import TARGET, load_mart, score
from .season import fit_season_weather_model, predict_season_weather_model

SEASON = "est_week"
MAX_K = 2
CANDIDATE_K = (0, 1, 2)
VALIDATION_YEARS = (2020, 2021, 2022)
TEST_YEARS = (2023, 2024, 2025)


def training_stop(year: int) -> int:
    """The model for `year` is fitted on years strictly before this one."""
    return year - MAX_K


def offset_out_of_sample(err: pl.DataFrame, year: int, k: int) -> float:
    """Average error (actual - predicted) over the k years before `year`. `err` has columns `year`, `err`.
    Refuses to use a year that the frozen model was trained on."""
    if k == 0:
        return 0.0
    if year - k < training_stop(year):
        raise ValueError(f"the {k} years before {year} include years the model was trained on")
    past = err.filter(pl.col("year").is_between(year - k, year - 1))
    if past.height == 0:
        raise ValueError(f"no data in the {k} years before {year}")
    return float(past["err"].mean())


def score_year(mart: pl.DataFrame, year: int) -> dict:
    """{k: scores} for target `year`, one frozen model for all k."""
    model = fit_season_weather_model(mart.filter(pl.col("year") < training_stop(year)), SEASON)
    later = mart.filter(pl.col("year") >= training_stop(year))     # offset years and the target year
    pred = predict_season_weather_model(model, later)
    err = pred.select("year", (pl.col(TARGET) - pl.col("pred")).alias("err"))
    target = pred.filter(pl.col("year") == year)
    out = {}
    for k in CANDIDATE_K:
        off = offset_out_of_sample(err, year, k)
        s = score(target[TARGET], target["pred"] + off)
        s["offset_mw"] = off
        s["bias_mw"] = float((target[TARGET] - target["pred"] - off).mean())
        s["train_years"] = f"{mart['year'].min()}-{training_stop(year) - 1}"
        out[k] = s
    return out


def main() -> None:
    mart = load_mart().with_columns(pl.col("est_date").dt.year().alias("year"))
    val = {y: score_year(mart, y) for y in VALIDATION_YEARS}
    print("Validation (frozen model, out-of-sample offsets)")
    mean = {k: sum(val[y][k]["rmse_mw"] for y in VALIDATION_YEARS) / len(VALIDATION_YEARS) for k in CANDIDATE_K}
    for k in CANDIDATE_K:
        print(f"  k={k}: RMSE " + ", ".join(f"{y}: {val[y][k]['rmse_mw']:,.0f}" for y in VALIDATION_YEARS)
              + f" | mean {mean[k]:,.0f} MW | offsets " + ", ".join(f"{val[y][k]['offset_mw']:+,.0f}" for y in VALIDATION_YEARS))
    best_k = min(CANDIDATE_K, key=lambda k: mean[k])
    print(f"chosen on validation: k={best_k}")

    test = {y: score_year(mart, y) for y in TEST_YEARS}
    results = {"chosen_k": best_k, "validation_mean_rmse": {str(k): mean[k] for k in CANDIDATE_K},
               "validation": {str(k): [val[y][k] for y in VALIDATION_YEARS] for k in CANDIDATE_K}, "test": {}}
    print("\nTest (each year's frozen model; every candidate shown, only the chosen k was picked without these years)")
    rows_by_year = {y: mart.filter(pl.col("year") == y).height for y in TEST_YEARS}
    for k in CANDIDATE_K:
        rows = [test[y][k] for y in TEST_YEARS]
        sse = sum(r["rmse_mw"] ** 2 * rows_by_year[y] for r, y in zip(rows, TEST_YEARS))
        overall = (sse / sum(rows_by_year.values())) ** 0.5
        results["test"][str(k)] = rows
        results["test"][f"{k}_overall_rmse"] = overall
        print(f"  k={k}: RMSE " + ", ".join(f"{y}: {r['rmse_mw']:,.0f}" for y, r in zip(TEST_YEARS, rows))
              + f" | all test hours {overall:,.0f} MW | offsets " + ", ".join(f"{r['offset_mw']:+,.0f}" for r in rows)
              + ("  <- chosen" if k == best_k else ""))
    path = config.DATA / "model_results.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    saved["level_shift_out_of_sample"] = results
    path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
