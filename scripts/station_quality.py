"""Quality checks on the candidate weather stations, after `python -m wdp.clean`.

Per station (2015-2025): how many hours have a usable temperature (coverage, worst year),
the temperature range, the longest run of identical readings (stuck sensor), and how closely
it tracks its 3 nearest candidate stations (share of hours more than 10 C away from their mean).
Uses no demand data. Writes data/station_quality.csv.
Run: python scripts/station_quality.py
"""
import calendar
import csv
import math

import polars as pl

pl.Config.set_tbl_formatting("ASCII_MARKDOWN")
pl.Config.set_tbl_rows(-1)
pl.Config.set_tbl_hide_dtype_separator(True)

YEARS = range(2015, 2026)
MIN_COVERAGE = 0.97       # same bar as the row-count check, now on usable temperatures
MAX_FAR_SHARE = 0.01      # at most 1% of hours more than FAR_C from the 3 nearest stations' mean
FAR_C = 10.0
MAX_RUN_HOURS = 72        # a longer run of the exact same reading is treated as a stuck sensor


def main() -> None:
    clean = pl.read_parquet("data/clean/weather.parquet").with_columns(
        pl.col("utc_ts").dt.truncate("1h").alias("hour"))
    quarantine = pl.read_parquet("data/quarantine/weather.parquet")
    with open("data/station_coverage.csv", encoding="utf-8") as f:
        coords = {r["climate_id"]: (float(r["lat"]), float(r["lon"]), r["name"]) for r in csv.DictReader(f)}
    stations = sorted(clean["station_id"].unique().to_list())

    wide = clean.group_by("hour", "station_id").agg(pl.col("temp_c").mean()).pivot(
        on="station_id", index="hour", values="temp_c").sort("hour")
    rows = []
    for sid in stations:
        lat, lon, name = coords[sid]
        near = sorted((o for o in stations if o != sid),
                      key=lambda o: math.hypot(coords[o][0] - lat, (coords[o][1] - lon) * math.cos(math.radians(lat))))[:3]
        s = clean.filter(pl.col("station_id") == sid)
        per_year = s.group_by((pl.col("hour") - pl.duration(hours=5)).dt.year().alias("y")).agg(pl.col("hour").n_unique().alias("h"))
        cov = {r["y"]: r["h"] / (8784 if calendar.isleap(r["y"]) else 8760) for r in per_year.iter_rows(named=True)}
        # Years are fixed-EST years (UTC minus 5 h), the same clock the rest of the project uses; with UTC years
        # the first 5 hours of each year would be counted in the previous year.
        worst = min(cov.get(y, 0.0) for y in YEARS)
        diff = wide.select((pl.col(sid) - pl.mean_horizontal([pl.col(o) for o in near])).alias("d")).drop_nulls()["d"]
        far = float((diff.abs() > FAR_C).mean())
        temps = s.sort("hour")["temp_c"]
        run_id = (temps != temps.shift(1)).fill_null(True).cum_sum()
        longest = int(pl.DataFrame({"r": run_id}).group_by("r").len()["len"].max())
        rows.append({
            "climate_id": sid, "name": name, "worst_year_coverage": round(worst, 4),
            "min_c": float(temps.min()), "max_c": float(temps.max()),
            "longest_identical_run_h": longest, "far_share_vs_3_nearest": round(far, 4),
            "quarantined_rows": quarantine.filter(pl.col("station_id") == sid).height,
            "near": ",".join(near),
            "passes": worst >= MIN_COVERAGE and far <= MAX_FAR_SHARE and longest <= MAX_RUN_HOURS,
        })
    with open("data/station_quality.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(pl.DataFrame(rows).drop("near").with_columns(pl.col("name").str.slice(0, 22)))
    bad = [r for r in rows if not r["passes"]]
    print(f"{len(rows) - len(bad)} of {len(rows)} stations pass; failing: {[(r['climate_id'], r['name']) for r in bad]}")


if __name__ == "__main__":
    main()
