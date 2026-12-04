from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from wdp.zone_stations import rank_stations


def _hours(n):
    start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    return [start + timedelta(hours=i) for i in range(n)]


def test_station_that_drives_the_zone_ranks_first_and_calendar_is_removed():
    hrs = _hours(24 * 120)
    temp_a = [(-10 + 45 * ((i * 37) % 100) / 100) for i in range(len(hrs))]   # cold to warm, irregular
    temp_b = [(-10 + 45 * ((i * 53 + 17) % 100) / 100) for i in range(len(hrs))]  # unrelated pattern
    # demand = a calendar pattern by hour of day (must be ignored) + 50 MW per heating degree of station A
    y = [1000 + 30 * (h.hour % 24) + 50 * max(18 - t, 0) for h, t in zip(hrs, temp_a)]
    zone = pl.DataFrame({"hour_start_utc": hrs, "y": y,
                         "est_dow": [h.weekday() for h in hrs], "est_hour": [h.hour for h in hrs],
                         "is_holiday": [False] * len(hrs)})
    temps = pl.concat([
        pl.DataFrame({"hour_start_utc": hrs, "station_id": "A", "temp_c": temp_a}),
        pl.DataFrame({"hour_start_utc": hrs, "station_id": "B", "temp_c": temp_b}),
    ])
    ranked = rank_stations(zone, temps, 18.0, min_hours=100)
    assert ranked["station_id"].to_list()[0] == "A"
    assert ranked["r2"][0] > 0.95 and ranked["r2"][1] < 0.2


def test_station_with_too_few_overlapping_hours_is_not_ranked():
    hrs = _hours(500)
    zone = pl.DataFrame({"hour_start_utc": hrs, "y": [1.0 * i for i in range(500)],
                         "est_dow": [0] * 500, "est_hour": [0] * 500, "is_holiday": [False] * 500})
    temps = pl.DataFrame({"hour_start_utc": hrs[:50], "station_id": "A", "temp_c": [5.0] * 50})
    assert rank_stations(zone, temps, 18.0, min_hours=100).height == 0


def test_forced_spread_replaces_only_the_anchor_pick_in_non_toronto_zones():
    from wdp.zone_stations import forced_spread_pick
    coords = {"T": (43.67, -79.40), "NEAR": (43.70, -79.60), "FAR": (45.0, -75.7)}
    ranked = ["T", "NEAR", "FAR"]
    assert forced_spread_pick(ranked, "T", "southwest", coords, anchor="T") == "FAR"   # NEAR is within 60 km
    assert forced_spread_pick(ranked, "T", "toronto", coords, anchor="T") == "T"       # Toronto keeps its own
    assert forced_spread_pick(["FAR", "T"], "FAR", "ottawa", coords, anchor="T") == "FAR"  # not an anchor pick


def test_paired_bootstrap_reports_zero_for_equal_errors_and_a_clear_gap_for_doubled_errors():
    from wdp.station_compare import paired_rmse_difference
    se = [float(i % 7 + 1) for i in range(700)]
    days = [i // 24 for i in range(700)]
    same = paired_rmse_difference(se, se, days, reps=200)
    assert same["diff_rmse_mw"] == 0 and same["ci95_low"] == 0 and same["ci95_high"] == 0
    worse = paired_rmse_difference(se, [4 * x for x in se], days, reps=200)   # RMSE exactly doubles
    assert worse["diff_rmse_mw"] > 0 and worse["ci95_low"] > 0


def test_write_seed_gives_a_and_b_rows_for_every_zone(tmp_path):
    import csv
    from wdp.zone_stations import write_seed
    assign = [{"zone": "toronto", "share": 0.6, "a_station": "T", "b_station": "T"},
              {"zone": "west", "share": 0.4, "a_station": "T", "b_station": "FAR"}]
    path = tmp_path / "seed.csv"
    write_seed(assign, path)
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [(r["assignment"], r["zone"], r["station_id"]) for r in rows] == [
        ("a", "toronto", "T"), ("a", "west", "T"), ("b", "toronto", "T"), ("b", "west", "FAR")]
    assert sum(float(r["weight"]) for r in rows if r["assignment"] == "a") == pytest.approx(1.0)
