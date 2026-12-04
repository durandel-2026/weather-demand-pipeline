"""Does retraining on a later window help the best model? (calendar + week of year + Toronto temperature)

The level-shift section of the README quotes a retraining result. This is that check as code, so it can be
rerun. For each test year 2023-2025, three training windows, all ending just before the test year:
  fixed     2015-2022, the main split (the same model for every test year)
  all       every year before the test year (2015 up to the year before, the rolling-origin setup)
  last 4    only the 4 years before the test year
Same model, same test hours, same cut convention as everywhere else.

Exploratory, not a rule set in advance: the 4-year window was a single try, it was not chosen on validation
years, and with three test years it cannot say which window is best. It shows how much of the error a
later training window removes. Explanatory power only; no causal claim.
Run: python -m wdp.retrain_window      (after `dbt build`)
"""
import json

import polars as pl

from . import config
from .modeling import TARGET, load_mart, score
from .rolling_origin import error_split, year_start
from .season import fit_season_weather_model, predict_season_weather_model

TEST_YEARS = (2023, 2024, 2025)
WINDOWS = {"fixed_2015_2022": lambda y: (2015, 2023), "all_earlier_years": lambda y: (2015, y),
           "last_4_years": lambda y: (y - 4, y)}   # (first training year, first year NOT in training)


def slice_years(mart: pl.DataFrame, first: int, stop: int) -> pl.DataFrame:
    """Hours from the start of `first` up to (not including) the start of `stop`."""
    return mart.filter((pl.col("hour_start_utc") >= year_start(first)) & (pl.col("hour_start_utc") < year_start(stop)))


def run_window(mart: pl.DataFrame, test_year: int, first: int, stop: int) -> dict:
    if stop > test_year:
        raise ValueError("training would run into the test year")
    train, test = slice_years(mart, first, stop), slice_years(mart, test_year, test_year + 1)
    pred = predict_season_weather_model(fit_season_weather_model(train, "est_week"), test)["pred"]
    return {"train_years": f"{first}-{stop - 1}", "test_hours": test.height, **error_split(test[TARGET], pred),
            "r2": score(test[TARGET], pred)["r2"]}


def main() -> None:
    mart = load_mart()
    out = {}
    print("test year | window | training years | RMSE (MW) | bias (MW) | RMSE without bias")
    for y in TEST_YEARS:
        for name, span in WINDOWS.items():
            r = out.setdefault(str(y), {})[name] = run_window(mart, y, *span(y))
            print(f"{y} | {name} | {r['train_years']} | {r['rmse_mw']:,.0f} | {r['bias_mw']:+,.0f} | {r['rmse_without_bias_mw']:,.0f}")
    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results["retrain_window"] = out
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
