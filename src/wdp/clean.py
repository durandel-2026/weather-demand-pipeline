"""Raw files -> typed Parquet, with quarantine. Nothing is silently dropped.

Outputs (data/clean and data/quarantine):
    weather.parquet, demand.parquet               rows that passed every rule
    weather.parquet, demand.parquet (quarantine)  rows that failed, with reject_reason

Run: python -m wdp.clean
"""
import json
import re

import polars as pl

from . import config, rules
from .ieso_parse import parse_ieso_csv
from .zonal import ZONES, load_zonal

# ASCII tables: the default box-drawing characters crash on a Windows (cp1252) console.
pl.Config.set_tbl_formatting("ASCII_MARKDOWN")


def latest_pulls(paths) -> list:
    """Keep only the newest pull of each raw file; never touches the files themselves.

    Raw names are '<stem>__<received_at>.<ext>' (received_at like 20261203T024513Z,
    which sorts correctly as text). Re-pulling the same file gives the same rows
    again, which would otherwise all be quarantined as DUPLICATE_KEY. Older pulls stay
    on disk for revision checks; they are just not cleaned.
    """
    latest = {}
    for p in paths:
        stem, _, received_at = p.stem.rpartition("__")
        key = (p.parent, stem)
        if key not in latest or received_at > latest[key][0]:
            latest[key] = (received_at, p)
    keep = sorted(p for _, p in latest.values())
    skipped = sorted(set(paths) - set(keep))
    if skipped:
        print(f"using latest pull only; skipping {len(skipped)} older pull(s): "
              + ", ".join(p.name for p in skipped))
    return keep


def drop_latest_file_if_year_file_present(paths) -> list:
    """Skip PUB_Demand.csv when the yearly file for the same year is also present.

    PUB_Demand.csv is IESO's "current year" file and is byte-identical to
    PUB_Demand_<year>.csv, so cleaning both quarantines a full extra copy as
    DUPLICATE_KEY. The year comes from the file's own "For <year>" comment line (the
    third line), so nothing is guessed. If the yearly file is absent, PUB_Demand.csv is
    kept. Raw files are never touched. Decision recorded in README.md ("Decisions").
    """
    have_year_file = {p.name.split("__")[0] for p in paths}
    keep, skipped = [], []
    for p in paths:
        if p.name.split("__")[0] == "PUB_Demand":
            m = re.search(r"^\\+For (\d{4})", p.read_text(encoding="utf-8-sig"), re.MULTILINE)
            if m and f"PUB_Demand_{m.group(1)}" in have_year_file:
                skipped.append(p)
                continue
        keep.append(p)
    if skipped:
        print("skipping " + ", ".join(p.name for p in skipped)
              + ": same year is in the yearly file")
    return keep


ECCC_RAW_SCHEMA = {
    "station_id": pl.Utf8,
    "station_name": pl.Utf8,
    "utc_raw": pl.Utf8,
    "temp_c": pl.Float64,
    "temp_flag": pl.Utf8,
    "source_file": pl.Utf8,
    "received_at": pl.Utf8,
}


def eccc_to_frame(paths) -> pl.DataFrame:
    rows = []
    for p in paths:
        doc = json.loads(p.read_text())
        for feat in doc.get("features", []):
            props = feat.get("properties", {})
            rows.append({
                "station_id": props.get("CLIMATE_IDENTIFIER"),
                "station_name": props.get("STATION_NAME"),
                "utc_raw": props.get("UTC_DATE"),
                "temp_c": props.get("TEMP"),
                "temp_flag": props.get("TEMP_FLAG"),
                "source_file": p.name,
                "received_at": doc.get("_received_at"),
            })
    if not rows:
        raise SystemExit("No ECCC rows found. Run `make ingest` first.")
    # Explicit schema: TEMP_FLAG is null in almost every row, so inference from the
    # first rows picks type Null and then fails on the rare "M". TEMP mixes ints and floats.
    df = pl.DataFrame(rows, schema=ECCC_RAW_SCHEMA)
    return df.with_columns(
        pl.col("utc_raw").cast(pl.Utf8).str.replace("T", " ").str.slice(0, 19)
        .str.to_datetime("%Y-%m-%d %H:%M:%S", time_zone="UTC", strict=False).alias("utc_ts")
    ).drop("utc_raw")


def _flag_duplicates(df: pl.DataFrame, keys: list) -> pl.DataFrame:
    """Among rows that passed every other rule, mark 2nd+ occurrences of a key."""
    valid = df.filter(pl.col("reject_reason").is_null())
    dups = (
        valid.with_columns(_rk=pl.col("_i").rank("ordinal").over(keys))
        .filter(pl.col("_rk") > 1)
        .select("_i")
        .with_columns(_dup=pl.lit(True))
    )
    return (
        df.join(dups, on="_i", how="left")
        .with_columns(
            pl.when(pl.col("_dup").fill_null(False))
            .then(pl.lit(rules.DUPLICATE_KEY))
            .otherwise(pl.col("reject_reason"))
            .alias("reject_reason")
        )
        .drop("_dup")
    )


def check_rows_reconcile(name: str, rows_in: int, clean: pl.DataFrame, quarantine: pl.DataFrame) -> None:
    """Every input row must end up in exactly one of clean or quarantine. A mismatch means a row was
    lost or duplicated (for example by a join), so stop instead of writing files that look fine."""
    if clean.height + quarantine.height != rows_in:
        raise RuntimeError(f"{name}: {rows_in:,} rows in but {clean.height:,} clean + "
                           f"{quarantine.height:,} quarantined = {clean.height + quarantine.height:,}")


def clean_weather(df: pl.DataFrame):
    rows_in = df.height
    t = pl.col("temp_c")
    reason = (
        pl.when(pl.col("utc_ts").is_null()).then(pl.lit(rules.NULL_TIMESTAMP))
        .when(t.is_null()).then(pl.lit(rules.MISSING_VALUE))
        .when(t.is_in(list(rules.SENTINELS))).then(pl.lit(rules.SENTINEL_VALUE))
        .when((t < rules.TEMP_MIN_C) | (t > rules.TEMP_MAX_C)).then(pl.lit(rules.OUT_OF_RANGE))
    )
    if rules.BAD_FLAGS:
        reason = reason.when(pl.col("temp_flag").is_in(list(rules.BAD_FLAGS))).then(pl.lit(rules.FLAGGED))
    df = df.with_row_index("_i").with_columns(reason.otherwise(None).cast(pl.Utf8).alias("reject_reason"))
    df = _flag_duplicates(df, ["station_id", "utc_ts"])
    clean = df.filter(pl.col("reject_reason").is_null()).drop("_i", "reject_reason")
    quarantine = df.filter(pl.col("reject_reason").is_not_null()).drop("_i")
    check_rows_reconcile("weather", rows_in, clean, quarantine)
    return clean, quarantine


def clean_demand(df: pl.DataFrame):
    rows_in = df.height
    d = pl.col("ontario_demand_mw")
    reason = (
        # A reason set by the parser (e.g. SHORT_ROW) wins: it is the most specific.
        pl.when(pl.col("parse_reject_reason").is_not_null()).then(pl.col("parse_reject_reason"))
        .when(pl.col("hour_start_utc").is_null()).then(pl.lit(rules.NULL_TIMESTAMP))
        .when(d.is_null()).then(pl.lit(rules.MISSING_VALUE))
        .when((d < rules.DEMAND_MIN_MW) | (d > rules.DEMAND_MAX_MW)).then(pl.lit(rules.OUT_OF_RANGE))
        .otherwise(None)
        .cast(pl.Utf8)
        .alias("reject_reason")
    )
    df = df.with_row_index("_i").with_columns(reason).drop("parse_reject_reason")
    df = _flag_duplicates(df, ["hour_start_utc"])
    clean = df.filter(pl.col("reject_reason").is_null()).drop("_i", "reject_reason")
    quarantine = df.filter(pl.col("reject_reason").is_not_null()).drop("_i")
    check_rows_reconcile("demand", rows_in, clean, quarantine)
    return clean, quarantine


def clean_zonal(zonal: pl.DataFrame, demand: pl.DataFrame):
    """Zonal rows -> (clean, quarantine). `demand` is the CLEAN Ontario-wide demand (hour_start_utc,
    ontario_demand_mw); it is the reference the zones must add up to, because the zonal files' own
    Ontario Demand column disagrees with it on 22 hours."""
    rows_in = zonal.height
    zones = [z.lower() for z in ZONES]
    ref = demand.select("hour_start_utc", pl.col("ontario_demand_mw").alias("reference_mw"))
    df = zonal.join(ref, on="hour_start_utc", how="left").with_columns(
        pl.sum_horizontal([pl.col(z) for z in zones]).alias("zone_sum_mw"))
    gap = (pl.col("zone_sum_mw") - pl.col("reference_mw")).abs() / pl.col("reference_mw")
    reason = (
        pl.when(pl.col("hour_start_utc").is_null()).then(pl.lit(rules.NULL_TIMESTAMP))
        .when(pl.any_horizontal([pl.col(z).is_null() for z in zones])).then(pl.lit(rules.MISSING_VALUE))
        .when(pl.col("reference_mw").is_null()).then(pl.lit(rules.NO_DEMAND_MATCH))
        .when(gap > rules.ZONAL_MAX_GAP_SHARE).then(pl.lit(rules.ZONE_SUM_MISMATCH))
    )
    df = df.with_row_index("_i").with_columns(reason.otherwise(None).cast(pl.Utf8).alias("reject_reason"))
    df = _flag_duplicates(df, ["hour_start_utc"])
    clean = df.filter(pl.col("reject_reason").is_null()).drop("_i", "reject_reason")
    quarantine = df.filter(pl.col("reject_reason").is_not_null()).drop("_i")
    check_rows_reconcile("zonal", rows_in, clean, quarantine)
    return clean, quarantine


DEMAND_RAW_SCHEMA = {
    "hour_start_utc": pl.Datetime("us", "UTC"),
    "ontario_demand_mw": pl.Float64,
    "market_demand_mw": pl.Float64,
    "source_file": pl.Utf8,
    "raw_date": pl.Utf8,
    "raw_hour": pl.Utf8,
    "parse_reject_reason": pl.Utf8,  # almost always null, so it must not be inferred
}


def main() -> None:
    config.CLEAN.mkdir(parents=True, exist_ok=True)
    config.QUARANTINE.mkdir(parents=True, exist_ok=True)

    eccc_files = latest_pulls(sorted((config.RAW / "eccc").rglob("*.json")))
    w_clean, w_quar = clean_weather(eccc_to_frame(eccc_files))
    w_clean.write_parquet(config.CLEAN / "weather.parquet")
    w_quar.write_parquet(config.QUARANTINE / "weather.parquet")
    print(f"weather: {w_clean.height:,} clean, {w_quar.height:,} quarantined")
    if w_quar.height:
        print(w_quar.group_by("reject_reason").len().sort("len", descending=True))

    rows = []
    ieso_files = drop_latest_file_if_year_file_present(
        latest_pulls(sorted((config.RAW / "ieso").glob("*.csv"))))
    for p in ieso_files:
        rows.extend(parse_ieso_csv(p))
    if not rows:
        raise SystemExit("No IESO rows found. Run `make ingest` first.")
    demand = pl.DataFrame(rows, schema=DEMAND_RAW_SCHEMA)
    d_clean, d_quar = clean_demand(demand)
    d_clean.write_parquet(config.CLEAN / "demand.parquet")
    d_quar.write_parquet(config.QUARANTINE / "demand.parquet")
    print(f"demand: {d_clean.height:,} clean, {d_quar.height:,} quarantined")
    if d_quar.height:
        print(d_quar.group_by("reject_reason").len().sort("len", descending=True))

    zonal_files = latest_pulls(sorted((config.RAW / "ieso_zonal").glob("PUB_DemandZonal_*.csv")))
    if zonal_files:  # optional: only needed for the weather-station choice
        z_clean, z_quar = clean_zonal(load_zonal(zonal_files), d_clean)
        z_clean.write_parquet(config.CLEAN / "zonal.parquet")
        z_quar.write_parquet(config.QUARANTINE / "zonal.parquet")
        print(f"zonal demand: {z_clean.height:,} clean, {z_quar.height:,} quarantined")
        if z_quar.height:
            print(z_quar.group_by("reject_reason").len().sort("len", descending=True))


if __name__ == "__main__":
    main()
