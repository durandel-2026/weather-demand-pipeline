"""Run the whole pipeline in order, on any machine with Python (no `make` needed).

    python -m wdp.run_all --list                 show the steps
    python -m wdp.run_all                        run every step, stop at the first failure
    python -m wdp.run_all --skip-network         everything except the downloads (ingest-*, station-coverage)
    python -m wdp.run_all --from clean-data      start at a step
    python -m wdp.run_all --only analysis,crosscheck   run named steps or groups
    python -m wdp.run_all --dry-run              print the commands without running them

The steps and their order are defined once, in STEPS below. The Makefile targets call this module.
Each step is one command run from the repo root (dbt steps from dbt_project/). A step that exits
non-zero stops the run: later steps would be reading stale or missing files.
"""
import argparse
import subprocess
import sys
import time
from dataclasses import dataclass

from . import config

PY = sys.executable
ECCC_YEARS = ["--start-year", "2015", "--end-year", "2025"]
IESO_YEARS = [str(y) for y in range(2015, 2027)]
ZONAL_YEARS = [str(y) for y in range(2015, 2026)]
DBT = [PY, "-m", "dbt.cli.main", "build", "--profiles-dir", "."]
SEED = "dbt_project/seeds/zone_station_weights.csv"


@dataclass(frozen=True)
class Step:
    name: str
    cmd: tuple
    what: str
    group: str = ""
    network: bool = False
    cwd: str = ""   # relative to the repo root; "" = the root


STEPS = (
    Step("ingest-eccc", (PY, "-m", "wdp.ingest_eccc", *ECCC_YEARS),
         "pull hourly weather for all 40 stations, raw (about 4 GB)", "ingest", network=True),
    Step("ingest-ieso", (PY, "-m", "wdp.ingest_ieso", "--years", *IESO_YEARS, "--zonal-years", *ZONAL_YEARS),
         "pull Ontario-wide and zonal IESO demand, raw", "ingest", network=True),
    Step("station-coverage", (PY, "scripts/station_coverage.py"),
         "which Ontario stations are eligible (row counts from the ECCC API)", network=True),
    Step("check-stations", (PY, "-m", "wdp.check_stations"),
         "fail if config.ECCC_STATIONS differs from the station-coverage output"),
    Step("clean-data", (PY, "-m", "wdp.clean"), "raw -> typed Parquet, quarantine with reasons"),
    Step("profile", (PY, "-m", "wdp.profile"), "counts per claim: coverage, gaps, duplicates, flags"),
    Step("dbt", (*DBT,), "staging, mart, and the dbt tests (Toronto temperature)", cwd="dbt_project"),
    Step("station-quality", (PY, "scripts/station_quality.py"), "quality checks on the candidate stations"),
    Step("zone-stations", (PY, "-m", "wdp.zone_stations"), "pick a station per IESO zone (training years); writes the dbt seed"),
    # Compare with HEAD (the last commit). Without HEAD, git compares with the index, so a seed that was
    # regenerated and then staged (git add) would pass without ever being committed.
    Step("check-seed", ("git", "diff", "--exit-code", "HEAD", "--", SEED),
         "fail if the regenerated seed differs from the committed one"),
    Step("dbt-zone-a", (*DBT, "--target", "zone_a", "--vars", "{temperature_source: zone_a}"),
         "mart with the weighted zone temperature, assignment A", "dbt-zones", cwd="dbt_project"),
    Step("dbt-zone-b", (*DBT, "--target", "zone_b", "--vars", "{temperature_source: zone_b}"),
         "mart with the weighted zone temperature, assignment B", "dbt-zones", cwd="dbt_project"),
    Step("crosscheck", (PY, "-m", "wdp.crosscheck"), "Polars vs SQL daily means"),
    Step("baseline", (PY, "-m", "wdp.baseline"), "calendar baseline", "analysis"),
    Step("compare", (PY, "-m", "wdp.compare"), "baseline, + month, + weather, + week", "analysis"),
    Step("clock-compare", (PY, "-m", "wdp.clock_compare"), "fixed EST vs Toronto local calendar (rebuilds the default clock after)", "analysis"),
    Step("errors", (PY, "-m", "wdp.errors"), "errors by year, season, time of day", "analysis"),
    Step("level-shift", (PY, "-m", "wdp.level_shift"), "does re-levelling help?", "analysis"),
    Step("level-shift-oos", (PY, "-m", "wdp.level_shift_oos"), "same, with out-of-sample offsets (redo of the validation)", "analysis"),
    Step("raw-vs-clean", (PY, "-m", "wdp.raw_vs_clean"), "what does cleaning change?", "analysis"),
    Step("station-compare", (PY, "-m", "wdp.station_compare"), "Toronto-only vs weighted multi-station", "analysis"),
    Step("rolling-origin", (PY, "-m", "wdp.rolling_origin"), "does the weather gain hold when the cut moves?", "analysis"),
    Step("rolling-no-shift", (PY, "-m", "wdp.rolling_no_shift"), "same, with the level shift removed (diagnostic)", "analysis"),
    Step("rolling-intervals", (PY, "-m", "wdp.rolling_intervals"), "95% intervals on the yearly weather gains", "analysis"),
    Step("retrain-window", (PY, "-m", "wdp.retrain_window"), "retraining on all earlier years or the last 4 (exploratory)", "analysis"),
    Step("manifest", (PY, "-m", "wdp.manifest"), "record inputs (hashes), row counts and git commit for this run"),
    Step("check-readme", (PY, "-m", "wdp.check_readme"), "fail if README figures differ from the latest results"),
)


def select(steps, only=None, start=None, skip_network=False) -> list:
    """The steps to run, in pipeline order. `only` is a list of step or group names."""
    names = {s.name for s in steps} | {s.group for s in steps if s.group}
    chosen = list(steps)
    if only:
        unknown = [o for o in only if o not in names]
        if unknown:
            raise ValueError(f"unknown step or group: {', '.join(unknown)}")
        chosen = [s for s in chosen if s.name in only or s.group in only]
    if start:
        position = [i for i, s in enumerate(chosen) if s.name == start]
        if not position:
            raise ValueError(f"step {start} is not a step, or is not in the selection")
        chosen = chosen[position[0]:]
    if skip_network:
        chosen = [s for s in chosen if not s.network]
    return chosen


def run(steps, runner=subprocess.run, dry_run=False, out=print) -> int:
    """Run steps in order. Returns 0, or the exit code of the first failing step (the rest do not run)."""
    for i, s in enumerate(steps, 1):
        shown = " ".join(s.cmd)
        out(f"[{i}/{len(steps)}] {s.name}: {s.what}\n    $ {shown}" + (f"   (in {s.cwd}/)" if s.cwd else ""))
        if dry_run:
            continue
        began = time.time()
        code = runner(list(s.cmd), cwd=config.ROOT / s.cwd).returncode
        out(f"    -> exit {code} in {time.time() - began:.0f}s")
        if code != 0:
            out(f"STOPPED at '{s.name}'. Steps after it were not run.")
            return code
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="list the steps and exit")
    ap.add_argument("--only", help="comma-separated step or group names")
    ap.add_argument("--from", dest="start", help="start at this step")
    ap.add_argument("--skip-network", action="store_true", help="skip steps that download data")
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run nothing")
    args = ap.parse_args(argv)
    if args.list:
        for s in STEPS:
            print(f"{s.name:18}{'(network) ' if s.network else '          '}{s.what}")
        return 0
    try:
        steps = select(STEPS, args.only.split(",") if args.only else None, args.start, args.skip_network)
    except ValueError as e:
        print(f"error: {e}")
        return 2
    return run(steps, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
