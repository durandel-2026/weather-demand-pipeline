"""Calendar baseline, + month, + weather, on the same test hours.

Run: python -m wdp.compare      (after `dbt build`)
Fits each on the training years (2015-2022), scores each on the test years (2023-2025),
and writes data/model_results.json. Explanatory power only; no causal claim.
"""
import json

from . import config
from .modeling import TARGET, fit_calendar_baseline, load_mart, predict_calendar_baseline, score
from .season import fit_season_baseline, predict_season_baseline
from .split import time_split
from .weather_model import fit_weather_model, predict_weather_model


def main() -> None:
    train, test = time_split(load_mart())

    base = predict_calendar_baseline(fit_calendar_baseline(train), test)
    base_score = score(base[TARGET], base["pred"])
    base_score["fallback_rows"] = int(base["used_fallback"].sum())

    season = predict_season_baseline(fit_season_baseline(train), test)
    season_score = score(season[TARGET], season["pred"])

    wm = fit_weather_model(train)
    weather = predict_weather_model(wm, test)
    w_score = score(weather[TARGET], weather["pred"])
    w_score["heat_mw_per_degree"] = wm["heat_mw_per_degree"]
    w_score["cool_mw_per_degree"] = wm["cool_mw_per_degree"]

    gain = {
        "r2_points": w_score["r2"] - base_score["r2"],
        "rmse_mw": base_score["rmse_mw"] - w_score["rmse_mw"],
        "rmse_pct": 100 * (base_score["rmse_mw"] - w_score["rmse_mw"]) / base_score["rmse_mw"],
    }
    print(f"test hours: {test.height:,} | same rows for every model")
    print(f"calendar baseline : RMSE {base_score['rmse_mw']:,.0f} MW | MAE {base_score['mae_mw']:,.0f} MW | R2 {base_score['r2']:.3f}")
    print(f"baseline + month  : RMSE {season_score['rmse_mw']:,.0f} MW | MAE {season_score['mae_mw']:,.0f} MW | R2 {season_score['r2']:.3f}")
    print(f"baseline + weather: RMSE {w_score['rmse_mw']:,.0f} MW | MAE {w_score['mae_mw']:,.0f} MW | R2 {w_score['r2']:.3f}")
    print(f"gain: R2 +{gain['r2_points']:.3f} | RMSE -{gain['rmse_mw']:,.0f} MW ({gain['rmse_pct']:.1f}%)")
    print(f"fitted: +{wm['heat_mw_per_degree']:,.1f} MW per heating degree C | "
          f"+{wm['cool_mw_per_degree']:,.1f} MW per cooling degree C (base 18 C)")

    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results.update({"calendar_baseline": base_score, "calendar_plus_month": season_score,
                    "calendar_plus_weather": w_score, "gain": gain})
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
