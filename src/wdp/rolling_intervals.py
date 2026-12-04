"""95% intervals on the yearly weather gains from wdp.rolling_origin and wdp.rolling_no_shift.

For each test year 2018..2025 (same windows and models as rolling_origin), resample whole days
(est_date) of that year with replacement, 2000 times, seed fixed, and recompute from each resample:
  gain as scored          = 1 - RMSE(week + weather) / RMSE(week)
  gain, average removed   = the same with each model's own average error (inside the resample) removed
The interval is the 2.5th to 97.5th percentile of the resampled gains.

Rule fixed before running: 2023's shortfall in the average-removed gain (36.2% against the 2018-2022
range 39.2-44.4%) counts as within sampling noise if its interval overlaps that range; if the
interval lies wholly below the range, the shortfall is more than sampling noise.

What the interval covers: which days of that one year happened to be sampled (days are resampled
as blocks because hours within a day are correlated). It does NOT cover the uncertainty in the fitted
models, or how much gains differ from year to year. Explanatory power only; no causal claim.
Run: python -m wdp.rolling_intervals      (after `dbt build`)
"""
import json
import random

import polars as pl

from . import config
from .modeling import TARGET, load_mart
from .rolling_origin import FIRST_TEST_YEAR, LAST_TEST_YEAR, week_predictions, window

REPS, SEED = 2000, 20260101


def gains(days: list) -> tuple:
    """days: rows of (n, sum_ea, sum_ea2, sum_eb, sum_eb2), the hours, errors and squared errors of the
    week model (a) and the week + weather model (b). Returns (gain as scored, gain average removed), in %."""
    n = sum(d[0] for d in days)
    ea, ea2 = sum(d[1] for d in days) / n, sum(d[2] for d in days) / n
    eb, eb2 = sum(d[3] for d in days) / n, sum(d[4] for d in days) / n
    scored = 100 * (1 - (eb2 / ea2) ** 0.5)
    removed = 100 * (1 - (max(eb2 - eb ** 2, 0.0) / max(ea2 - ea ** 2, 0.0)) ** 0.5)
    return scored, removed


def bootstrap(days: list, reps: int = REPS, seed: int = SEED) -> dict:
    rng = random.Random(seed)
    draws = [gains(rng.choices(days, k=len(days))) for _ in range(reps)]
    point = gains(days)
    out = {}
    for i, name in enumerate(("scored", "average_removed")):
        s = sorted(d[i] for d in draws)
        out[name] = {"gain_pct": point[i], "ci95_low": s[int(0.025 * reps)], "ci95_high": s[int(0.975 * reps) - 1]}
    return out


def day_rows(test: pl.DataFrame, pred_week, pred_weather) -> list:
    ea, eb = test[TARGET] - pred_week, test[TARGET] - pred_weather
    d = pl.DataFrame({"day": test["est_date"], "ea": ea, "eb": eb}).group_by("day").agg(
        pl.len().alias("n"), pl.col("ea").sum().alias("sa"), (pl.col("ea") ** 2).sum().alias("sa2"),
        pl.col("eb").sum().alias("sb"), (pl.col("eb") ** 2).sum().alias("sb2")).sort("day")  # fixed order, or the seed picks different days each run
    return [tuple(r) for r in d.select("n", "sa", "sa2", "sb", "sb2").iter_rows()]


def main() -> None:
    mart = load_mart()
    rows = []
    print("year | gain as scored (95% interval) | gain, average removed (95% interval)")
    for year in range(FIRST_TEST_YEAR, LAST_TEST_YEAR + 1):
        train, test = window(mart, year)
        p = week_predictions(train, test)
        r = {"test_year": year, "days": test["est_date"].n_unique(), **bootstrap(day_rows(test, p["week"], p["week_weather"]))}
        rows.append(r)
        a, b = r["scored"], r["average_removed"]
        print(f"{year} | {a['gain_pct']:5.1f}% ({a['ci95_low']:.1f} to {a['ci95_high']:.1f}) | "
              f"{b['gain_pct']:5.1f}% ({b['ci95_low']:.1f} to {b['ci95_high']:.1f})")
    earlier = [r["average_removed"]["gain_pct"] for r in rows if r["test_year"] <= 2022]
    lo, hi = min(earlier), max(earlier)
    y23 = next(r for r in rows if r["test_year"] == 2023)["average_removed"]
    overlaps = y23["ci95_high"] >= lo and y23["ci95_low"] <= hi
    print(f"2018-2022 range (average removed): {lo:.1f}% to {hi:.1f}% | 2023 interval overlaps it: {overlaps}")
    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results["rolling_intervals"] = {"yearly": rows, "earlier_range_pct": [lo, hi], "y2023_overlaps_earlier_range": overlaps,
                                    "reps": REPS, "seed": SEED}
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
