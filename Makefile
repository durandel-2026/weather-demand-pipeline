PY ?= python

.PHONY: setup ingest station-coverage check-stations clean-data profile dbt station-quality zone-stations check-seed dbt-zones crosscheck analysis manifest test all

setup:
	$(PY) -m pip install -e ".[dev]"

# Every pipeline step is defined once, in src/wdp/run_all.py (python -m wdp.run_all --list). These targets call it.
ingest:
	$(PY) -m wdp.run_all --only ingest

station-coverage:
	$(PY) -m wdp.run_all --only station-coverage

check-stations:
	$(PY) -m wdp.run_all --only check-stations

clean-data:
	$(PY) -m wdp.run_all --only clean-data

profile:
	$(PY) -m wdp.run_all --only profile

dbt:
	$(PY) -m wdp.run_all --only dbt

station-quality:
	$(PY) -m wdp.run_all --only station-quality

zone-stations:
	$(PY) -m wdp.run_all --only zone-stations

check-seed:
	$(PY) -m wdp.run_all --only check-seed

dbt-zones:
	$(PY) -m wdp.run_all --only dbt-zones

crosscheck:
	$(PY) -m wdp.run_all --only crosscheck

analysis:
	$(PY) -m wdp.run_all --only analysis

manifest:
	$(PY) -m wdp.run_all --only manifest

test:
	$(PY) -m pytest -q

all:
	$(PY) -m wdp.run_all
