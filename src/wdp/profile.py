"""One count per claim. Reads the cleaned and quarantined Parquet, prints a report
and writes data/profile_report.md. Run after `make clean-data`.

Note: this profiles outputs of the cleaning step. To profile RAW values (e.g. every
distinct TEMP_FLAG value ever seen) use the quarantine tables plus the raw JSON.
"""
import polars as pl

from . import config

# ASCII markdown tables: render in the .md report and print on a Windows (cp1252) console.
pl.Config.set_tbl_formatting("ASCII_MARKDOWN")
pl.Config.set_tbl_hide_dataframe_shape(True)
pl.Config.set_tbl_rows(-1)  # a report must not elide rows with "..."
pl.Config.set_tbl_hide_column_data_types(True)  # dtype labels like "datetime[μs]" also crash cp1252


def section(title: str, df: pl.DataFrame) -> str:
    return f"\n## {title}\n\n{df}\n"


def main() -> None:
    out = ["# Profile report"]
    w = pl.read_parquet(config.CLEAN / "weather.parquet")
    wq = pl.read_parquet(config.QUARANTINE / "weather.parquet")
    d = pl.read_parquet(config.CLEAN / "demand.parquet")
    dq = pl.read_parquet(config.QUARANTINE / "demand.parquet")

    out.append(section("Weather: rows per station", w.group_by("station_id").agg(
        pl.len().alias("rows"), pl.col("utc_ts").min().alias("first"), pl.col("utc_ts").max().alias("last"))))
    out.append(section("Weather: clean rows per year", w.group_by(pl.col("utc_ts").dt.year().alias("year")).len().sort("year")))
    out.append(section("Weather: flag values (clean)", w.group_by("temp_flag").len().sort("len", descending=True)))
    out.append(section("Weather: quarantine reasons", wq.group_by("reject_reason").len().sort("len", descending=True)))
    out.append(section("Weather: flag values (quarantined)", wq.group_by("temp_flag").len().sort("len", descending=True)))

    # Gaps: hours missing between first and last timestamp, per station
    gaps = []
    for sid, g in w.group_by("station_id"):
        ts = g["utc_ts"].sort()
        expected = int((ts.max() - ts.min()).total_seconds() // 3600) + 1
        gaps.append({"station_id": sid[0], "expected_hours": expected, "present": ts.n_unique(),
                     "missing": expected - ts.n_unique()})
    out.append(section("Weather: hourly gaps", pl.DataFrame(gaps)))

    out.append(section("Demand: coverage", d.select(
        pl.len().alias("rows"), pl.col("hour_start_utc").min().alias("first"),
        pl.col("hour_start_utc").max().alias("last"),
        pl.col("ontario_demand_mw").min().alias("min_mw"), pl.col("ontario_demand_mw").max().alias("max_mw"))))
    out.append(section("Demand: quarantine reasons", dq.group_by("reject_reason").len().sort("len", descending=True)))

    text = "\n".join(out)
    (config.DATA / "profile_report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
