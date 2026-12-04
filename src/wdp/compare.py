"""Calendar baseline, + month, + weather, + month and weather (and the same with week of year).

Run: python -m wdp.compare      (after `dbt build`)
Fits each on the training years (2015-2022), scores each on the test years (2023-2025),
and writes data/model_results.json. Explanatory power only; no causal claim.
"""
import json

from . import config
from .modeling import TARGET, fit_calendar_baseline, load_mart, predict_calendar_baseline, score
from .season import (fit_season_baseline, fit_season_weather_model, predict_season_baseline,
                     predict_season_weather_model)
from .split import time_split
from .weather_model import fit_weather_model, predict_weather_model


def predict_all_models(mart):
    """Fit six models on the training years of `mart`. Returns (test, models, fits) where
    `models` maps a name to that model's `pred` Series on the test rows (same row order for all)
    and `fits` holds each weather model's fitted slopes."""
    train, test = time_split(mart)
    preds, fits = {}, {}

    base = predict_calendar_baseline(fit_calendar_baseline(train), test)
    preds["calendar"] = base["pred"]
    fits["fallback_rows"] = int(base["used_fallback"].sum())

    wm = fit_weather_model(train)
    preds["calendar_weather"] = predict_weather_model(wm, test)["pred"]
    fits["calendar_weather"] = wm

    for season, label in (("est_month", "month"), ("est_week", "week")):
        preds[f"calendar_{label}"] = predict_season_baseline(fit_season_baseline(train, season), test)["pred"]
        sw_model = fit_season_weather_model(train, season)
        preds[f"calendar_{label}_weather"] = predict_season_weather_model(sw_model, test)["pred"]
        fits[f"calendar_{label}_weather"] = sw_model
    return test, preds, fits


def score_all_models(mart) -> dict:
    """Fit the models on the training years of `mart`, score them on the test years."""
    test, preds, fits = predict_all_models(mart)
    scores = {name: score(test[TARGET], pred) for name, pred in preds.items()}
    scores["calendar"]["fallback_rows"] = fits["fallback_rows"]
    for name in ("calendar_weather", "calendar_month_weather", "calendar_week_weather"):
        scores[name]["heat_mw_per_degree"] = fits[name]["heat_mw_per_degree"]
        scores[name]["cool_mw_per_degree"] = fits[name]["cool_mw_per_degree"]
    return {"test_rows": test.height, "base": scores["calendar"], "season": scores["calendar_month"],
            "weather": scores["calendar_weather"], "season_weather": scores["calendar_month_weather"],
            "week": scores["calendar_week"], "week_weather": scores["calendar_week_weather"]}


def main() -> None:
    r = score_all_models(load_mart())
    base_score, season_score, w_score, sw_score = r["base"], r["season"], r["weather"], r["season_weather"]

    gain = {
        "r2_points": w_score["r2"] - base_score["r2"],
        "rmse_mw": base_score["rmse_mw"] - w_score["rmse_mw"],
        "rmse_pct": 100 * (base_score["rmse_mw"] - w_score["rmse_mw"]) / base_score["rmse_mw"],
    }
    gain_beyond_season = {
        "r2_points": sw_score["r2"] - season_score["r2"],
        "rmse_mw": season_score["rmse_mw"] - sw_score["rmse_mw"],
        "rmse_pct": 100 * (season_score["rmse_mw"] - sw_score["rmse_mw"]) / season_score["rmse_mw"],
    }
    print(f"test hours: {r['test_rows']:,} | same rows for every model")
    print(f"calendar baseline : RMSE {base_score['rmse_mw']:,.0f} MW | MAE {base_score['mae_mw']:,.0f} MW | R2 {base_score['r2']:.3f}")
    print(f"baseline + month  : RMSE {season_score['rmse_mw']:,.0f} MW | MAE {season_score['mae_mw']:,.0f} MW | R2 {season_score['r2']:.3f}")
    print(f"baseline + weather: RMSE {w_score['rmse_mw']:,.0f} MW | MAE {w_score['mae_mw']:,.0f} MW | R2 {w_score['r2']:.3f}")
    print(f"base + month + wx : RMSE {sw_score['rmse_mw']:,.0f} MW | MAE {sw_score['mae_mw']:,.0f} MW | R2 {sw_score['r2']:.3f}")
    week_score, ww_score = r["week"], r["week_weather"]
    print(f"baseline + week   : RMSE {week_score['rmse_mw']:,.0f} MW | MAE {week_score['mae_mw']:,.0f} MW | R2 {week_score['r2']:.3f}")
    print(f"base + week + wx  : RMSE {ww_score['rmse_mw']:,.0f} MW | MAE {ww_score['mae_mw']:,.0f} MW | R2 {ww_score['r2']:.3f}")
    print(f"weather beyond week     : R2 {ww_score['r2'] - week_score['r2']:+.3f} | RMSE -{week_score['rmse_mw'] - ww_score['rmse_mw']:,.0f} MW "
          f"({100 * (week_score['rmse_mw'] - ww_score['rmse_mw']) / week_score['rmse_mw']:.1f}%) | "
          f"slopes +{ww_score['heat_mw_per_degree']:,.1f} / +{ww_score['cool_mw_per_degree']:,.1f} MW per degree C")
    print(f"weather beyond calendar : R2 {gain['r2_points']:+.3f}")
    print(f"month beyond calendar   : R2 {season_score['r2'] - base_score['r2']:+.3f}")
    print(f"weather beyond month    : R2 {gain_beyond_season['r2_points']:+.3f} | RMSE -{gain_beyond_season['rmse_mw']:,.0f} MW ({gain_beyond_season['rmse_pct']:.1f}%)")
    print(f"fitted without month: +{w_score['heat_mw_per_degree']:,.1f} MW per heating degree C | "
          f"+{w_score['cool_mw_per_degree']:,.1f} MW per cooling degree C (base 18 C)")
    print(f"fitted with month   : +{sw_score['heat_mw_per_degree']:,.1f} MW per heating degree C | "
          f"+{sw_score['cool_mw_per_degree']:,.1f} MW per cooling degree C")

    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results.update({"calendar_baseline": base_score, "calendar_plus_month": season_score,
                    "calendar_plus_weather": w_score, "gain": gain,
                    "calendar_plus_month_plus_weather": sw_score, "gain_beyond_season": gain_beyond_season,
                    "calendar_plus_week": week_score, "calendar_plus_week_plus_weather": ww_score})
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
