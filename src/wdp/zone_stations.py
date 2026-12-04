"""Which weather station best tracks each IESO zone's demand? (training years only)

For each of the 10 zones and each station that passed the quality checks:
  1. take the zone's clean hourly demand and the station's hourly temperature, 2015-2022 only
     (hours before config.TEST_START_UTC; test years are never read here),
  2. turn temperature into heating and cooling degrees (base temperature from dbt_project.yml),
  3. remove the weekday x hour x holiday average from the demand and from both degree columns
     (the calendar baseline's cells, so we only measure what calendar does not already explain),
  4. regress the demand left over on the two degree columns and keep the R-squared.
The station with the highest R-squared is the zone's station. Written to data/zone_station_ranking.csv.

Rule fixed before running: highest R-squared wins. Stability is reported, not used to choose:
the same ranking on 2015-2018 and on 2019-2022 separately, to show whether the pick depends on the years.

Two assignments are produced, both fixed before running and both from training years only:
  A  (data-driven): each zone's highest R-squared station.
  B  (forced spread): the same, except that a zone other than Toronto whose A pick is Toronto City
     takes its best station more than FAR_FROM_TORONTO_KM from Toronto City. This tests whether the
     many Toronto City picks in A are real or a quirk of the ranking. Written to
     data/zone_station_assignment.csv with the zone's share of 2015-2022 demand (the weights).
It also writes the dbt seed dbt_project/seeds/zone_station_weights.csv from the same assignment, so the
seed is generated and not copied by hand (`make check-seed` fails if the regenerated seed differs from the
committed one, i.e. the picks changed and the change must be reviewed and committed).
Run: python -m wdp.zone_stations     (after `python -m wdp.clean` and `dbt build`)
"""
import csv
import math

import polars as pl
import yaml

from . import config
from .modeling import load_mart
from .zonal import ZONES

KEYS = ["est_dow", "est_hour", "is_holiday"]
FAR_FROM_TORONTO_KM = 60.0  # B: Toronto Intl, Oshawa and similar sit inside this; set before looking at B
MIN_HOURS = 20_000  # a station needs at least this many overlapping training hours with a zone to be ranked


def km_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a = (math.sin(math.radians(lat2 - lat1) / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def forced_spread_pick(ranked_ids: list, a_pick: str, zone: str, coords: dict, anchor: str = config.PRIMARY_STATION) -> str:
    """Assignment B for one zone: keep A, unless the zone is not Toronto and A is the anchor station;
    then the best-ranked station farther than FAR_FROM_TORONTO_KM from it."""
    if zone == "toronto" or a_pick != anchor:
        return a_pick
    return next(sid for sid in ranked_ids if km_between(*coords[sid], *coords[anchor]) > FAR_FROM_TORONTO_KM)


def write_seed(assign: list, path) -> None:
    """The dbt seed: one row per assignment (a, b) and zone, with the station and the zone's weight."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["assignment", "zone", "station_id", "weight"])
        for a in ("a", "b"):
            for r in assign:
                w.writerow([a, r["zone"], r[f"{a}_station"], r["share"]])


def base_temp_c() -> float:
    cfg = yaml.safe_load((config.ROOT / "dbt_project" / "dbt_project.yml").read_text())
    return float(cfg["vars"]["base_temp_c"])


def passing_stations() -> list:
    with open(config.DATA / "station_quality.csv", encoding="utf-8") as f:
        return [r["climate_id"] for r in csv.DictReader(f) if r["passes"] == "True"]


def _demean(df: pl.DataFrame, cols: list) -> pl.DataFrame:
    """Subtract each column's average within its weekday x hour x holiday cell (cells from these rows)."""
    return df.with_columns([(pl.col(c) - pl.col(c).mean().over(KEYS)).alias(c) for c in cols])


def r_squared(df: pl.DataFrame) -> float:
    """R-squared of y on hdd and cdd, all already centred (cell averages removed), from the
    2x2 normal equations: R2 = (b . Sxy) / Syy with b = Sxx^-1 Sxy. No numpy needed."""
    s = df.select(
        (pl.col("hdd") ** 2).sum().alias("hh"), (pl.col("hdd") * pl.col("cdd")).sum().alias("hc"),
        (pl.col("cdd") ** 2).sum().alias("cc"), (pl.col("hdd") * pl.col("y")).sum().alias("hy"),
        (pl.col("cdd") * pl.col("y")).sum().alias("cy"), (pl.col("y") ** 2).sum().alias("yy")).row(0)
    hh, hc, cc, hy, cy, yy = s
    det = hh * cc - hc * hc
    if det <= 0:
        return 0.0  # no variation in the degree columns
    bh, bc = (cc * hy - hc * cy) / det, (hh * cy - hc * hy) / det
    return (bh * hy + bc * cy) / yy


def rank_stations(zone_df: pl.DataFrame, temps: pl.DataFrame, base_c: float, min_hours: int = MIN_HOURS) -> pl.DataFrame:
    """zone_df: hour_start_utc, KEYS, `y`. temps: hour_start_utc, station_id, temp_c.
    Returns one row per station: station_id, hours, r2 (best first)."""
    out = []
    for sid, t in temps.group_by("station_id"):
        j = zone_df.join(t.select("hour_start_utc", "temp_c"), on="hour_start_utc", how="inner")
        if j.height < min_hours:
            continue
        j = j.with_columns(
            (base_c - pl.col("temp_c")).clip(lower_bound=0).alias("hdd"),
            (pl.col("temp_c") - base_c).clip(lower_bound=0).alias("cdd"),
        )
        j = _demean(j, ["y", "hdd", "cdd"])
        out.append({"station_id": sid[0], "hours": j.height,
                    "r2": r_squared(j)})
    return pl.DataFrame(out, schema={"station_id": pl.String, "hours": pl.Int64, "r2": pl.Float64}).sort("r2", descending=True)


def main() -> None:
    pl.Config.set_tbl_formatting("ASCII_MARKDOWN")
    pl.Config.set_tbl_rows(-1)
    base_c = base_temp_c()
    keep = passing_stations()
    with open(config.DATA / "station_coverage.csv", encoding="utf-8") as f:
        names = {r["climate_id"]: r for r in csv.DictReader(f)}

    cal = load_mart().select("hour_start_utc", *KEYS)
    cut = config.TEST_START_UTC
    cal = cal.filter(pl.col("hour_start_utc") < cut)
    zonal = pl.read_parquet(config.CLEAN / "zonal.parquet").filter(pl.col("hour_start_utc") < cut)
    weather = (pl.read_parquet(config.CLEAN / "weather.parquet")
               .filter(pl.col("station_id").is_in(keep) & (pl.col("utc_ts") < cut))
               .with_columns(pl.col("utc_ts").dt.truncate("1h").alias("hour_start_utc"))
               .group_by("hour_start_utc", "station_id").agg(pl.col("temp_c").mean()))
    print(f"base temperature {base_c} C | {len(keep)} stations | {zonal.height:,} clean zonal training hours "
          f"(all before {cut:%Y-%m-%d %H:%M} UTC)")

    halves = {"2015-2018": pl.col("hour_start_utc") < pl.datetime(2019, 1, 1, 5, time_zone="UTC"),
              "2019-2022": pl.col("hour_start_utc") >= pl.datetime(2019, 1, 1, 5, time_zone="UTC")}
    coords = {k: (float(v["lat"]), float(v["lon"])) for k, v in names.items()}
    total = float(sum(zonal[z.lower()].sum() for z in ZONES))
    rows, assign = [], []
    for zone in (z.lower() for z in ZONES):
        z = zonal.select("hour_start_utc", pl.col(zone).alias("y")).drop_nulls().join(cal, on="hour_start_utc")
        full = rank_stations(z, weather, base_c)
        pick = {name: rank_stations(z.filter(f), weather.filter(f), base_c)["station_id"][0] for name, f in halves.items()}
        a_pick = full["station_id"][0]
        b_pick = forced_spread_pick(full["station_id"].to_list(), a_pick, zone, coords)
        r2 = dict(zip(full["station_id"], full["r2"]))
        assign.append({"zone": zone, "share": round(float(zonal[zone].sum()) / total, 4),
                       "a_station": a_pick, "a_name": names[a_pick]["name"], "a_r2": round(r2[a_pick], 4),
                       "b_station": b_pick, "b_name": names[b_pick]["name"], "b_r2": round(r2[b_pick], 4),
                       "b_km_from_toronto_city": round(km_between(*coords[b_pick], *coords[config.PRIMARY_STATION]))})
        for rank, r in enumerate(full.head(5).iter_rows(named=True), 1):
            s = names[r["station_id"]]
            rows.append({"zone": zone, "rank": rank, "climate_id": r["station_id"], "name": s["name"],
                         "lat": s["lat"], "lon": s["lon"], "hours": r["hours"], "r2": round(r["r2"], 4),
                         "pick_2015_2018": pick["2015-2018"], "pick_2019_2022": pick["2019-2022"]})
    with open(config.DATA / "zone_station_ranking.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(config.DATA / "zone_station_assignment.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(assign[0]))
        w.writeheader()
        w.writerows(assign)
    write_seed(assign, config.ROOT / "dbt_project" / "seeds" / "zone_station_weights.csv")
    print(pl.DataFrame(assign))
    print("wrote data/zone_station_ranking.csv, data/zone_station_assignment.csv and dbt_project/seeds/zone_station_weights.csv")


if __name__ == "__main__":
    main()
