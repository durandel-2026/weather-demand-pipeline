# Does weather explain Ontario electricity demand?

A validated data pipeline that joins Environment and Climate Change Canada (ECCC) Toronto weather with IESO Ontario hourly demand, quarantines bad rows with reasons, and measures how much weather explains demand beyond calendar effects.

> Status: ingest, clean and profile have run against real data (ECCC 2015-2025, IESO 2015-2026). dbt models and the analysis have not been run yet. See "Assumptions to verify".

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

Status after the first real pull (2026-12-02: ECCC 2015-2025, IESO yearly files 2015-2026):

1. **Partly confirmed.** IESO `Hour` is hour-ending 1..24 in fixed EST. Encoded in `src/wdp/timeutil.py` with tests.
   - *Fixed EST, no DST: confirmed.* The 2024 DST change days (10 Mar, 3 Nov) both have exactly hours 1..24, with no 23- or 25-hour day. Every full day in 2015-2026 has 24 rows.
   - *Hour-ending: consistent with the data, not proven.* Mean demand by `Hour` is lowest at HE4 (03:00-04:00 EST) and highest at HE18-19 (17:00-19:00 EST), which is Ontario's usual overnight trough and early evening peak. A one-hour labelling error would barely change that shape, so this check rules out large errors, not an off-by-one. The hour-ending reading rests on IESO's own definition.
2. **Confirmed.** IESO CSV layout: three comment lines starting with `\\` (report name, `Created at`, `For <year>`), then the header `Date,Hour,Market Demand,Ontario Demand`. It is the same in every file from 2015 to 2026. Some older files (2015-2017) have no final newline. Rows with too few fields go to quarantine as `SHORT_ROW` (none so far).
3. **Confirmed.** Yearly files are `PUB_Demand_{year}.csv`, 2002 to the current year, per the directory listing. `PUB_Demand.csv` is byte-identical to the current year's file. The listing also has versioned copies (`PUB_Demand_{year}_v{n}.csv`, e.g. `_v396`), which suggests IESO republishes files. See 5.
4. **Open, with a lead.** ECCC flag meanings are still undocumented on the pages I checked. In 2015-2025 `TEMP_FLAG` is null in 96,129 rows and `"M"` in 9, and all 9 `"M"` rows have no `TEMP`, so "M" probably means missing. Those rows already go to quarantine as `MISSING_VALUE`, so `BAD_FLAGS` stays empty.
5. **Open.** Whether either source ever restates past values. Test by comparing two pulls made on different days (raw files keep `received_at`), or by comparing IESO's versioned yearly files.
6. **Open.** Whether Toronto City still reports hourly: it does through 2025 (about 8,700-8,780 rows a year, 304 of 96,432 hours missing). Adding a second Toronto station is still worth doing.

Known data gap: IESO has no row for 2025-05-01 hour-ending 1.

## Decisions

**Repeat downloads and duplicate IESO files (2026-12-03).** The first full run quarantined 16,082 demand rows, all `DUPLICATE_KEY`. None were bad data. They were the same 2026 rows read two or three times, and that noise would have hidden real quarantine reasons. Two rules, both applied in the clean step only (`src/wdp/clean.py`):

1. `latest_pulls`: when a raw file was downloaded more than once, clean only the newest pull (newest `received_at` in the file name). This applies to ECCC and IESO.
2. `drop_latest_file_if_year_file_present`: skip `PUB_Demand.csv` when `PUB_Demand_<year>.csv` is also present. The year is read from the file's own `For <year>` comment line. `PUB_Demand.csv` is the current-year file and is byte-identical to `PUB_Demand_2026.csv` (checked with md5). If the yearly file is missing, `PUB_Demand.csv` is cleaned as normal.

Raw files are never deleted or edited. Skipped files stay in `data/raw/` and the clean step prints each one it skips. Result: the demand quarantine fell from 16,082 to 0 rows. `DUPLICATE_KEY` still catches real duplicates inside the data that is cleaned.

Trade-off: older pulls are not cleaned, so a revision check (assumption 5) has to compare the raw files directly, not the clean tables.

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
