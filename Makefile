PY ?= python

.PHONY: setup ingest clean-data profile dbt crosscheck analysis test all

setup:
	$(PY) -m pip install -e ".[dev]"

# 1. Pull raw files (saved with received_at timestamps, never overwritten)
ingest:
	$(PY) -m wdp.ingest_eccc --start-year 2015 --end-year 2025
	$(PY) -m wdp.ingest_ieso --years 2015 2016 2017 2018 2019 2020 2021 2022 2023 2024 2025 2026

# 2-4. Raw -> typed Parquet, with quarantine of rejected rows
clean-data:
	$(PY) -m wdp.clean

# 3. Counts per claim (coverage, gaps, duplicates, flags, sentinels)
profile:
	$(PY) -m wdp.profile

# 5. Staging + hourly mart + tests
dbt:
	cd dbt_project && dbt build --profiles-dir .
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

all: ingest clean-data profile dbt crosscheck analysis
