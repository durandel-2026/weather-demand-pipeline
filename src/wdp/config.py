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
# name -> climate identifier. toronto_city is the primary station. The other 39 are the candidate
# pool from `python scripts/station_coverage.py` (Ontario, hourly 2015-2025 with >= 97% of hours in
# every year, one per site). Which of them are used as weather inputs is decided later, from
# training years only; being listed here only means "download and clean it".
ECCC_STATIONS = {
    "atikokan_aut": "6020LPQ",
    "bancroft_auto": "616I001",
    "barrie_oro": "6117700",
    "brockville_climate": "6100970",
    "burlington_piers_aut": "6151061",
    "chatham_kent": "6131414",
    "dryden_regional": "6032125",
    "earlton_a": "6072223",
    "egbert_cs": "611E001",
    "goderich": "6122847",
    "gore_bay_manitoulin": "6092919",
    "hamilton_a": "6153193",
    "kapuskasing_a": "6073976",
    "kenora_a": "6034076",
    "kingston_a": "6104152",
    "kitchener_waterloo": "6144239",
    "london_a": "6144473",
    "moosonee": "6075420",
    "mount_forest_aut": "6145504",
    "muskoka": "6115529",
    "nagagami_aut": "6075543",
    "north_bay_a": "6085680",
    "oshawa": "6155875",
    "ottawa_cda_rcs": "6105978",
    "ottawa_intl_a": "6106001",
    "peterborough_a": "6166415",
    "pickle_lake_aut": "6016525",
    "port_weller_aut": "6136699",
    "red_lake_a": "6016971",
    "sarnia_climate": "6127519",
    "sault_ste_marie_a": "6057591",
    "sioux_lookout_a": "6037776",
    "st_catharines_a": "6137304",
    "sudbury_a": "6068153",
    "thunder_bay_a": "6048262",
    "timmins_a": "6078286",
    "toronto_city": "6158355",
    "toronto_intl_a": "6158731",
    "upsala_aut": "6049095",
    "welland_pelham": "6139449",
}
PRIMARY_STATION = "6158355"

# --- IESO ---
# Latest file: verified on the Data Directory page.
IESO_LATEST_URL = "https://reports-public.ieso.ca/public/Demand/PUB_Demand.csv"
# Yearly file pattern: verified against the directory listing (2026-12-02). Files exist
# for 2002..2026. The listing also has versioned copies (PUB_Demand_{year}_v{n}.csv);
# we pull the unversioned name.
IESO_YEAR_URL = "https://reports-public.ieso.ca/public/Demand/PUB_Demand_{year}.csv"
# Zonal demand: Ontario Demand split into the 10 IESO zones. The directory
# https://reports-public.ieso.ca/public/DemandZonal/ lists PUB_DemandZonal_{year}.csv for 2015-2026 (checked 2026-12-04).
IESO_ZONAL_YEAR_URL = "https://reports-public.ieso.ca/public/DemandZonal/PUB_DemandZonal_{year}.csv"

# --- Analysis: time-based split only, never random ---
# Cut at 2023-01-01 00:00 EST (= 05:00 UTC, IESO's fixed-EST clock). Training: 2015-2022.
# Test: 2023-2025 (the weather data ends 2025-12-31 23:00 EST). 2020 stays in training.
TEST_START_UTC = datetime(2023, 1, 1, 5, tzinfo=timezone.utc)
# The degree-day base temperature (18 C) lives only in dbt_project/dbt_project.yml (base_temp_c).
