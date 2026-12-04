"""Validation rules and reject reasons. One source of truth.

Thresholds are deliberately wide: they catch broken values, not unusual weather.
BAD_FLAGS is empty on purpose: ECCC flag meanings are not documented on the pages
I checked. Run `make profile`, look at which flag values occur, then decide.
"""

# Reject reasons (stable strings; they end up in the quarantine table)
NULL_TIMESTAMP = "NULL_TIMESTAMP"
MISSING_VALUE = "MISSING_VALUE"
SENTINEL_VALUE = "SENTINEL_VALUE"
OUT_OF_RANGE = "OUT_OF_RANGE"
FLAGGED = "FLAGGED"
DUPLICATE_KEY = "DUPLICATE_KEY"
ZONE_SUM_MISMATCH = "ZONE_SUM_MISMATCH"  # the 10 zones do not add up to Ontario Demand (zonal data)
NO_DEMAND_MATCH = "NO_DEMAND_MATCH"  # zonal hour has no Ontario-wide demand row to check it against
SHORT_ROW = "SHORT_ROW"  # CSV row with fewer fields than the header needs (set by ieso_parse)

SENTINELS = (-9999.0, -999.9, -99.9, 9999.0)

TEMP_MIN_C, TEMP_MAX_C = -50.0, 45.0
DEMAND_MIN_MW, DEMAND_MAX_MW = 5_000.0, 30_000.0  # all-time peak is ~27,000 MW

# Zonal demand: how far the sum of the 10 zones may be from Ontario Demand, as a share of it.
# The sums normally sit within about 0.5% (IESO's own Zone Total differs from Ontario Demand by that
# much on average); 5% separates the 166 clearly off hours (0.17% of all hours) from ordinary ones.
ZONAL_MAX_GAP_SHARE = 0.05

BAD_FLAGS: frozenset = frozenset()


def weather_reject_reason(utc_ts, temp_c, temp_flag):
    """Row-level oracle used by tests. Returns a reason string or None.
    (Duplicate detection needs the whole table, so it lives in clean.py.)"""
    if utc_ts is None:
        return NULL_TIMESTAMP
    if temp_c is None:
        return MISSING_VALUE
    if temp_c in SENTINELS:
        return SENTINEL_VALUE
    if temp_c < TEMP_MIN_C or temp_c > TEMP_MAX_C:
        return OUT_OF_RANGE
    if temp_flag in BAD_FLAGS:
        return FLAGGED
    return None


def demand_reject_reason(hour_start_utc, ontario_demand_mw):
    if hour_start_utc is None:
        return NULL_TIMESTAMP
    if ontario_demand_mw is None:
        return MISSING_VALUE
    if ontario_demand_mw < DEMAND_MIN_MW or ontario_demand_mw > DEMAND_MAX_MW:
        return OUT_OF_RANGE
    return None
