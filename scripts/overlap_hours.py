"""Check how many UTC hours clean weather and clean demand share, and the
hour-of-day demand shape (a sanity check on IESO's hour-ending labels).

Reads data/clean/*.parquet, so run it after `python -m wdp.clean`.
Run: python scripts/overlap_hours.py   (with the package installed, or PYTHONPATH=src)
"""
import polars as pl
from wdp import config
pl.Config.set_tbl_formatting("ASCII_MARKDOWN"); pl.Config.set_tbl_hide_column_data_types(True)
pl.Config.set_tbl_hide_dataframe_shape(True); pl.Config.set_tbl_rows(-1)

w = pl.read_parquet(config.CLEAN / "weather.parquet").filter(pl.col("station_id") == config.PRIMARY_STATION)
d = pl.read_parquet(config.CLEAN / "demand.parquet")
print("weather ts not on the hour:", w.filter(pl.col("utc_ts").dt.minute() != 0).height)
j = w.join(d, left_on="utc_ts", right_on="hour_start_utc", how="inner")
lo, hi = d["hour_start_utc"].min(), w["utc_ts"].max()
expected = int((hi - lo).total_seconds() // 3600) + 1
print(f"weather hours {w.height:,} | demand hours {d.height:,} | joined hours {j.height:,}")
print(f"common span {lo} .. {hi}: {expected:,} hours possible, {expected - j.height} missing from one side or both")
print("demand hours in span with no clean weather:", d.filter(pl.col("hour_start_utc").is_between(lo, hi)).height - j.height)
print("weather hours in span with no demand:", w.filter(pl.col("utc_ts").is_between(lo, hi)).height - j.height)

# Hour-of-day profile using IESO's own hour-ending label (no time conversion involved)
d = d.with_columns(he=pl.col("raw_hour").cast(pl.Int32), month=pl.col("hour_start_utc").dt.month())
def profile(df, label):
    p = df.group_by("he").agg(pl.col("ontario_demand_mw").mean().round(0).alias("mean_mw")).sort("he")
    lo_r, hi_r = p.sort("mean_mw").row(0), p.sort("mean_mw").row(-1)
    print(f"{label:>22}: lowest HE{lo_r[0]} ({lo_r[1]:,.0f} MW), highest HE{hi_r[0]} ({hi_r[1]:,.0f} MW)")
    return p
allp = profile(d, "all 2015-2026")
profile(d.filter(pl.col("month").is_in([12, 1, 2])), "winter Dec-Feb")
profile(d.filter(pl.col("month").is_in([6, 7, 8])), "summer Jun-Aug")
print(allp.with_columns(est_window=pl.format("{}:00-{}:00 EST", pl.col("he") - 1, pl.col("he"))))
