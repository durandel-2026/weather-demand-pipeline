"""Calendar-only baseline: hour, weekday, holiday. No weather.

Fit on the training years, score on the test years (time-based split, see split.py).
Run: python -m wdp.baseline      (after `dbt build`)
Writes data/model_results.json so later models can be compared on the same test rows.
"""
import json

from . import config
from .modeling import TARGET, fit_calendar_baseline, load_mart, predict_calendar_baseline, score
from .split import time_split


def main() -> None:
    mart = load_mart()
    train, test = time_split(mart)

    model = fit_calendar_baseline(train)
    scored = predict_calendar_baseline(model, test)
    result = score(scored[TARGET], scored["pred"])
    result["fallback_rows"] = int(scored["used_fallback"].sum())

    # Floor for context: always predict the training average.
    floor = score(test[TARGET], test[TARGET].map_elements(lambda _: model["overall"], return_dtype=float))

    print(f"train: {train.height:,} hours | test: {test.height:,} hours "
          f"({test['hour_start_utc'].min():%Y-%m-%d} to {test['hour_start_utc'].max():%Y-%m-%d} UTC)")
    print(f"calendar baseline: RMSE {result['rmse_mw']:,.0f} MW | MAE {result['mae_mw']:,.0f} MW | "
          f"R2 {result['r2']:.3f} | rows using fallback: {result['fallback_rows']}")
    print(f"always-the-training-average: RMSE {floor['rmse_mw']:,.0f} MW | R2 {floor['r2']:.3f}")

    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results["calendar_baseline"] = result
    results["training_average_floor"] = floor
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
