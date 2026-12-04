"""IESO zonal demand: Ontario Demand split into the 10 IESO zones, one row per UTC hour.

Same hour-ending convention as the Ontario-wide file (fixed EST), converted with
timeutil.ieso_hour_ending_to_utc_start. Rows that cannot be read are kept with
hour_start_utc = None so the caller can count them; nothing is dropped here.
Header seen in the real 2015-2025 files: Date, Hour, Ontario Demand, 10 zones, Zone Total, Diff.
"""
import csv
from pathlib import Path

import polars as pl

from .timeutil import ieso_hour_ending_to_utc_start

ZONES = ["Northwest", "Northeast", "Ottawa", "East", "Toronto", "Essa", "Bruce", "Southwest", "Niagara", "West"]


def _num(text):
    try:
        return float(str(text).replace(",", "").strip())
    except ValueError:
        return None


def parse_zonal_csv(path: Path) -> list:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        lines = [ln for ln in fh.read().splitlines() if ln.strip()]
    idx = next((i for i, ln in enumerate(lines) if ln.lower().startswith("date") and "hour" in ln.lower()), None)
    if idx is None:
        raise ValueError(f"{path.name}: no header row with Date and Hour. First lines: {lines[:5]}")
    reader = csv.reader(lines[idx:])
    header = [h.strip() for h in next(reader)]
    need = ["Date", "Hour", "Ontario Demand", *ZONES, "Zone Total"]
    missing = [c for c in need if c not in header]
    if missing:
        raise ValueError(f"{path.name}: header lacks {missing}; saw {header}")
    col = {c: header.index(c) for c in need}
    rows = []
    for rec in reader:
        row = {"source_file": path.name, "raw_date": rec[0] if rec else None, "hour_start_utc": None}
        try:
            # The 2017 file writes dates as 2017/01/01; the other years use 2017-01-01.
            row["hour_start_utc"] = ieso_hour_ending_to_utc_start(
                rec[col["Date"]].strip().replace("/", "-"), int(rec[col["Hour"]]))
        except (ValueError, IndexError):
            pass
        row["ontario_demand_mw"] = _num(rec[col["Ontario Demand"]]) if len(rec) > col["Ontario Demand"] else None
        for z in ZONES:
            row[z.lower()] = _num(rec[col[z]]) if len(rec) > col[z] else None
        row["zone_total_mw"] = _num(rec[col["Zone Total"]]) if len(rec) > col["Zone Total"] else None
        rows.append(row)
    return rows


def load_zonal(files) -> pl.DataFrame:
    """All zonal rows from the given raw files (the caller picks the latest pull of each)."""
    rows = [r for f in files for r in parse_zonal_csv(f)]
    schema = {"source_file": pl.Utf8, "raw_date": pl.Utf8, "hour_start_utc": pl.Datetime("us", "UTC"),
              "ontario_demand_mw": pl.Float64, "zone_total_mw": pl.Float64, **{z.lower(): pl.Float64 for z in ZONES}}
    return pl.DataFrame(rows, schema=schema)
