PY ?= python

.PHONY: setup ingest clean-data profile dbt crosscheck test all

setup:
	$(PY) -m pip install -e ".[dev]"

# 1. Pull raw files (saved with received_at timestamps, never overwritten)
ingest:
	$(PY) -m wdp.ingest_eccc --start-year 2015 --end-year 2025
	$(PY) -m wdp.ingest_ieso

# 2-4. Raw -> typed Parquet, with quarantine of rejected rows
clean-data:
	$(PY) -m wdp.clean

# 3. Counts per claim (coverage, gaps, duplicates, flags, sentinels)
profile:
	$(PY) -m wdp.profile

# 5. Staging + hourly mart + tests
dbt:
	cd dbt_project && dbt build --profiles-dir .

# 6. Polars vs SQL cross-check
crosscheck:
	$(PY) -m wdp.crosscheck

test:
	$(PY) -m pytest -q

all: ingest clean-data profile dbt crosscheck
