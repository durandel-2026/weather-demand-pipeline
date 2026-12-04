"""Where are the models wrong? Errors by test year, season and time of day.

For each group of test hours and each model: RMSE (MW), MAE (MW) and bias (MW).
bias = average of (actual - predicted). Positive: the model predicts too low on average
for those hours. Negative: too high.

Groups use the mart's EST calendar columns: year of est_date; meteorological season from
est_month (winter = Dec-Feb, spring = Mar-May, summer = Jun-Aug, autumn = Sep-Nov);
time of day from est_hour (overnight 0-5, morning 6-11, afternoon 12-17, evening 18-23).
Same test hours and the same fitted models as `wdp.compare`. Explanatory power only.
Run: python -m wdp.errors      (after `dbt build`)
"""
import json

import polars as pl

from . import config
from .compare import predict_all_models
from .modeling import TARGET, load_mart

MODELS = [("calendar", "calendar"), ("calendar_month", "+ month"), ("calendar_week", "+ week"),
          ("calendar_weather", "+ weather"), ("calendar_month_weather", "+ month + wx"),
          ("calendar_week_weather", "+ week + wx")]
SEASON = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
          6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn", 11: "autumn"}


def add_groups(test: pl.DataFrame) -> pl.DataFrame:
    """Add year, season and time_of_day columns from the mart's EST calendar columns."""
    tod = (pl.when(pl.col("est_hour") < 6).then(pl.lit("1 overnight 0-5"))
           .when(pl.col("est_hour") < 12).then(pl.lit("2 morning 6-11"))
           .when(pl.col("est_hour") < 18).then(pl.lit("3 afternoon 12-17"))
           .otherwise(pl.lit("4 evening 18-23")))
    return test.with_columns(
        pl.col("est_date").dt.year().alias("year"),
        pl.col("est_month").replace_strict(SEASON, return_dtype=pl.Utf8).alias("season"),
        tod.alias("time_of_day"),
    )


def breakdown(test: pl.DataFrame, preds: dict, group: str) -> pl.DataFrame:
    """One row per (group value, model): rows, rmse_mw, mae_mw, bias_mw."""
    frames = []
    for key, _ in MODELS:
        err = test.with_columns((pl.col(TARGET) - preds[key]).alias("err"))
        frames.append(err.group_by(group).agg(
            pl.len().alias("rows"),
            (pl.col("err") ** 2).mean().sqrt().alias("rmse_mw"),
            pl.col("err").abs().mean().alias("mae_mw"),
            pl.col("err").mean().alias("bias_mw"),
        ).with_columns(pl.lit(key).alias("model")))
    return pl.concat(frames).sort(group, "model")


def print_table(df: pl.DataFrame, group: str, metric: str, title: str) -> None:
    print(f"\n{title}")
    print(f"{group:20}{'hours':>7}" + "".join(f"{label:>14}" for _, label in MODELS))
    for g in sorted(df[group].unique().to_list()):
        sub = df.filter(pl.col(group) == g)
        by_model = {r["model"]: r[metric] for r in sub.iter_rows(named=True)}
        print(f"{str(g):20}{sub['rows'][0]:>7,}" + "".join(f"{by_model[k]:>14,.0f}" for k, _ in MODELS))


def main() -> None:
    test, preds, _ = predict_all_models(load_mart())
    test = add_groups(test)
    results = {}
    for group in ("year", "season", "time_of_day"):
        table = breakdown(test, preds, group)
        results[group] = table.to_dicts()
        print_table(table, group, "rmse_mw", f"RMSE (MW) by {group}")
        print_table(table, group, "bias_mw", f"Bias (MW, actual - predicted) by {group}")
        if group == "season":
            print_table(table, group, "mae_mw", "MAE (MW) by season")
    path = config.DATA / "model_results.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    saved["errors_breakdown"] = results
    path.write_text(json.dumps(saved, indent=2))
    print(f"\nwrote {path.name}")


if __name__ == "__main__":
    main()
