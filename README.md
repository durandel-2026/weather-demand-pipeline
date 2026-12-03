# Does weather explain Ontario electricity demand?

A validated data pipeline that joins Environment and Climate Change Canada (ECCC) Toronto weather with IESO Ontario hourly demand, quarantines bad rows with reasons, and measures how much weather explains demand beyond calendar effects.

> Status: ingest, clean, profile, dbt (15 of 15 checks pass) and the Polars-vs-SQL cross-check have run against real data (ECCC 2015-2025, IESO 2015-2026). The analysis has not been run yet. See "Assumptions to verify".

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
| 7. Calendar baseline | `python -m wdp.baseline` | `src/wdp/baseline.py`, `modeling.py`, `split.py` |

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

**dbt runs in UTC (2026-12-03).** The first dbt build used the machine's time zone (America/Toronto). Each November the local 01:00-02:00 hour happens twice, and `date_trunc('hour', ...)` merged those two UTC hours, so the mart had 96,116 hours instead of 96,127 and 11 weather readings were matched to the wrong demand hour. The fix is `settings: TimeZone: UTC` in `dbt_project/profiles.yml`. The new test `assert_weather_hour_matches_observation` failed with 11 rows before the fix and passes after. The existing tests only checked ranges and nulls and did not catch this. After the fix the mart's hours are identical to the Polars join of the clean files.

## Data dictionary

(Fill in after profiling.)

## Quarantine summary

From the run on 2026-12-03 (`data/profile_report.md`):

| Source | Rows read | Clean | Quarantined | Reason |
|---|---|---|---|---|
| ECCC Toronto City, 2015-2025 | 96,138 | 96,128 | 10 | `MISSING_VALUE` (no `TEMP`); 9 of the 10 have `TEMP_FLAG = "M"` |
| IESO demand, 2015-2026 | 104,472 | 104,472 | 0 | none |

Every other rule (`SENTINEL_VALUE`, `OUT_OF_RANGE`, `DUPLICATE_KEY`, `SHORT_ROW`, `NULL_TIMESTAMP`) rejected nothing on this data. Quarantined weather rows are kept in `data/quarantine/weather.parquet` with their `reject_reason`.

Not a rejection, but a coverage gap: 294 more hourly weather observations do not exist in the ECCC download at all (304 of the 96,432 hours in 2015-2025 have no clean temperature). They cannot be quarantined because there is no row. The hourly mart has 96,127 hours (weather and demand both present); the one demand hour in the weather period with no row is 2025-05-01 hour-ending 1.

Before the duplicate-file rule (see Decisions), the demand quarantine showed 16,082 rows. All were repeat copies of 2026 data, not bad values.

## Results

How the test is set up: the model learns from 2015-2022 and is scored on 2023-2025, which it has never seen (time-based split, `src/wdp/config.py: TEST_START_UTC`). Scores are RMSE and MAE in MW and R-squared on the test years. R-squared is the share of the hour-to-hour variation in test-year demand that the model accounts for. It describes how well the model fits, not what causes demand.

| Model | Test hours | RMSE (MW) | MAE (MW) | R-squared |
|---|---|---|---|---|
| Always predict the training average (floor) | 26,274 | 2,421 | 1,915 | -0.079 |
| **Calendar baseline** (weekday x hour x holiday) | 26,274 | 1,836 | 1,424 | 0.379 |

Run with `python -m wdp.baseline` after `dbt build`. Calendar baseline: the average demand for each weekday, hour and holiday combination in the training years. No combination in the test years was missing from training.

Reading the baseline:
- Weekday, hour and holiday explain about 38% of the variation in demand in 2023-2025, and a typical hourly prediction is off by about 1,400 MW (about 9% of the average demand of roughly 16,000 MW).
- The floor scores below zero because demand level moved after the training years. Mean demand was about 15,000-15,700 MW in each of 2015-2022 but 16,000 MW in 2024 and 16,600 MW in 2025. A model trained on 2015-2022 cannot know about that rise, so part of every model's error here is a level shift, not a weather effect.
- The baseline has no month or season in it, by design (the question is what weather adds beyond hour, weekday and holiday). Weather and season move together, so a weather model will partly pick up seasonal effects. Keep that in mind when reading the gain.

Still to do: baseline plus weather (heating and cooling degrees) on the same test hours, then raw versus cleaned weather.

## Limitations

- Explanatory power, not causation. These scores say how well a model fits unseen years, not why demand moves.
- One city's weather stands in for a whole province. Toronto is the largest load centre but not all of Ontario.
- One station (Toronto City). 304 of 96,432 hours (0.3%) have no clean temperature and are not in the model.
- Holidays are the 9 statutory Ontario holidays on their actual dates. Civic Holiday, Easter Monday and weekend substitute days are not flagged, and nearby "bridge" days are not either.
- 2020 (the pandemic) stays in the training years and is not treated specially.
- The 2026 demand (8,041 hours) is not used because there is no 2026 weather.
- Demand level rose in 2024-2025 (see Results), which the model cannot learn from 2015-2022.

## Next steps

- Add heating and cooling degrees to the baseline and compare on the same test hours.
- Sensitivity: raw versus cleaned weather.
- Optional: point-in-time snapshots, only if profiling shows revisions.
