# Does weather explain Ontario electricity demand?

A validated data pipeline that joins Environment and Climate Change Canada (ECCC) Toronto weather with IESO Ontario hourly demand, quarantines bad rows with reasons, and measures how much weather explains demand beyond calendar effects.

> Status: scaffold. Code is written but has not yet been run against real data. See "Assumptions to verify".

## The question

How much of Ontario's hourly electricity demand can Toronto weather explain, beyond what hour-of-day, weekday and holidays already explain?
Secondary: how much does cleaning the raw weather data change that answer?

This measures explanatory power. It makes no causal claim and no trading claim.

## Why it matters

Weather drives demand, and demand drives planning and cost. But weather data is messy (stations move, values go missing, flags change), and if the cleaning is wrong the conclusion about "how much weather matters" is wrong too. This project puts a number on that.

## Pipeline

```
ECCC API ─┐                                   ┌─ data/clean/*.parquet ──┐
          ├─ raw files (received_at) ─ clean ─┤                         ├─ dbt (DuckDB) ─ hourly mart ─ analysis
IESO CSV ─┘                                   └─ data/quarantine/*.parquet (reject_reason)
```

| Step | Command | Code |
|---|---|---|
| 1. Ingest raw files | `make ingest` | `src/wdp/ingest_eccc.py`, `ingest_ieso.py` |
| 2-4. Parquet, clean, quarantine | `make clean-data` | `src/wdp/clean.py`, `rules.py` |
| 3. Profile | `make profile` | `src/wdp/profile.py` |
| 5. Model and test | `make dbt` | `dbt_project/` |
| 6. Cross-check (Polars vs SQL) | `make crosscheck` | `src/wdp/crosscheck.py` |

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
make setup      # installs polars, duckdb, dbt-duckdb, pytest
make test       # unit tests first
make all
```

## Sources

| Source | Access | Notes |
|---|---|---|
| ECCC hourly climate observations | `api.weather.gc.ca`, collection `climate-hourly`, no authentication | Toronto City station, climate ID 6158355, hourly from 2002 |
| IESO hourly Ontario and Market demand | `reports-public.ieso.ca/public/Demand/` | Report range 2002 to present |

## Assumptions to verify (first thing to do with real files)

1. IESO `Hour` is hour-ending 1..24 in fixed EST. Encoded in `src/wdp/timeutil.py` with tests.
2. IESO CSV layout: header row with `Date, Hour, Market Demand, Ontario Demand`, possibly preceded by comment lines. Parser is in `src/wdp/ieso_parse.py` and fails with a readable error if the header differs.
3. IESO yearly file names (`config.IESO_YEAR_URL`) are unverified.
4. ECCC flag meanings and missing-value encoding are undocumented on the pages I checked. `BAD_FLAGS` in `rules.py` is empty until profiling shows which flags occur.
5. Whether either source ever restates past values. Test by comparing two pulls made on different days (raw files keep `received_at`).
6. Whether Toronto City still reports hourly. Add a second Toronto station to `config.ECCC_STATIONS`.

## Data dictionary

(Fill in after profiling.)

## Quarantine summary

(Fill in from `data/profile_report.md`: rows rejected per reason, per source.)

## Results

(Baseline vs baseline + weather, time-based split. Raw vs cleaned weather sensitivity.)

## Limitations

(Explanatory power, not causation. One city's weather for a province. Station coverage. Holiday handling.)

## Next steps

- Holiday table as a dbt seed, then add to the baseline.
- Analysis notebook: baseline, add degree-days, time-based split, sensitivity on raw vs cleaned.
- Optional: point-in-time snapshots, only if profiling shows revisions.
