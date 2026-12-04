PY ?= python

.PHONY: setup ingest station-coverage clean-data profile dbt station-quality zone-stations check-seed dbt-zones crosscheck analysis test all

setup:
	$(PY) -m pip install -e ".[dev]"

# 1. Pull raw files (saved with received_at timestamps, never overwritten).
# ECCC: all 40 stations in config.ECCC_STATIONS (about 4 GB of JSON). IESO: Ontario-wide and the 10 zonal files.
ingest:
	$(PY) -m wdp.ingest_eccc --start-year 2015 --end-year 2025
	$(PY) -m wdp.ingest_ieso --years 2015 2016 2017 2018 2019 2020 2021 2022 2023 2024 2025 2026 --zonal-years 2015 2016 2017 2018 2019 2020 2021 2022 2023 2024 2025

# 1b. Which Ontario stations are eligible and how complete they are (asks the ECCC API for row counts only)
station-coverage:
	$(PY) scripts/station_coverage.py

# 2-4. Raw -> typed Parquet, with quarantine of rejected rows
clean-data:
	$(PY) -m wdp.clean

# 3. Counts per claim (coverage, gaps, duplicates, flags, sentinels)
profile:
	$(PY) -m wdp.profile

# 5. Staging + hourly mart + tests
dbt:
	cd dbt_project && dbt build --profiles-dir .

# 5b. Quality checks on the candidate stations (needs clean-data and station-coverage)
station-quality:
	$(PY) scripts/station_quality.py

# 5c. Pick a station per IESO zone, training years only; regenerates the dbt seed (needs dbt and station-quality)
zone-stations:
	$(PY) -m wdp.zone_stations

# 5d. Fail if the regenerated seed differs from the committed one: the picks changed, review and commit them
check-seed:
	git diff --exit-code dbt_project/seeds/zone_station_weights.csv

# 5e. The same marts with the weighted zone temperature (assignments a and b), each in its own warehouse
dbt-zones:
	cd dbt_project && dbt build --profiles-dir . --target zone_a --vars '{temperature_source: zone_a}'
	cd dbt_project && dbt build --profiles-dir . --target zone_b --vars '{temperature_source: zone_b}'

# 6. Polars vs SQL cross-check
crosscheck:
	$(PY) -m wdp.crosscheck

# 7-9. Calendar baseline, baseline + weather, raw vs cleaned weather (needs dbt first)
analysis:
	$(PY) -m wdp.baseline
	$(PY) -m wdp.compare
	$(PY) -m wdp.errors
	$(PY) -m wdp.level_shift
	$(PY) -m wdp.raw_vs_clean
	$(PY) -m wdp.station_compare
	$(PY) -m wdp.rolling_origin

test:
	$(PY) -m pytest -q

all: ingest station-coverage clean-data profile dbt station-quality zone-stations check-seed dbt-zones crosscheck analysis
