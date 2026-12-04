"""Toronto-only temperature vs a demand-weighted temperature over the 10 IESO zones' stations.

Three marts from the same dbt models, differing only in var temperature_source:
  toronto (warehouse.duckdb), zone_a (warehouse_zone_a.duckdb), zone_b (warehouse_zone_b.duckdb).
Every model is fitted and scored on the SAME hours: those present in all three marts (an hour a
weighted series cannot cover is dropped for every series, training and test alike, and counted).
Same split as always (train 2015-2022, test 2023-2025) and the same six models as wdp.compare.

Also a paired day-block bootstrap of the RMSE difference (resampling whole test days, seed fixed),
so a small gap is not read as a result when it is inside the noise.
Run: python -m wdp.station_compare   (after `dbt build` for the dev, zone_a and zone_b targets)
Explanatory power only; no causal claim.
"""
import json
import random

import polars as pl

from . import config
from .compare import predict_all_models
from .modeling import TARGET, load_mart, score

SOURCES = {"toronto": "warehouse.duckdb", "zone_a": "warehouse_zone_a.duckdb", "zone_b": "warehouse_zone_b.duckdb"}
MODELS = ["calendar", "calendar_weather", "calendar_month", "calendar_month_weather",
          "calendar_week", "calendar_week_weather"]
BOOTSTRAP_REPS = 2000
SEED = 20260101


def common_hours_marts() -> tuple:
    """Each source's mart restricted to the hours in all three. Returns (marts, hours dropped per source)."""
    marts = {k: load_mart(w) for k, w in SOURCES.items()}
    common = marts["toronto"].select("hour_start_utc")
    for m in marts.values():
        common = common.join(m.select("hour_start_utc"), on="hour_start_utc", how="inner")
    dropped = {k: m.height - common.height for k, m in marts.items()}
    return {k: m.join(common, on="hour_start_utc", how="inner").sort("hour_start_utc") for k, m in marts.items()}, dropped


def paired_rmse_difference(se_a: list, se_b: list, groups: list, reps: int = BOOTSTRAP_REPS, seed: int = SEED) -> dict:
    """RMSE(b) - RMSE(a) with a 95% interval, resampling whole groups (days) of squared errors.
    A negative difference means b has the smaller error."""
    by_group = {}
    for g, a, b in zip(groups, se_a, se_b):
        t = by_group.setdefault(g, [0.0, 0.0, 0])
        t[0] += a
        t[1] += b
        t[2] += 1
    days = list(by_group.values())
    rng = random.Random(seed)
    diffs = []
    for _ in range(reps):
        pick = rng.choices(days, k=len(days))
        n = sum(d[2] for d in pick)
        diffs.append((sum(d[1] for d in pick) / n) ** 0.5 - (sum(d[0] for d in pick) / n) ** 0.5)
    diffs.sort()
    n = sum(d[2] for d in days)
    point = (sum(d[1] for d in days) / n) ** 0.5 - (sum(d[0] for d in days) / n) ** 0.5
    return {"diff_rmse_mw": point, "ci95_low": diffs[int(0.025 * reps)], "ci95_high": diffs[int(0.975 * reps) - 1]}


def main() -> None:
    marts, dropped = common_hours_marts()
    print(f"hours in all three marts: {marts['toronto'].height:,} | dropped to make them common: {dropped}")
    results, preds_by_source, test = {}, {}, None
    for name, mart in marts.items():
        test, preds, fits = predict_all_models(mart)
        preds_by_source[name] = preds
        results[name] = {m: score(test[TARGET], preds[m]) for m in MODELS}
        for m in ("calendar_weather", "calendar_month_weather", "calendar_week_weather"):
            results[name][m]["heat_mw_per_degree"] = fits[m]["heat_mw_per_degree"]
            results[name][m]["cool_mw_per_degree"] = fits[m]["cool_mw_per_degree"]
    print(f"test hours: {test.height:,}\n")
    print(f"{'model':26}" + "".join(f"{s + ' R2':>13}{s + ' RMSE':>15}" for s in SOURCES))
    for m in MODELS:
        print(f"{m:26}" + "".join(f"{results[s][m]['r2']:>13.4f}{results[s][m]['rmse_mw']:>12,.0f} MW" for s in SOURCES))

    days = test["est_date"].cast(pl.String).to_list()
    actual = test[TARGET]
    tests = {}
    print("\nRMSE difference vs Toronto-only (negative = weighted temperature has the smaller error), 95% day-block bootstrap:")
    for m in ("calendar_weather", "calendar_month_weather", "calendar_week_weather"):
        se = {s: ((actual - preds_by_source[s][m]) ** 2).to_list() for s in SOURCES}
        for s in ("zone_a", "zone_b"):
            d = paired_rmse_difference(se["toronto"], se[s], days)
            tests[f"{m}__{s}_vs_toronto"] = d
            print(f"  {m:24} {s} - toronto: {d['diff_rmse_mw']:+7.1f} MW  [{d['ci95_low']:+.1f}, {d['ci95_high']:+.1f}]")
        d = paired_rmse_difference(se["zone_a"], se["zone_b"], days)
        tests[f"{m}__zone_b_vs_zone_a"] = d
        print(f"  {m:24} zone_b - zone_a: {d['diff_rmse_mw']:+7.1f} MW  [{d['ci95_low']:+.1f}, {d['ci95_high']:+.1f}]")

    path = config.DATA / "model_results.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    out["station_compare"] = {"common_hours": marts["toronto"].height, "dropped_to_common": dropped,
                              "test_hours": test.height, "scores": results, "paired_bootstrap": tests}
    path.write_text(json.dumps(out, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
