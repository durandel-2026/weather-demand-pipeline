"""Paths, URLs and station choices. Change things here, not in the scripts."""
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"
CLEAN = DATA / "clean"
QUARANTINE = DATA / "quarantine"

# --- ECCC (verified: no auth, collection 'climate-hourly', queryables include
# CLIMATE_IDENTIFIER and LOCAL_YEAR) ---
ECCC_ITEMS_URL = "https://api.weather.gc.ca/collections/climate-hourly/items"
# name -> climate identifier. Add a second Toronto station (e.g. Pearson) after
# looking up its CLIMATE_IDENTIFIER in the climate-stations collection.
ECCC_STATIONS = {
    "toronto_city": "6158355",
}
PRIMARY_STATION = "6158355"

# --- IESO ---
# Latest file: verified on the Data Directory page.
IESO_LATEST_URL = "https://reports-public.ieso.ca/public/Demand/PUB_Demand.csv"
# Yearly file pattern: verified against the directory listing (2026-12-02). Files exist
# for 2002..2026. The listing also has versioned copies (PUB_Demand_{year}_v{n}.csv);
# we pull the unversioned name.
IESO_YEAR_URL = "https://reports-public.ieso.ca/public/Demand/PUB_Demand_{year}.csv"

# --- Analysis: time-based split only, never random ---
# Cut at 2023-01-01 00:00 EST (= 05:00 UTC, IESO's fixed-EST clock). Training: 2015-2022.
# Test: 2023-2025 (the weather data ends 2025-12-31 23:00 EST). 2020 stays in training.
TEST_START_UTC = datetime(2023, 1, 1, 5, tzinfo=timezone.utc)
# Degree-day base temperature. Keep in step with base_temp_c in dbt_project/dbt_project.yml.
BASE_TEMP_C = 18.0
