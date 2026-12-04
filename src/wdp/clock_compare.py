"""Does the calendar clock matter? Fixed EST (UTC-5 all year) vs Toronto local time.

Builds the dbt mart once per clock (var calendar_clock), scores the same four models on the
same test hours, prints both, and ALWAYS rebuilds the default clock (fixed_est) at the end so
the warehouse is left as the committed project defines it.
Run: python -m wdp.clock_compare      (after `python -m wdp.clean`)
"""
import json
import subprocess
import sys

from . import config
from .compare import score_all_models
from .modeling import load_mart

CLOCKS = ("fixed_est", "toronto")
DBT_DIR = config.ROOT / "dbt_project"


def build_mart(clock: str) -> None:
    cmd = [sys.executable, "-m", "dbt.cli.main", "build", "--profiles-dir", ".",
           "--vars", f"{{calendar_clock: {clock}}}"]
    out = subprocess.run(cmd, cwd=DBT_DIR, capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"dbt build failed for clock {clock}:\n{out.stdout[-2000:]}")


def main() -> None:
    results = {}
    try:
        for clock in CLOCKS:
            build_mart(clock)
            mart = load_mart()
            results[clock] = {"mart_rows": mart.height, **score_all_models(mart)}
    finally:
        build_mart("fixed_est")  # leave the warehouse on the default clock

    rows = {r["mart_rows"] for r in results.values()}
    if len(rows) != 1:
        raise SystemExit(f"mart row counts differ between clocks: {rows}")
    print(f"mart rows: {rows.pop():,} for both clocks | test hours: {results['fixed_est']['test_rows']:,}")
    print(f"{'model':22}{'clock':>11}{'RMSE MW':>10}{'MAE MW':>9}{'R2':>8}")
    for key, name in (("base", "calendar baseline"), ("season", "baseline + month"),
                      ("weather", "baseline + weather"), ("season_weather", "base+month+weather")):
        for clock in CLOCKS:
            m = results[clock][key]
            print(f"{name:22}{clock:>11}{m['rmse_mw']:>10,.0f}{m['mae_mw']:>9,.0f}{m['r2']:>8.4f}")

    path = config.DATA / "model_results.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    saved["calendar_clock_comparison"] = results
    path.write_text(json.dumps(saved, indent=2))
    print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
