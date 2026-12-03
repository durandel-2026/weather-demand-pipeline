from datetime import datetime, timezone

import pytest

from wdp.ieso_parse import parse_ieso_csv

SAMPLE = """\\Hourly Ontario and Market Demands
\\Created at 2026-01-01 00:00:00
Date,Hour,Market Demand,Ontario Demand
2024-01-01,1,16000,14000
2024-01-01,2,15500,13800
2024-01-01,25,1,1
not-a-date,3,1,1
2024-01-01,4
"""


def test_parses_good_rows_and_keeps_bad_ones(tmp_path):
    p = tmp_path / "PUB_Demand.csv"
    p.write_text(SAMPLE)
    rows = parse_ieso_csv(p)
    assert len(rows) == 5  # nothing dropped at parse time
    assert rows[0]["hour_start_utc"] == datetime(2024, 1, 1, 5, tzinfo=timezone.utc)
    assert rows[0]["ontario_demand_mw"] == 14000.0
    assert rows[2]["hour_start_utc"] is None  # hour 25 is invalid
    assert rows[3]["hour_start_utc"] is None  # bad date
    assert rows[4]["parse_reject_reason"] == "SHORT_ROW"  # too few fields, kept
    assert rows[4]["raw_hour"] == "4"
    assert all(r["parse_reject_reason"] is None for r in rows[:4])


def test_unexpected_header_gives_readable_error(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("Date,Hour,Something Else\n2024-01-01,1,5\n")
    with pytest.raises(ValueError, match="unexpected header"):
        parse_ieso_csv(p)
