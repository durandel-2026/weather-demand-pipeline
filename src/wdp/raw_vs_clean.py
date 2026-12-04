"""How much does cleaning the weather change the answer?

Cleaned path: the dbt mart (weather rows that passed every rule).
Raw path: every downloaded ECCC row, no rules applied, with a missing temperature read
as 0 C, which is what a naive pipeline that keeps those rows would do. A pipeline that
simply drops rows with no temperature gets exactly the cleaned result, because that is
the only thing the cleaning step removed.

Same demand, same split (train 2015-2022, test 2023-2025), same model for both paths.
Both paths run the same dbt models; only the weather file differs (var weather_file).
Run: python -m wdp.raw_vs_clean      (after `python -m wdp.clean` and `dbt build`)
"""
import json
import subprocess
import sys

import polars as pl

from . import config
from .clean import eccc_to_frame, latest_pulls
from .modeling import TARGET, fit_calendar_baseline, load_mart, predict_calendar_baseline, score
from .split import time_split
from .weather_model import fit_weather_model, predict_weather_model

RAW_PATH_DIR = config.DATA / "raw_path"


def write_raw_weather_file() -> None:
    """Every downloaded ECCC row for the primary station, no rules applied, missing temperature
    read as 0 C. Written in the same columns as the cleaned weather file so dbt can read it."""
    files = latest_pulls(sorted((config.RAW / "eccc").rglob("*.json")))
    raw = eccc_to_frame(files).filter((pl.col("station_id") == config.PRIMARY_STATION)
                                      & pl.col("utc_ts").is_not_null())
    RAW_PATH_DIR.mkdir(parents=True, exist_ok=True)
    raw.select("station_id", "utc_ts", pl.col("temp_c").fill_null(0.0), "temp_flag").write_parquet(
        RAW_PATH_DIR / "weather.parquet")


def build_raw_mart() -> pl.DataFrame:
    """The same dbt models as the cleaned path (so the same calendar and degree columns), pointed
    at the raw weather file and a separate warehouse."""
    write_raw_weather_file()
    cmd = [sys.executable, "-m", "dbt.cli.main", "build", "--profiles-dir", ".", "--target", "raw_path",
           "--select", "+hourly_demand_weather",
           # Run a test only if all the models it reads are selected. The default (eager) also picks tests
           # that read zone_weighted_temp, which is not built here (the raw file has one station only).
           "--indirect-selection", "cautious",
           "--vars", "{weather_file: ../data/raw_path/weather.parquet}"]
    out = subprocess.run(cmd, cwd=config.ROOT / "dbt_project", capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"dbt build on the raw weather failed: {out.stdout[-3000:]}")
    return load_mart("warehouse_raw.duckdb")


def run_models(mart: pl.DataFrame) -> dict:
    train, test = time_split(mart)
    base = predict_calendar_baseline(fit_calendar_baseline(train), test)
    wm = fit_weather_model(train)
    weather = predict_weather_model(wm, test)
    return {
        "train_hours": train.height,
        "test_hours": test.height,
        "baseline": score(base[TARGET], base["pred"]),
        "with_weather": score(weather[TARGET], weather["pred"]),
        "heat_mw_per_degree": wm["heat_mw_per_degree"],
        "cool_mw_per_degree": wm["cool_mw_per_degree"],
    }


def main() -> None:
    clean_mart = load_mart()
    raw_mart = build_raw_mart()

    extra = raw_mart.join(clean_mart.select("hour_start_utc"), on="hour_start_utc", how="anti")
    print(f"hours in the raw path but not the cleaned path: {extra.height} "
          f"(mean demand {extra[TARGET].mean():,.0f} MW; all read as 0 C)")

    clean, raw = run_models(clean_mart), run_models(raw_mart)
    print(f"{'':22}{'rows (train/test)':>20}{'R2 base':>10}{'R2 +weather':>13}{'RMSE +weather':>15}{'heat MW/C':>11}{'cool MW/C':>11}")
    for name, r in (("cleaned weather", clean), ("raw weather (0 C fill)", raw)):
        print(f"{name:22}{r['train_hours']:>10,}/{r['test_hours']:<9,}{r['baseline']['r2']:>10.4f}"
              f"{r['with_weather']['r2']:>13.4f}{r['with_weather']['rmse_mw']:>12,.1f} MW"
              f"{r['heat_mw_per_degree']:>11.2f}{r['cool_mw_per_degree']:>11.2f}")
    d_r2 = raw["with_weather"]["r2"] - clean["with_weather"]["r2"]
    d_rmse = raw["with_weather"]["rmse_mw"] - clean["with_weather"]["rmse_mw"]
    print(f"raw minus cleaned: R2 {d_r2:+.4f} | RMSE {d_rmse:+.1f} MW | "
          f"heat slope {raw['heat_mw_per_degree'] - clean['heat_mw_per_degree']:+.2f} | "
          f"cool slope {raw['cool_mw_per_degree'] - clean['cool_mw_per_degree']:+.2f}")

    path = config.DATA / "model_results.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results["raw_vs_clean"] = {"cleaned": clean, "raw_zero_fill": raw, "extra_hours_in_raw": extra.height}
    path.write_text(json.dumps(results, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
