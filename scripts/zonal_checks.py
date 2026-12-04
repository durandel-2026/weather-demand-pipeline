"""Checks on the zonal demand after `python -m wdp.clean`.

Reports the cleaned/quarantined counts, why rows were quarantined, how often the zonal file's own
Ontario Demand column disagrees with the Ontario-wide file, and each zone's share of demand in the
training years (2015-2022) from the clean rows.
Run: python scripts/zonal_checks.py
"""
import polars as pl

from wdp.zonal import ZONES

pl.Config.set_tbl_formatting("ASCII_MARKDOWN")
pl.Config.set_tbl_rows(-1)
pl.Config.set_tbl_hide_dtype_separator(True)

clean = pl.read_parquet("data/clean/zonal.parquet")
quar = pl.read_parquet("data/quarantine/zonal.parquet")
print(f"zonal hours: {clean.height:,} clean, {quar.height:,} quarantined ({100 * quar.height / (clean.height + quar.height):.2f}%)")
print(quar.group_by("reject_reason").len())
print("quarantined hours by year:")
print(quar.group_by(pl.col("hour_start_utc").dt.year().alias("year")).len().sort("year"))
both = pl.concat([clean, quar.drop("reject_reason")])
own = both.filter(pl.col("ontario_demand_mw") != pl.col("reference_mw"))
print(f"zonal file's own Ontario Demand column differs from the Ontario-wide file on {own.height} of {both.height:,} hours "
      f"(max {(own['ontario_demand_mw'] - own['reference_mw']).abs().max():,.0f} MW); the Ontario-wide file is the reference")
train = clean.filter(pl.col("hour_start_utc") < pl.datetime(2023, 1, 1, 5, time_zone="UTC"))
total = train.select(pl.sum_horizontal([pl.col(z.lower()) for z in ZONES]).sum()).item()
share = train.select([(pl.col(z.lower()).sum() / total).alias(z) for z in ZONES])
print("zone share of demand, clean training hours 2015-2022:")
print(share.transpose(include_header=True, column_names=["share"]).sort("share", descending=True).with_columns(pl.col("share").round(4)))
