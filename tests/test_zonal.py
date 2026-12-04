"""Zonal demand parsing and cleaning."""
from datetime import datetime, timezone

import pytest

pl = pytest.importorskip("polars")

from wdp.clean import clean_zonal  # noqa: E402
from wdp.zonal import ZONES, parse_zonal_csv  # noqa: E402

HEADER = "Date,Hour,Ontario Demand," + ",".join(ZONES) + ",Zone Total,Diff"


def write(tmp_path, rows):
    f = tmp_path / "PUB_DemandZonal_2017__20260101T000000Z.csv"
    f.write_text("\\\\Hourly Zonal Demand Report,,\n\\\\For 2017,,\n" + HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return f


def row(date, hour, ontario, zone_value):
    return f"{date},{hour},{ontario}," + ",".join(str(zone_value) for _ in ZONES) + f",{zone_value * 10},0"


def frame(rows):
    return pl.DataFrame(rows, schema={"hour_start_utc": pl.Datetime("us", "UTC"), "ontario_demand_mw": pl.Float64,
                                      **{z.lower(): pl.Float64 for z in ZONES}})


def test_slash_dates_are_read_like_dash_dates(tmp_path):
    a = parse_zonal_csv(write(tmp_path, [row("2017/01/01", 1, 1000, 100)]))[0]
    b = parse_zonal_csv(write(tmp_path, [row("2017-01-01", 1, 1000, 100)]))[0]
    assert a["hour_start_utc"] == b["hour_start_utc"] == datetime(2017, 1, 1, 5, tzinfo=timezone.utc)  # hour 1 EST starts 00:00 EST


def test_unreadable_row_is_kept_with_null_time(tmp_path):
    rows = parse_zonal_csv(write(tmp_path, [row("not a date", 1, 1000, 100)]))
    assert len(rows) == 1 and rows[0]["hour_start_utc"] is None


def zonal_rows(sum_mw, ts=datetime(2017, 1, 1, 5, tzinfo=timezone.utc), nulls=False):
    each = sum_mw / 10
    return {"hour_start_utc": ts, "ontario_demand_mw": -1.0, **{z.lower(): (None if nulls and z == "Bruce" else each) for z in ZONES}}


def demand(mw, ts=datetime(2017, 1, 1, 5, tzinfo=timezone.utc)):
    return pl.DataFrame({"hour_start_utc": [ts], "ontario_demand_mw": [mw]}, schema={"hour_start_utc": pl.Datetime("us", "UTC"), "ontario_demand_mw": pl.Float64})


def reasons(zonal_rows_list, demand_df):
    full = pl.DataFrame(zonal_rows_list, schema={"hour_start_utc": pl.Datetime("us", "UTC"), "ontario_demand_mw": pl.Float64,
                                                  **{z.lower(): pl.Float64 for z in ZONES}}).with_columns(
        pl.lit("f").alias("source_file"), pl.lit("d").alias("raw_date"), pl.lit(0.0).alias("zone_total_mw"))
    clean, quar = clean_zonal(full, demand_df)
    return clean.height, quar["reject_reason"].to_list()


def test_zones_that_add_up_are_clean_even_with_a_wrong_own_ontario_column():
    n, q = reasons([zonal_rows(10_300)], demand(10_000.0))  # 3% off: inside the 5% allowance
    assert (n, q) == (1, [])


def test_zones_far_from_ontario_demand_are_quarantined():
    n, q = reasons([zonal_rows(11_000)], demand(10_000.0))  # 10% off
    assert (n, q) == (0, ["ZONE_SUM_MISMATCH"])


def test_missing_zone_value_and_unmatched_hour_are_quarantined_with_reasons():
    n, q = reasons([zonal_rows(10_000, nulls=True)], demand(10_000.0))
    assert q == ["MISSING_VALUE"]
    n, q = reasons([zonal_rows(10_000, ts=datetime(2017, 1, 2, 5, tzinfo=timezone.utc))], demand(10_000.0))
    assert q == ["NO_DEMAND_MATCH"]


def test_duplicate_hour_is_quarantined_once():
    n, q = reasons([zonal_rows(10_000), zonal_rows(10_000)], demand(10_000.0))
    assert (n, q) == (1, ["DUPLICATE_KEY"])
