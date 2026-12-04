"""Record what a run used and produced, so a result can be traced back to its inputs.

Writes data/run_manifest.json next to model_results.json:
  - when, the git commit (and whether files were changed since that commit), Python and package versions
  - every raw file the cleaning step reads (the newest pull of each; same selection as clean.py),
    with its size and SHA-256, so a later run can tell whether the inputs changed
  - rows per stage: clean and quarantine files, and the hours in each dbt mart
  - the train/test cut, and the SHA-256 of the seed and of model_results.json
Run it last: python -m wdp.manifest   (the runner does: step `manifest`)
"""
import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

import duckdb
import polars as pl

from . import config
from .clean import drop_latest_file_if_year_file_present, latest_pulls

PACKAGES = ["polars", "duckdb", "dbt-core", "dbt-duckdb", "pyyaml", "requests"]
WAREHOUSES = ["warehouse.duckdb", "warehouse_zone_a.duckdb", "warehouse_zone_b.duckdb", "warehouse_raw.duckdb"]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def describe_files(paths, root: Path) -> list:
    """One record per file: path relative to `root`, size in bytes, SHA-256."""
    return [{"file": p.relative_to(root).as_posix(), "bytes": p.stat().st_size, "sha256": sha256_of(p)}
            for p in sorted(paths)]


def parquet_rows(path: Path):
    return pl.scan_parquet(path).select(pl.len()).collect().item() if path.exists() else None


def mart_hours(warehouse: Path):
    if not warehouse.exists():
        return None
    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        return con.execute("select count(*) from hourly_demand_weather").fetchone()[0]
    finally:
        con.close()


def git_info() -> dict:
    def git(*args):
        return subprocess.run(["git", *args], cwd=config.ROOT, capture_output=True, text=True).stdout.strip()
    return {"commit": git("rev-parse", "HEAD"), "changed_files": git("status", "--porcelain").splitlines()}


def versions() -> dict:
    out = {"python": platform.python_version()}
    for name in PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def raw_inputs() -> dict:
    """The raw files the cleaning step reads, chosen exactly as clean.py chooses them."""
    eccc = latest_pulls(sorted((config.RAW / "eccc").rglob("*.json")))
    ieso = drop_latest_file_if_year_file_present(latest_pulls(sorted((config.RAW / "ieso").glob("*.csv"))))
    zonal = latest_pulls(sorted((config.RAW / "ieso_zonal").glob("PUB_DemandZonal_*.csv")))
    return {name: describe_files(paths, config.RAW) for name, paths in
            (("eccc", eccc), ("ieso", ieso), ("ieso_zonal", zonal))}


def build() -> dict:
    d = config.DATA
    seed = config.ROOT / "dbt_project" / "seeds" / "zone_station_weights.csv"
    results = d / "model_results.json"
    return {
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git": git_info(),
        "versions": versions(),
        "split": {"train_before_utc": f"{config.TEST_START_UTC:%Y-%m-%d %H:%M}"},
        "raw_inputs": raw_inputs(),
        "rows": {
            "clean": {n: parquet_rows(config.CLEAN / f"{n}.parquet") for n in ("weather", "demand", "zonal")},
            "quarantine": {n: parquet_rows(config.QUARANTINE / f"{n}.parquet") for n in ("weather", "demand", "zonal")},
            "mart_hours": {w: mart_hours(d / w) for w in WAREHOUSES},
        },
        "sha256": {"zone_station_weights.csv": sha256_of(seed) if seed.exists() else None,
                   "model_results.json": sha256_of(results) if results.exists() else None},
    }


def main() -> None:
    manifest = build()
    path = config.DATA / "run_manifest.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    n = sum(len(v) for v in manifest["raw_inputs"].values())
    print(f"wrote {path.name}: commit {manifest['git']['commit'][:7]}, {n} raw files hashed, "
          f"{len(manifest['git']['changed_files'])} changed file(s) in the working tree")


if __name__ == "__main__":
    main()
