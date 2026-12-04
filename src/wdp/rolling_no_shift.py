"""Rolling-origin check with the demand level shift taken out. A diagnostic, not a forecast.

Question: is the weather gain smaller in 2023-2025 (RMSE cut of 25-27%, against 34-45% in 2018-2022)
because of the level shift (the model's average error grows from under 310 MW to over 1,000 MW)?

Rule fixed before running: same windows as wdp.rolling_origin (test year 2018..2025, train on every
earlier year, calendar + week of year with and without Toronto temperature). In each test year, subtract
each model's own average error (bias) from its errors, so both models are scored on the spread of
their errors only. Weather gain without the shift = 1 - RMSE(week + weather) / RMSE(week), on those
bias-free errors.
The level-shift explanation is supported if the 2023, 2024 and 2025 values all lie inside the range of
the 2018-2022 values (2020 included, as in rolling_origin). Otherwise it is not supported.

Limit: removing a year's own average error uses that year's actual demand, which a real forecast
never has. So these numbers say what the weather gain looks like with the level fixed, not what a
model could achieve. Explanatory power only; no causal claim.
Run: python -m wdp.rolling_no_shift      (after `dbt build`)
"""
import json

from . import config
from .modeling import TARGET, load_mart
from .rolling_origin import FIRST_TEST_YEAR, LAST_TEST_YEAR, error_split, week_predictions, window

EARLIER = range(FIRST_TEST_YEAR, 2023)
RECENT = (2023, 2024, 2025)


def gain_without_bias(actual, pred_week, pred_weather) -> dict:
    """RMSE of each model with its own average error removed, and the reduction from adding weather."""
    a, b = error_split(actual, pred_week), error_split(actual, pred_weather)
    return {"rmse_week": a["rmse_mw"], "rmse_week_weather": b["rmse_mw"],
            "bias_week": a["bias_mw"], "bias_week_weather": b["bias_mw"],
            "rmse_week_no_bias": a["rmse_without_bias_mw"], "rmse_week_weather_no_bias": b["rmse_without_bias_mw"],
            "gain_pct": 100 * (1 - b["rmse_mw"] / a["rmse_mw"]),
            "gain_pct_no_bias": 100 * (1 - b["rmse_without_bias_mw"] / a["rmse_without_bias_mw"])}


def verdict(gains: dict) -> dict:
    """gains: {year: gain_pct_no_bias}. Is each recent year inside the range of the earlier years?"""
    lo, hi = min(gains[y] for y in EARLIER), max(gains[y] for y in EARLIER)
    inside = {y: lo <= gains[y] <= hi for y in RECENT}
    return {"earlier_range_pct": [lo, hi], "recent_inside": inside, "supported": all(inside.values())}


def main() -> None:
    mart = load_mart()
    rows = []
    print("year | RMSE gain with bias | RMSE gain bias removed | week RMSE no bias -> +wx")
    for year in range(FIRST_TEST_YEAR, LAST_TEST_YEAR + 1):
        train, test = window(mart, year)
        p = week_predictions(train, test)
        r = {"test_year": year, "hours": test.height,
             **gain_without_bias(test[TARGET], p["week"], p["week_weather"])}
        rows.append(r)
        print(f"{year} | {r['gain_pct']:5.1f}% | {r['gain_pct_no_bias']:5.1f}% | "
              f"{r['rmse_week_no_bias']:,.0f} -> {r['rmse_week_weather_no_bias']:,.0f} MW "
              f"(bias {r['bias_week']:+,.0f} / {r['bias_week_weather']:+,.0f})")
    v = verdict({r["test_year"]: r["gain_pct_no_bias"] for r in rows})
    print(f"2018-2022 range without bias: {v['earlier_range_pct'][0]:.1f}% to {v['earlier_range_pct'][1]:.1f}%")
    print(f"2023-2025 inside it: {v['recent_inside']} -> level-shift explanation supported: {v['supported']}")

    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results["rolling_no_shift"] = {"yearly": rows, "verdict": v}
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
