from datetime import datetime, timezone

from wdp import rules

TS = datetime(2024, 1, 1, tzinfo=timezone.utc)


def test_weather_reasons_in_priority_order():
    assert rules.weather_reject_reason(None, 5.0, None) == rules.NULL_TIMESTAMP
    assert rules.weather_reject_reason(TS, None, None) == rules.MISSING_VALUE
    assert rules.weather_reject_reason(TS, -9999.0, None) == rules.SENTINEL_VALUE
    assert rules.weather_reject_reason(TS, 60.0, None) == rules.OUT_OF_RANGE
    assert rules.weather_reject_reason(TS, -60.0, None) == rules.OUT_OF_RANGE


def test_good_weather_row_passes():
    assert rules.weather_reject_reason(TS, -12.3, None) is None
    assert rules.weather_reject_reason(TS, 31.0, "E") is None  # no flags are rejected until you decide


def test_demand_reasons():
    assert rules.demand_reject_reason(None, 15000.0) == rules.NULL_TIMESTAMP
    assert rules.demand_reject_reason(TS, None) == rules.MISSING_VALUE
    assert rules.demand_reject_reason(TS, 0.0) == rules.OUT_OF_RANGE
    assert rules.demand_reject_reason(TS, 40000.0) == rules.OUT_OF_RANGE
    assert rules.demand_reject_reason(TS, 15000.0) is None
