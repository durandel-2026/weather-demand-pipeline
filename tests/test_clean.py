"""Polars cleaning tests. Skipped automatically if polars is not installed.

The Polars logic must agree with the plain-Python oracle in rules.py.
"""
from datetime import datetime, timezone

import pytest

pl = pytest.importorskip("polars")

from wdp import rules  # noqa: E402
from wdp.clean import (  # noqa: E402
    clean_demand, clean_weather, drop_latest_file_if_year_file_present, latest_pulls,
)


def ts(h):
    return datetime(2024, 1, 1, h, tzinfo=timezone.utc)


def weather_frame():
    return pl.DataFrame(
        {
            "station_id": ["A"] * 7,
            "station_name": ["T"] * 7,
            "utc_ts": [ts(0), ts(1), ts(2), ts(3), ts(4), None, ts(0)],
            "temp_c": [1.0, None, -9999.0, 80.0, 2.0, 3.0, 1.5],  # last row duplicates ts(0)
            "temp_flag": [None] * 7,
            "source_file": ["f"] * 7,
            "received_at": ["r"] * 7,
        },
        schema_overrides={"utc_ts": pl.Datetime("us", "UTC"), "temp_flag": pl.Utf8},
    )


def test_weather_each_bad_row_gets_the_right_reason():
    clean, quar = clean_weather(weather_frame())
    reasons = dict(zip(quar["temp_c"].to_list(), quar["reject_reason"].to_list()))
    assert reasons[None] == rules.MISSING_VALUE
    assert reasons[-9999.0] == rules.SENTINEL_VALUE
    assert reasons[80.0] == rules.OUT_OF_RANGE
    assert reasons[1.5] == rules.DUPLICATE_KEY
    assert sorted(clean["temp_c"].to_list()) == [1.0, 2.0]


def test_weather_nothing_is_lost():
    df = weather_frame()
    clean, quar = clean_weather(df)
    assert clean.height + quar.height == df.height


def test_polars_matches_python_oracle():
    df = weather_frame()
    _, quar = clean_weather(df)
    flagged = {
        (r["utc_ts"], r["temp_c"]): r["reject_reason"] for r in quar.to_dicts()
    }
    for row in df.to_dicts():
        expected = rules.weather_reject_reason(row["utc_ts"], row["temp_c"], row["temp_flag"])
        if expected is not None:
            assert flagged[(row["utc_ts"], row["temp_c"])] == expected


def test_demand_rules():
    df = pl.DataFrame(
        {
            "hour_start_utc": [ts(0), ts(1), ts(2), ts(2), None],
            "ontario_demand_mw": [14000.0, 0.0, 15000.0, 15100.0, 14000.0],
            "market_demand_mw": [1.0] * 5,
            "parse_reject_reason": [None] * 5,
        },
        schema_overrides={"hour_start_utc": pl.Datetime("us", "UTC"), "parse_reject_reason": pl.Utf8},
    )
    clean, quar = clean_demand(df)
    assert clean.height == 2
    assert set(quar["reject_reason"]) == {rules.OUT_OF_RANGE, rules.DUPLICATE_KEY, rules.NULL_TIMESTAMP}


def test_demand_short_row_goes_to_quarantine_with_its_reason():
    df = pl.DataFrame(
        {
            "hour_start_utc": [ts(0), None],
            "ontario_demand_mw": [14000.0, None],
            "market_demand_mw": [1.0, None],
            "parse_reject_reason": [None, rules.SHORT_ROW],
        },
        schema_overrides={"hour_start_utc": pl.Datetime("us", "UTC"), "parse_reject_reason": pl.Utf8},
    )
    clean, quar = clean_demand(df)
    assert clean.height + quar.height == df.height  # nothing lost
    assert quar["reject_reason"].to_list() == [rules.SHORT_ROW]  # not NULL_TIMESTAMP
    assert "parse_reject_reason" not in clean.columns


def test_latest_pulls_keeps_newest_per_file_and_leaves_disk_alone(tmp_path):
    names = [
        "PUB_Demand__20261201T000000Z.csv",
        "PUB_Demand__20261203T000000Z.csv",       # newest PUB_Demand
        "PUB_Demand_2026__20261202T000000Z.csv",  # different file, only pull
    ]
    paths = []
    for n in names:
        (tmp_path / n).write_text("x")
        paths.append(tmp_path / n)
    kept = latest_pulls(paths)
    assert [p.name for p in kept] == ["PUB_Demand_2026__20261202T000000Z.csv",
                                      "PUB_Demand__20261203T000000Z.csv"]
    assert all(p.exists() for p in paths)  # raw files are never deleted


def test_latest_pulls_same_stem_in_different_folders_are_separate(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    pa, pb = a / "2024__20261201T000000Z.json", b / "2024__20261201T000000Z.json"
    pa.write_text("x"); pb.write_text("x")
    assert len(latest_pulls([pa, pb])) == 2  # two stations, same year


def _ieso_file(folder, name, year):
    """Write a minimal IESO file: two backslashes start each comment line, as in real files."""
    bs = "\\" * 2
    lines = [
        f"{bs}Hourly Demand Report,,,",
        f"{bs}Created at x,,,",
        f"{bs}For {year},,,",
        "Date,Hour,Market Demand,Ontario Demand",
    ]
    p = folder / name
    p.write_text("\n".join(lines) + "\n")
    return p


def test_pub_demand_skipped_when_same_year_file_present(tmp_path):
    latest = _ieso_file(tmp_path, "PUB_Demand__20261203T000000Z.csv", 2026)
    yearly = _ieso_file(tmp_path, "PUB_Demand_2026__20261203T000000Z.csv", 2026)
    assert drop_latest_file_if_year_file_present([latest, yearly]) == [yearly]
    assert latest.exists()  # raw file is never deleted


def test_pub_demand_kept_when_no_yearly_file_for_its_year(tmp_path):
    latest = _ieso_file(tmp_path, "PUB_Demand__20261203T000000Z.csv", 2026)
    other = _ieso_file(tmp_path, "PUB_Demand_2025__20261203T000000Z.csv", 2025)
    assert drop_latest_file_if_year_file_present([latest, other]) == [latest, other]


def test_every_input_row_is_in_clean_or_quarantine():
    clean, quar = clean_weather(weather_frame())
    assert clean.height + quar.height == weather_frame().height


def test_reconciliation_check_raises_when_a_row_goes_missing():
    from wdp.clean import check_rows_reconcile
    clean, quar = clean_weather(weather_frame())
    check_rows_reconcile("weather", weather_frame().height, clean, quar)  # fine
    with pytest.raises(RuntimeError, match="7 rows in but"):
        check_rows_reconcile("weather", 7, clean.head(clean.height - 1), quar)
    with pytest.raises(RuntimeError):
        check_rows_reconcile("weather", 7, pl.concat([clean, clean]), quar)
