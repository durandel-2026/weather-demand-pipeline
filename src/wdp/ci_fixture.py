"""SYNTHETIC test data for running the dbt models in CI, where the real data does not exist.

This is NOT real weather or demand. Hours, temperatures and demand come from a fixed formula (a seasonal
and daily temperature curve; demand from time of day, weekday and heating/cooling degrees), with no
randomness, so every run writes identical files. It covers every hour from 2015-01-01 05:00 UTC to
2026-01-01 04:00 UTC (every fixed-EST day of 2015-2025), for the primary station only, which is what
the dbt calendar, holiday and join tests need. The dbt build on it checks that the SQL runs and that
its tests hold on well-formed data. It says nothing about the real data or any result in the README.

Files go to data/ci_fixture/ (never data/clean) with the same columns and types as the clean files,
and station_name / source_file say SYNTHETIC.
Run: python -m wdp.ci_fixture
"""
import math
from datetime import datetime, timedelta, timezone

import polars as pl

from . import config

START = datetime(2015, 1, 1, 5, tzinfo=timezone.utc)
END = datetime(2026, 1, 1, 5, tzinfo=timezone.utc)   # exclusive
OUT = config.DATA / "ci_fixture"


def temperature_c(ts: datetime) -> float:
    """Seasonal curve (coldest mid-January) plus a daily swing (warmest mid-afternoon local)."""
    doy = ts.timetuple().tm_yday
    seasonal = 8.0 - 16.0 * math.cos(2 * math.pi * (doy - 15) / 365.25)
    daily = 4.0 * math.sin(2 * math.pi * ((ts.hour - 11) % 24) / 24)   # peaks about 17:00 UTC
    return round(seasonal + daily, 1)


def demand_mw(ts: datetime, temp: float) -> float:
    est = ts - timedelta(hours=5)
    base = 14000 + 2500 * math.sin(2 * math.pi * (est.hour - 6) / 24) - (1500 if est.weekday() >= 5 else 0)
    return round(base + 120 * max(18 - temp, 0) + 150 * max(temp - 18, 0), 1)


def build() -> tuple:
    hours = [START + timedelta(hours=i) for i in range(int((END - START).total_seconds() // 3600))]
    temps = [temperature_c(t) for t in hours]
    weather = pl.DataFrame({
        "station_id": [config.PRIMARY_STATION] * len(hours), "station_name": ["SYNTHETIC"] * len(hours),
        "temp_c": temps, "temp_flag": [None] * len(hours), "source_file": ["synthetic"] * len(hours),
        "received_at": ["synthetic"] * len(hours), "utc_ts": hours,
    }, schema={"station_id": pl.String, "station_name": pl.String, "temp_c": pl.Float64, "temp_flag": pl.String,
               "source_file": pl.String, "received_at": pl.String, "utc_ts": pl.Datetime("us", "UTC")})
    dem = [demand_mw(t, c) for t, c in zip(hours, temps)]
    demand = pl.DataFrame({
        "hour_start_utc": hours, "ontario_demand_mw": dem, "market_demand_mw": [d + 1500.0 for d in dem],
        "source_file": ["synthetic"] * len(hours), "raw_date": [None] * len(hours), "raw_hour": [None] * len(hours),
    }, schema={"hour_start_utc": pl.Datetime("us", "UTC"), "ontario_demand_mw": pl.Float64, "market_demand_mw": pl.Float64,
               "source_file": pl.String, "raw_date": pl.String, "raw_hour": pl.String})
    return weather, demand


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    weather, demand = build()
    weather.write_parquet(OUT / "weather.parquet")
    demand.write_parquet(OUT / "demand.parquet")
    print(f"wrote SYNTHETIC {weather.height:,} weather and {demand.height:,} demand hours to {OUT}")


if __name__ == "__main__":
    main()
