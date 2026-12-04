# Does weather explain Ontario electricity demand?

A validated data pipeline that joins Environment and Climate Change Canada (ECCC) hourly weather with IESO's province-wide Ontario hourly demand (2015-2025), quarantines bad rows with reasons, and measures how much weather explains demand beyond calendar effects.

> Status: ingest, clean, profile, dbt (40 of 40 checks pass) and the Polars-vs-SQL cross-check have run against real data (ECCC 2015-2025, IESO 2015-2026; 2026 demand is not modelled). The analysis (calendar baseline, weather model, raw vs cleaned, multi-station) has run; see Results. See "Assumptions to verify".

## Result in brief

Fitted on 2015-2022 and scored on 2023-2025 (26,274 hours the models never saw). Details, tables and caveats are in Results and Limitations below.

**Terms used below.**
- **MW** (megawatt): the unit of demand. Ontario averages about 16,000 MW.
- **RMSE**: the typical size of a model's error, in MW. Smaller is better.
- **R-squared**: the share of hour-to-hour variation in demand that a model accounts for (0 is no better than the average, 1 is perfect).
- **Cut, test years**: models are fitted on 2015-2022 and scored on 2023-2025, years they never saw. The cut is the date that splits them.
- **Calendar baseline**: the average demand for each weekday, hour and holiday combination in the training years.
- **Level shift**: since 2022 demand has sat above what the 2015-2022 fit expects, for reasons these data do not show.
- **Quarantine**: rows that fail a check are kept in a separate file with the reason, never silently dropped.
- **Mart**: the final hourly table that joins demand and weather.
- **Fixed EST**: the clock IESO uses for its hours, UTC-5 all year with no daylight saving.

| | R-squared (test years) | RMSE |
|---|---|---|
| Calendar only (weekday x hour x holiday) | 0.379 | 1,836 MW |
| + month | 0.593 | 1,487 MW |
| + month + Toronto temperature | 0.771 | 1,116 MW |
| + week of year + Toronto temperature | 0.776 | 1,102 MW |

- **Weather accounts for a lot beyond calendar and season, statistically.** Adding Toronto's temperature to a model that already has month lifts R-squared by +0.178 (+0.164 against week of year). This is explanatory power, not a causal claim.
- **Cleaning the weather changed nothing measurable.** Only 10 of 96,138 weather rows were rejected (all with no temperature); treating them as 0 C instead moves R-squared by less than 0.001. This is one station whose data was already clean; it says nothing about other stations or years.
- **Toronto alone is nearly enough, for these test years.** A demand-weighted temperature over the stations picked for each of the 10 IESO zones lowers RMSE by about 10 MW (under 1%) against Toronto alone. There is one test period (2023-2025), and the station picks come from the same 2015-2022 years the models train on.
- **The gain is positive in every test year, but not stable by my own rule.** With the cut moved to each year from 2018 to 2025, weather beats the week-of-year model in all 8 test years (R-squared +0.13 to +0.23). The rule I set in advance was that 2023-2025 must fall inside the earlier years' range, and the RMSE reduction does not: 25-27% in 2023-2025 against 34-45% before. A diagnostic that removes each year's average error (not a forecast, since it uses that year's actual demand) brings it to 36-44%, so the level shift accounts for most of the drop. 2023 is still a little low, but within sampling noise: its 95% interval overlaps the earlier range.
- **Main limit:** demand has run above the model since 2022 (+414 MW on average in 2023, +1,150 in 2025, for the model fitted on 2015-2022; see "What is behind the level shift?"). It is documented, not fitted away, and it accounts for 26-70% of the best model's remaining squared error.
- **Data work:** 40 candidate stations downloaded and quality-checked (35 pass), the 10 IESO zonal demand series cleaned, every rejected row kept in quarantine with a reason.

## The question

How much of Ontario's hourly electricity demand can Toronto weather explain, beyond what hour-of-day, weekday and holidays already explain?
Secondary: how much does cleaning the raw weather data change that answer?

Note the deliberate mismatch: demand is for the whole province, while the main results use the weather from a single Toronto station (Toronto City). So they measure how well one city's temperature tracks province-wide demand. A multi-station version is tested separately (see Results).

Throughout this project, "demand" means IESO **Ontario Demand** (`ontario_demand_mw`): electricity supplied through the market to customers inside Ontario. IESO's **Market Demand** (`market_demand_mw`) is Ontario Demand plus exports; it is kept in the table but not used in any model.

This measures explanatory power. It makes no causal claim and no trading claim.

## Why it matters

Weather is closely associated with demand (heating and cooling load), and demand drives planning and cost. But weather data is messy (stations move, values go missing, flags change), and if the cleaning is wrong the conclusion about "how much weather matters" is wrong too. This project puts a number on that.

## Quick start

Python 3.11 or newer (developed and tested on 3.12, Windows).

```bash
git clone <this repository> && cd weather-demand-pipeline
python -m venv .venv && source .venv/bin/activate     # on Windows: .venv\Scripts\activate
pip install -r requirements.lock && pip install --no-deps -e .
python -m pytest -q                                    # unit tests, no data needed
python -m wdp.run_all --list                           # the steps, in order
python -m wdp.run_all                                  # everything: downloads, cleaning, dbt, analysis
```

The raw data is not in the repository. A full run downloads about 4 GB from ECCC and IESO (about 13 minutes), then takes a few minutes more. `--skip-network` reuses files already in `data/raw/`. Licence terms for the ECCC and IESO data were not checked here. Details, what was checked and how, and where the data lives are in "Reproducibility, checks and data" at the end.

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
| 8. Baseline, + month, + weather, + both | `python -m wdp.compare` | `src/wdp/compare.py`, `weather_model.py`, `season.py` |
| 8b. Fixed EST vs Toronto local calendar | `python -m wdp.clock_compare` | `src/wdp/clock_compare.py` |
| 9. Raw vs cleaned weather | `python -m wdp.raw_vs_clean` | `src/wdp/raw_vs_clean.py` |
| 10. Errors by year, season, time of day | `python -m wdp.errors` | `src/wdp/errors.py` |
| 11. Does re-levelling for the level shift help? | `python -m wdp.level_shift` | `src/wdp/level_shift.py` |
| 11b. Same, with out-of-sample offsets | `python -m wdp.level_shift_oos` | `src/wdp/level_shift_oos.py` |
| 12. Choose a station per IESO zone (training years only) | `python -m wdp.zone_stations` | `src/wdp/zone_stations.py` |
| 13. Toronto-only vs weighted multi-station temperature | `python -m wdp.station_compare` | `src/wdp/station_compare.py`, `dbt_project/models/marts/zone_weighted_temp.sql` |
| 14. Does the weather gain hold when the cut moves? | `python -m wdp.rolling_origin` | `src/wdp/rolling_origin.py` |
| 15. Same, with the level shift removed (diagnostic) | `python -m wdp.rolling_no_shift` | `src/wdp/rolling_no_shift.py` |
| 16. 95% intervals on the yearly weather gains | `python -m wdp.rolling_intervals` | `src/wdp/rolling_intervals.py` |
| 17. Retraining on a later window (exploratory) | `python -m wdp.retrain_window` | `src/wdp/retrain_window.py` |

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
5. **Settled history: no revisions seen. Newest IESO hour: revised (tested 2026-12-04).** A second full pull was compared with the first, about 10 hours later. ECCC: all 440 station-year files (about 3.84 million rows each) are identical, field by field. IESO: the 2015-2025 yearly files are identical. The 2026 file gained 48 rows (two more days) and its last row from the first pull changed: 2 Dec hour-ending 1, Ontario Demand 16,071 MW before and 16,028 MW after (Market Demand 17,962 before and 17,921 after, so about 40 MW). That looks like IESO publishing the newest hours as provisional and revising them soon after; I read that from one row and have not found it documented. Limits of the test: only about 10 hours apart, so it cannot show revisions made weeks or years later. No model uses 2026 demand, and 2015-2025 did not change, so no result is affected. The project still treats one pull of settled history as final, and the newest hours of any pull as provisional. IESO also lists versioned yearly files (see 3), which were not compared.
6. **Confirmed for 2015-2025.** Whether Toronto City still reports hourly: it does through 2025 (about 8,700-8,780 rows a year, 304 of 96,432 hours missing). A zone-weighted multi-station temperature has since been tested (see Results).
7. **Looked at; cause not confirmed.** In 33 of 104,520 hours Market Demand is lower than Ontario Demand (by 2 to 158 MW, under 1% of demand), which IESO's definition (Market Demand = Ontario Demand plus exports) does not allow. All 33 are in 2024-2026 (16, 13 and 4 hours), on a few days, almost all daytime hours-ending 9-20. The difference (exports) has a median of about 2,150 MW; it stayed above 65 MW until 2023 and from 2024 it reaches zero and slightly below in some daytime hours. So the negatives look like the tail of hours with almost no exports, where small timing or metering differences between the two series would show; this is an inference, not confirmed from IESO documentation. No model uses Market Demand, so it does not affect any result. The rows are kept, not quarantined.

Known data gap: IESO has no row for 2025-05-01 hour-ending 1.

## Decisions

**dbt reads the clean files as sources (2026-12-04).** `stg_weather` and `stg_demand` now read `source('clean', ...)`, declared in `dbt_project/models/sources.yml` with the same file paths as before (the `weather_file` and `clean_dir` vars), so the raw-vs-clean path still works. The sources carry their own checks (not null; hour unique for demand), and a new test, `assert_weather_one_row_per_station_hour`, fails if one station has two rows in the same hour, since that would multiply demand rows in the join. dbt now has 40 checks per target (35 before). Checked: the new test fails on a copy of the weather file with one row duplicated and passes on the real data; the Toronto and raw-weather marts are bit-identical to before, and the two zone marts are identical to 6 decimals. Those zone marts are not bit-identical from one build to the next, even with no code change (the last digits of the weighted temperature differ, probably from the order of floating-point sums), so exact-hash comparisons of them are not meaningful.

**Repeat downloads and duplicate IESO files (2026-12-03).** The first full run quarantined 16,082 demand rows, all `DUPLICATE_KEY`. None were bad data. They were the same 2026 rows read two or three times, and that noise would have hidden real quarantine reasons. Two rules, both applied in the clean step only (`src/wdp/clean.py`):

1. `latest_pulls`: when a raw file was downloaded more than once, clean only the newest pull (newest `received_at` in the file name). This applies to ECCC and IESO.
2. `drop_latest_file_if_year_file_present`: skip `PUB_Demand.csv` when `PUB_Demand_<year>.csv` is also present. The year is read from the file's own `For <year>` comment line. `PUB_Demand.csv` is the current-year file and is byte-identical to `PUB_Demand_2026.csv` (checked with md5). If the yearly file is missing, `PUB_Demand.csv` is cleaned as normal.

Raw files are never deleted or edited. Skipped files stay in `data/raw/` and the clean step prints each one it skips. Result: the demand quarantine fell from 16,082 to 0 rows. `DUPLICATE_KEY` still catches real duplicates inside the data that is cleaned.

Trade-off: older pulls are not cleaned, so a revision check (assumption 5) has to compare the raw files directly, not the clean tables.

**dbt runs in UTC (2026-12-03).** The first dbt build used the machine's time zone (America/Toronto). Each November the local 01:00-02:00 hour happens twice, and `date_trunc('hour', ...)` merged those two UTC hours, so the mart had 96,116 hours instead of 96,127 and 11 weather readings were matched to the wrong demand hour. The fix is `settings: TimeZone: UTC` in `dbt_project/profiles.yml`. The new test `assert_weather_hour_matches_observation` failed with 11 rows before the fix and passes after. The existing tests only checked ranges and nulls and did not catch this. After the fix the mart's hours are identical to the Polars join of the clean files.

## Data dictionary

The final table is `hourly_demand_weather` (dbt mart, 96,127 rows, one per UTC hour). Ranges are from the real data. All the `est_*` columns and `is_holiday` are derived in the mart from one expression, `est_ts` (UTC minus 5 hours); nothing downstream recomputes them. The clock is one dbt setting, `calendar_clock` in `dbt_project/dbt_project.yml`: `fixed_est` (default, UTC-5 all year) or `toronto` (local time, shifts with daylight saving). The column names keep the `est_` prefix for both.

| Column | Type | Unit / values | Meaning |
|---|---|---|---|
| `hour_start_utc` | timestamp (UTC) | one row per hour | Start of the hour in UTC. The join key. |
| `ontario_demand_mw` | decimal | MW (9,831 to 24,862) | IESO Ontario Demand: Market Demand minus scheduled exports. Province-wide. The target of every model. Excludes loads supplied by non-market generation (IESO's Adequacy Report definition). |
| `market_demand_mw` | decimal | MW (11,675 to 26,714) | IESO Market Demand: Ontario Demand plus exports. Averages about 2,141 MW above Ontario Demand over the hours in this table. Not used in the models. |
| `temp_c` | decimal | degrees C (-25.0 to 35.7) | Toronto City station temperature, the mean of that station's readings in the UTC hour. |
| `heating_degrees` | decimal | degrees C, 0 or more | `max(18 - temp_c, 0)` |
| `cooling_degrees` | decimal | degrees C, 0 or more | `max(temp_c - 18, 0)` |
| `est_hour` | integer | 0 to 23 | Hour of day when the demand hour starts, in fixed EST (UTC-5). 0 means 00:00-01:00. |
| `est_dow` | integer | 0 to 6 | Day of week on the EST calendar. Sunday = 0, Saturday = 6. |
| `est_month` | integer | 1 to 12 | Month on the EST calendar. Used as the season in the month models. |
| `est_week` | integer | 1 to 52 | Week of year on the EST calendar: days 1-7 are week 1, days 8-14 week 2, and so on. Day 365 and 366 are folded into week 52. A finer season than the month. |
| `est_date` | date | | Calendar date on the EST clock. The date that `is_holiday` is looked up on. |
| `is_holiday` | true/false | | The EST date is one of the 9 Ontario statutory holidays in the `ontario_holidays` seed. |

The clean and quarantine files (`data/clean`, `data/quarantine`) also carry `source_file` and `received_at`. The quarantine files add `reject_reason`, one of `NULL_TIMESTAMP`, `MISSING_VALUE`, `SENTINEL_VALUE`, `OUT_OF_RANGE`, `FLAGGED`, `DUPLICATE_KEY`, `SHORT_ROW`, and, in the zonal files only, `ZONE_SUM_MISMATCH` and `NO_DEMAND_MATCH`.

## Quarantine summary

From the run on 2026-12-04 (`data/profile_report.md`):

| Source | Rows read | Clean | Quarantined | Reason |
|---|---|---|---|---|
| ECCC Toronto City, 2015-2025 | 96,138 | 96,128 | 10 | `MISSING_VALUE` (no `TEMP`); 9 of the 10 have `TEMP_FLAG = "M"` |
| IESO demand, 2015-2026 | 104,520 | 104,520 | 0 | none |

Every other rule (`SENTINEL_VALUE`, `OUT_OF_RANGE`, `DUPLICATE_KEY`, `SHORT_ROW`, `NULL_TIMESTAMP`) rejected nothing on this data. Quarantined weather rows are kept in `data/quarantine/weather.parquet` with their `reject_reason`.

Not a rejection, but a coverage gap: 294 more hourly weather observations do not exist in the ECCC download at all (304 of the 96,432 hours in 2015-2025 have no clean temperature). They cannot be quarantined because there is no row. The hourly mart has 96,127 hours (weather and demand both present); the one demand hour in the weather period with no row is 2025-05-01 hour-ending 1.

## Results

Demand in every row below is province-wide Ontario Demand. The weather is Toronto only, until the multi-station comparison near the end of this section.

How the test is set up: the model learns from 2015-2022 and is scored on 2023-2025, which it has never seen (time-based split, `src/wdp/config.py: TEST_START_UTC`). Scores are RMSE and MAE in MW and R-squared on the test years. R-squared is the share of the hour-to-hour variation in test-year demand that the model accounts for. It describes how well the model fits, not what causes demand.

| Model | Test hours | RMSE (MW) | MAE (MW) | R-squared |
|---|---|---|---|---|
| Always predict the training average (floor) | 26,274 | 2,421 | 1,915 | -0.079 |
| **Calendar baseline** (weekday x hour x holiday) | 26,274 | 1,836 | 1,424 | 0.379 |
| Calendar + month (season, no weather) | 26,274 | 1,487 | 1,112 | 0.593 |
| Calendar + weather (heating and cooling degrees) | 26,274 | 1,238 | 1,011 | 0.718 |
| **Calendar + month + weather** | 26,274 | 1,116 | 906 | 0.771 |
| Calendar + week of year (finer season, no weather) | 26,274 | 1,451 | 1,090 | 0.612 |
| Calendar + week of year + weather | 26,274 | 1,102 | 895 | 0.776 |

Run with `python -m wdp.compare` (all models, same test hours) after `dbt build`. Calendar baseline: the average demand for each weekday, hour and holiday combination in the training years. No combination in the test years was missing from training.

Reading the baseline:
- Weekday, hour and holiday explain about 38% of the variation in demand in 2023-2025, and a typical hourly prediction is off by about 1,400 MW (about 9% of the average demand of roughly 16,000 MW).
- The floor scores below zero because demand level moved after the training years. Mean demand was about 15,000-15,700 MW in each of 2015-2022 but 16,000 MW in 2024 and 16,600 MW in 2025. A model trained on 2015-2022 cannot know about that rise, so part of every model's error here is a level shift, not a weather effect.
- The first baseline has no month or season in it, by design (the question as posed is what weather adds beyond hour, weekday and holiday). Weather and season move together, which is why a second baseline with month was added below and the weather gain re-measured against it.

**Weather added.** The weather model is the same calendar averages plus a straight-line heating effect and a straight-line cooling effect (`src/wdp/weather_model.py`; degrees below and above 18 C, fitted on 2015-2022 only). On the unseen 2023-2025 hours it raises R-squared from 0.379 to 0.718 (+0.339) and cuts RMSE from 1,836 to 1,238 MW (-33%). In plain terms: hour, weekday and holiday account for 38% of the hour-to-hour variation in demand; adding Toronto temperature raises that to 72%. That is the answer to the question as first posed. But part of it is season, which the next paragraph separates.

**How much is weather and how much is season?** Temperature follows the calendar year, so the first weather result partly measured "it is winter" or "it is summer". To separate them the baseline was given a month effect (`src/wdp/season.py`; weekday, hour, holiday and month effects, fitted together on the training years). Month alone raises R-squared from 0.379 to 0.593 (+0.214), with no weather at all. With month already in the model, adding heating and cooling degrees raises R-squared from 0.593 to 0.771 (+0.178) and cuts RMSE from 1,487 to 1,116 MW (-25%). So the weather gain shrinks from +0.339 to +0.178 once season is accounted for: about 47% of the first gain was shared with season, and the rest is temperature that differs from what is normal for that month. Weather still adds a clear gain on top of season. In this version the weather slopes are fitted only from that within-month variation, and they fall to +122 MW per heating degree C and +486 MW per cooling degree C.

The first weather model's slopes (without month) are +145 MW per degree C below 18 C and +576 MW per degree C above 18 C. They have the expected signs (colder or hotter than mild means more demand) and say that, in these years, each degree of heat goes with about four times the demand of each degree of cold. These describe how demand and temperature move together. They do not show that temperature causes the demand.

Check on the fit: for both weather models, on the training data the leftover errors are uncorrelated with both weather inputs (about 1e-16) and nudging either slope in either direction makes the training error worse, so the slopes are the least-squares answer.

**Is the weather gain just a finer-season effect?** Month is coarse, so some of the weather gain beyond month could still be seasonal. To test that, the month effect was replaced with a week-of-year effect (52 values, `est_week` in the mart, same models). Week alone raises R-squared from 0.379 to 0.612 (month: 0.593). Adding weather on top raises it to 0.776 (+0.164, RMSE 1,451 to 1,102 MW, -24.1%). The weather gain beyond season was +0.178 with month and is +0.164 with week, so about 92% of it survives a season with four times as many values. The fitted slopes beyond week are +119.7 MW per heating degree C and +472.6 MW per cooling degree C (beyond month: +121.9 and +486.4). Week shows the weather result does not depend much on how coarse the season is. It does not remove all seasonal confounding (daylight hours and the school calendar still vary within a week), and it describes the 2023-2025 fit only, not a cause.

**Where are the models wrong?** `python -m wdp.errors` scores the same six models and the same 26,274 test hours by year, season and time of day (RMSE, MAE and bias; bias is the average of actual minus predicted, so positive means the model predicts too low). Full tables are printed by the script and saved in `data/model_results.json`. The main ones, for the calendar baseline and the best model (calendar + week + weather):

| Test year | Hours | RMSE baseline | RMSE best | Bias baseline | Bias best |
|---|---|---|---|---|---|
| 2023 | 8,754 | 1,452 | 812 | +220 | +414 |
| 2024 | 8,777 | 1,702 | 1,043 | +554 | +742 |
| 2025 | 8,743 | 2,262 | 1,377 | +1,194 | +1,150 |

| Season (EST months) | Hours | RMSE baseline | RMSE + month | RMSE + weather | RMSE best |
|---|---|---|---|---|---|
| Winter (Dec-Feb) | 6,504 | 2,173 | 1,385 | 1,497 | 1,163 |
| Spring (Mar-May) | 6,613 | 1,364 | 1,129 | 821 | 984 |
| Summer (Jun-Aug) | 6,617 | 2,371 | 2,013 | 1,435 | 1,204 |
| Autumn (Sep-Nov) | 6,540 | 1,134 | 1,258 | 1,077 | 1,042 |

| Time of day (EST) | Hours | RMSE baseline | RMSE best |
|---|---|---|---|
| Overnight 0-5 | 6,574 | 1,520 | 1,033 |
| Morning 6-11 | 6,560 | 1,763 | 1,098 |
| Afternoon 12-17 | 6,565 | 2,190 | 1,264 |
| Evening 18-23 | 6,575 | 1,811 | 993 |

What the tables say, in plain terms:
- **The level shift is now most of what is left.** Every model predicts too low in every year, and more so each year: for the best model the bias is +414 MW in 2023 and +1,150 MW in 2025. Bias accounts for 26% of its squared error in 2023, 51% in 2024 and 70% in 2025 (overall 49%; for the plain baseline it is 13%). So once weather and season are in, about half of what is left is demand sitting higher than in 2015-2022, which a model trained on those years cannot know. More weather terms would not fix that; a trend or a later training window might (not tried).
- **The weather gain is not the same everywhere.** It is largest in summer (RMSE 2,371 to 1,204) and winter (2,173 to 1,163), where temperature swings are largest, and small in autumn (1,134 to 1,042). Autumn is the one season where adding the month makes the baseline worse (1,134 to 1,258), (the bias goes from +22 to +730 MW once the month is added; I did not investigate why).
- **Weather alone cannot stand in for season in winter.** The weather model without month (RMSE 1,497) is worse than the month model with no weather (1,385) in winter, but much better in spring (821 vs 1,129) and summer. In spring the weather-only model is also better than the one with month (821 vs 990); I did not investigate why, so read it as an observation.
- **The afternoon is hardest, the evening easiest for the best model.** Afternoon RMSE is 1,264 against 993 in the evening. The weather gain is biggest in the afternoon (2,190 to 1,264), when heating and cooling load peak with temperature. Bias is similar through the day (+680 to +850 MW for the weather models), so it does not depend on time of day.
- These are descriptions of how the fit behaves on 2023-2025. They are not causes.

**What is behind the level shift?** The best model's average error by year (actual minus predicted) is -409 MW in 2020, -95 in 2021, +268 in 2022, then +414, +742 and +1,150 MW in 2023, 2024 and 2025. Weather does not obviously explain it: 2025 was as mild as 2022 in mean temperature (9.8 C both; one average, so it does not rule out other weather differences). It is not a one-off in some hours either: the bias is similar overnight, morning, afternoon and evening, and the lowest hourly demand of the year rose from about 10,200-10,500 MW (2016-2019, 2021-2022) to 11,158 in 2024 and 11,536 in 2025. Mean exports (market minus Ontario demand) moved between 1,788 and 2,275 MW from 2020 to 2025 with no steady climb. The raw IESO files carry no note about a change in how Ontario Demand is counted, and a search of IESO's published planning documents found no definition change, only that IESO expects data centres, electric vehicles and other large new loads to raise demand ([2026 Annual Planning Outlook](https://ieso.ca/-/media/Files/IESO/Document-Library/planning-forecasts/apo/2026/2026-Annual-Planning-Outlook.pdf), [2025 Demand Forecast Methodology](https://ieso.ca/-/media/Files/IESO/Document-Library/planning-forecasts/apo/2025/Demand-Forecast-Methodology.pdf)). I did not read those documents end to end, so "no definition change" means none was found, not that none exists. The data is consistent with a real rise in baseline demand, but it cannot name the cause.

**Does re-levelling fix it?** `python -m wdp.level_shift` fits the best model once on 2015-2022 and shifts its predictions by a constant: the model's average error over the previous k years (k = 0 is the plain model). The constant only uses demand from before the year being predicted. k was to be chosen on validation years 2020-2022 (model trained on the years before each), then scored once on 2023-2025:

| k (years of past error averaged) | Validation RMSE 2020 / 2021 / 2022 (mean) | Test RMSE 2023 / 2024 / 2025 (all) |
|---|---|---|
| 0 (plain model) | 940 / 751 / 738 (**810**, chosen) | 812 / 1,043 / 1,377 (**1,102**) |
| 1 | 923 / 812 / 763 (833) | 713 / 804 / 860 (795) |
| 2 | 945 / 756 / 849 (850) | 771 / 836 / 949 (855) |

Validation picked the plain model, so by the rule set in advance, re-levelling was not adopted. On the test years re-levelling with k = 1 would have cut RMSE by 28% (1,102 to 795 MW) and the bias in 2025 from +1,150 to +408 MW. The reason validation missed it is that 2020-2022 had no sustained climb: there, last year's error was noise, and adding it made predictions slightly worse. Re-levelling only helps when the level keeps moving the same way, and that can be known only afterwards. So it is not a fix to build in. It is a way to see how much of the 2023-2025 error is the level moving: about 28% of the RMSE. Retraining on later years instead (`python -m wdp.retrain_window`, exploratory: the 4-year window was one try, not chosen on validation) helped less and not consistently. RMSE of the best model, fixed 2015-2022 / all earlier years / last 4 years only:

| Test year | Fixed 2015-2022 | All earlier years | Last 4 years |
|---|---|---|---|
| 2023 | 812 | 812 (same training years) | 843 |
| 2024 | 1,043 | 1,011 | 1,019 |
| 2025 | 1,377 | 1,278 | 1,102 |

The last-4-years window is better only in 2025 and worse in 2023 and about level in 2024, so one good year is not a case for it. Even then, 2025's bias stays at +819 MW (all earlier years: +1,036).

**Re-levelling again, with out-of-sample offsets (`python -m wdp.level_shift_oos`).** A code review found a flaw in the validation above. In each validation year the model was fitted on every earlier year, and the offset came from the model's error over the previous k years, which sit inside its own training data. Those errors are in-sample (the fit has partly absorbed them), so the offset comes out too small, and that could make k = 0 win for the wrong reason. In the test years the same problem touches 2023 only (its offset comes from 2022). So the validation was redone, with the rule fixed before running: for each target year the model is frozen on the years before year - 2, so every offset year (up to two back) is out of sample; all three candidates use that same frozen model and differ only in the offset; k is chosen on 2020-2022 by lowest mean RMSE and scored once on 2023-2025. The frozen models see fewer years (3 for 2020, 6 for 2023), so compare k within a row, not against the main table.

| k | Validation RMSE 2020 / 2021 / 2022 (mean) | Offsets used in validation (MW) | Test RMSE 2023 / 2024 / 2025 (all) |
|---|---|---|---|
| 0 (plain, frozen) | 966 / 788 / 721 (**825**, chosen) | none | 833 / 1,071 / 1,377 (**1,116**) |
| 1 | 953 / 837 / 774 (855) | -30 / -461 / -136 | 721 / 803 / 860 (797) |
| 2 | 975 / 783 / 859 (872) | +18 / -254 / -294 | 777 / 835 / 949 (857) |

- **The choice does not change.** Validation still picks k = 0 (mean 825 against 855 and 872), so the flaw did not decide the earlier result.
- **Why it picks k = 0.** In 2019-2021 the model's error was around zero or below it (the offsets are negative or small), so adding last year's error pushed predictions the wrong way. That matches the earlier reading: there was no sustained climb in the validation years to learn from.
- **In hindsight k = 1 helps on the test years**, cutting RMSE from 1,116 to 797 MW (29%), about what the first version showed (28%). It was not chosen on validation, so it is not adopted, and the headline results are unchanged.
- **The method was checked on synthetic data:** a level jump of 800 MW after the frozen model's training years is recovered exactly (800 MW) by the out-of-sample offset, while the old in-sample offset measures about 400 MW.

**Does cleaning change the answer?** No, not measurably. The cleaning step removed 10 of 96,138 weather rows (all with no temperature) and nothing else. `python -m wdp.raw_vs_clean` runs the same models on cleaned weather and on every downloaded row with no rules applied, reading a missing temperature as 0 C, which is the naive handling:

| Weather input | Hours (train / test) | R-squared (+weather) | RMSE (MW) | Heat slope | Cool slope |
|---|---|---|---|---|---|
| Cleaned | 69,853 / 26,274 | 0.7179 | 1,237.8 | 145.34 | 576.10 |
| Raw (missing read as 0 C) | 69,863 / 26,274 | 0.7178 | 1,238.0 | 145.32 | 576.08 |

The difference is R-squared -0.0001 and RMSE +0.1 MW. The 10 extra hours are all in the training years, so the test hours are identical. A pipeline that just drops rows with no temperature gets exactly the cleaned result. The reason the effect is so small is that ECCC's data for this station was already clean: no sentinel values, out-of-range temperatures or duplicates occurred, and only 0.01% of rows were unusable. This says nothing about other stations or other years. Both paths run the same dbt models, so they get identical calendar and degree columns. The raw path only swaps in a different weather file (`weather_file` in `dbt_project/dbt_project.yml`, dbt target `raw_path`, written to a separate `data/warehouse_raw.duckdb`).

**Which clock for the calendar: fixed EST or Toronto local time?** Fixed EST, kept as the default. `python -m wdp.clock_compare` builds the mart once per `calendar_clock` setting (same 96,127 hours) and scores all four models on the same 26,274 test hours:

| Model | Fixed EST: RMSE (MW) / R-squared | Toronto local: RMSE (MW) / R-squared |
|---|---|---|
| Calendar baseline | 1,836 / 0.379 | 1,842 / 0.375 |
| + month | 1,487 / 0.593 | 1,494 / 0.589 |
| + weather | 1,238 / 0.718 | 1,249 / 0.713 |
| + month + weather | 1,116 / 0.771 | 1,127 / 0.766 |

Fixed EST is slightly better on RMSE and R-squared in all four models (by 6 to 11 MW). Mean absolute error is mixed: Toronto local is 3 MW better for the weather model and 1 to 7 MW worse for the other three. The gap is small, so this is a tie-breaker and not a finding. The two clocks only differ during daylight saving (about March to November), so a small gap is expected. The script rebuilds the default clock when it finishes.

## Ontario weather stations and zone assignment

Toronto alone may not represent a province. This section records how a wider set of stations was chosen, step by step, before any model used them. Nothing here touches the test years.

**Candidates (`scripts/station_coverage.py`).** The ECCC station list was filtered to hourly stations in Ontario with data across 2015-2025 (83 stations), then to those with at least 97% of hours in every year (44), then to one station per site, within 0.06 degrees (40 incl. Toronto City). All 40 were downloaded in full (all fields), raw and untouched, 440 files. The clean step keeps the same 5 fields as before (station, time, temperature, flag, name), so no extra field was needed.

**Quality (`scripts/station_quality.py`).** Rules were set before the run: usable temperatures in at least 97% of hours in every year, no run of identical readings longer than 72 h, at most 1% of hours more than 10 C from the mean of the 3 nearest stations. 35 of 40 pass. Failed: Red Lake A (86.0% in its worst year), Peterborough A (96.2%), Egbert CS (96.8%), Mount Forest (96.99%, a hair under the bar), Moosonee (2.8% of hours far from its neighbours, but its neighbours are 250-300 km away, so that test is weak for it). The bar was kept as set. Cleaning: 3,840,320 rows clean and 3,766 quarantined (all `MISSING_VALUE`, 0.1%). Years in this check are fixed-EST years.

**Zonal demand (`src/wdp/zonal.py`, `clean_zonal`).** IESO's yearly zonal files (10 zones) were downloaded raw. The 2017 file writes dates with slashes, and without normalising them all 8,760 rows had no timestamp (fixed, tested). An hour is quarantined as `ZONE_SUM_MISMATCH` when the 10 zones differ from the Ontario-wide demand (from the cleaned demand file) by more than 5% (`ZONAL_MAX_GAP_SHARE`). Result: 96,265 clean hours, 166 quarantined (0.17%; 60 in 2016, 68 in 2017). **The 5% was chosen after looking at the gap distribution** (zones normally sit within about 0.5%), not before. IESO's own zonal file also disagrees with the Ontario-wide file on 22 hours (up to 9,197 MW); the Ontario-wide file is the reference. In all 22 the problem is the zonal file's own "Ontario Demand" column, not the zones: all 22 are in 2025 (30 Apr to 11 Sep), that column is typically 1,100 to 3,200 MW too high (30 Apr reads 4,598 MW against 13,795), and the 10 zones still add up to the Ontario-wide demand within about 350 MW. Nothing here uses that column (weights and station choice use the zones), so it has no effect on the results. Zone shares of demand in 2015-2022: Toronto 36.9%, Southwest 20.0%, West 10.1%, Northeast 7.8%, Ottawa 6.1%, Essa 6.1%, East 6.1%, Northwest 3.2%, Niagara 3.1%, Bruce 0.5%.

**Which station for which zone (`python -m wdp.zone_stations`).** The mapping of IESO zones to cities could not be verified from IESO sources, so the assignment is data-driven and uses training years only (2015-2022, 69,975 clean zonal hours; 2023 onward is never read). For each zone and each of the 35 passing stations: heating and cooling degrees at 18 C (the dbt `base_temp_c`), weekday x hour x holiday averages removed from both the zone's demand and the degrees, then R-squared of the leftover demand on the two degree columns. Rule fixed before the run: **highest R-squared wins**. Stability (same ranking on 2015-2018 and on 2019-2022 separately) is reported, not used to choose. Full top-5 per zone: `data/zone_station_ranking.csv` (not committed; rerun the command).

| Zone | Share | Station chosen | R-squared | Runner-up (R-squared) | Same pick in both halves? |
|---|---|---|---|---|---|
| Toronto | 36.9% | Toronto City | 0.754 | Toronto Intl A (0.724) | yes |
| Southwest | 20.0% | Toronto City | 0.672 | Toronto Intl A (0.647) | yes |
| West | 10.1% | Toronto City | 0.480 | Toronto Intl A (0.458) | yes |
| Northeast | 7.8% | Sudbury A | 0.712 | Earlton A (0.705) | yes |
| Ottawa | 6.1% | Ottawa CDA RCS | 0.540 | Ottawa Intl A (0.520) | yes |
| Essa | 6.1% | Toronto City | 0.639 | Toronto Intl A (0.628) | yes |
| East | 6.1% | Kingston A | 0.353 | Toronto City (0.344) | yes |
| Northwest | 3.2% | Dryden Regional | 0.6230 | Kenora A (0.6229) | **no** (Dryden / Kenora) |
| Niagara | 3.1% | Toronto City | 0.628 | Toronto Intl A (0.595) | yes |
| Bruce | 0.5% | Goderich | 0.089 | Port Weller (0.089) | **no** (Ottawa CDA / Port Weller) |

**Two assignments, both prepared before any modelling.** To test whether the many Toronto City picks are real or a quirk of the ranking, a second assignment was fixed before looking at it:
- **A (data-driven):** the table above.
- **B (forced spread):** the same, except that a zone other than Toronto whose A pick is Toronto City takes its best-ranked station more than 60 km from Toronto City (`FAR_FROM_TORONTO_KM`). The 60 km was set to exclude Toronto Intl A and Oshawa-type neighbours. No other tuning.

Weights for both are each zone's share of the summed 10-zone demand over the clean training hours (this is 0.3695 for Toronto, a hair different from the 36.9% above, which was averaged per hour). Written to `data/zone_station_assignment.csv` (not committed; rerun `python -m wdp.zone_stations`).

| Zone | Weight | A station (R-squared) | B station (R-squared) | B km from Toronto City |
|---|---|---|---|---|
| Toronto | 0.3695 | Toronto City (0.754) | same | 0 |
| Southwest | 0.2000 | Toronto City (0.672) | Welland-Pelham (0.583) | 78 |
| West | 0.1013 | Toronto City (0.480) | Chatham Kent (0.457) | 265 |
| Northeast | 0.0777 | Sudbury A (0.712) | same | 345 |
| Ottawa | 0.0613 | Ottawa CDA RCS (0.540) | same | 349 |
| Essa | 0.0610 | Toronto City (0.639) | Kingston A (0.588) | 234 |
| East | 0.0608 | Kingston A (0.353) | same | 234 |
| Northwest | 0.0320 | Dryden Regional (0.623) | same | 1,222 |
| Niagara | 0.0310 | Toronto City (0.628) | Welland-Pelham (0.576) | 78 |
| Bruce | 0.0054 | Goderich (0.089) | same | 187 |

B is a stress test, not a claim of what is right. Its picks lose 0.02 to 0.09 R-squared in the four zones it changes (Southwest 0.672 to 0.583, West 0.480 to 0.457, Essa 0.639 to 0.588, Niagara 0.628 to 0.576), and some are geographically odd: Kingston for Essa (about 234 km from Toronto, and Essa is not near Kingston as far as I know, but the zone's location is not verified) and a Niagara-area station for Southwest. The 60 km cut is a blunt tool and I did not tune it.

What to make of it, stated plainly:
- **The data picked Toronto City for 5 of 10 zones** (Toronto, Southwest, West, Essa, Niagara), which together carry 76.2% of demand. So the "10 stations" are really 6 distinct ones: Toronto City, Sudbury A, Ottawa CDA RCS, Kingston A, Dryden Regional, Goderich. The picks outside the Toronto area match geography (Sudbury for Northeast, Ottawa for Ottawa, Kingston for East, Dryden in the Northwest). I did not force a different station for the southern zones. One possible reading is that Toronto City is simply a good proxy for weather over southern Ontario, which is plausible but not tested here.
- **Margins are small.** Within each zone the top two differ by 0.0001 to 0.033 R-squared. Northwest is a coin flip between two stations about 100 km apart (0.6230 vs 0.6229), and the two halves of the training years disagree.
- **Bruce is not well explained by any station** (R-squared 0.09 at best, picks unstable). It is 0.5% of demand, so it is immaterial to the weighted temperature, but its pick means nothing.
- Station choice used R-squared on each station's own available hours (about 69,000-70,000 hours per pair), not a common set of hours.
- This ranks stations by how well they track one zone's demand beyond calendar effects. It says nothing about why.

### Does a weighted multi-station temperature beat Toronto alone? (`python -m wdp.station_compare`)

Three marts from the same dbt models, differing only in the temperature column (dbt var `temperature_source`): `toronto` (as before), `zone_a` and `zone_b` (assignments A and B above, zone-weighted; seed `zone_station_weights`, model `zone_weighted_temp`). The weighted temperature for an hour is the weight-averaged temperature over the stations present; a missing station is re-weighted among the others, and an hour is kept only if the stations present carry at least 90% of the weight (`min_zone_weight`, set before running). That 90% drops 324 hours for A and about 1,750 for B (stations with gaps: Welland-Pelham, Chatham Kent, Kingston), mostly 2015, 2018, 2020 and 2023 for B.

To compare fairly, **every series is fitted and scored on the same hours**: those in all three marts, 94,682 hours (training and test alike), giving **25,864 test hours**. That is fewer than the 26,274 above, so the Toronto-only numbers below differ slightly from the main table (calendar baseline R-squared 0.383 here vs 0.379 there). The split, models and training years are unchanged. The station choice used only 2015-2022; the test years were not seen when stations were picked.

| Model | Toronto only R-squared (RMSE) | Zone A (RMSE) | Zone B (RMSE) |
|---|---|---|---|
| Calendar baseline (no weather, same for all) | 0.383 (1,828) | same | same |
| Calendar + weather | 0.717 (1,237) | 0.723 (1,225) | 0.722 (1,228) |
| Calendar + month + weather | 0.770 (1,117) | 0.774 (1,108) | 0.774 (1,106) |
| Calendar + week + weather | 0.775 (1,103) | 0.779 (1,093) | 0.780 (1,091) |

How much of that could be chance? A paired bootstrap resampling whole test days (2,000 resamples, fixed seed) gives the RMSE difference with a 95% interval. For calendar + week + weather:
- Zone A minus Toronto: **-9.9 MW** [-16.6, -3.0].
- Zone B minus Toronto: -12.0 MW [-23.0, -0.6].
- Zone B minus Zone A: -2.1 MW [-10.1, +5.8], so **A and B are not distinguishable**.
For the other two weather models, A beats Toronto with an interval below zero in both; B's difference is of similar size but its interval includes zero (calendar + weather: -9.3 [-22.5, +5.1]; calendar + month + weather: -11.5 [-22.7, +0.4]). So A is the firmer result, and B's gain over Toronto is only clear for one of the three models.

What this says, plainly:
- **The gain is real but small.** A weighted temperature lowers test RMSE by about 10 MW out of about 1,100 (under 1%) and raises R-squared by about 0.004-0.006. Toronto's temperature already carries most of what a province-wide temperature can add. It does not change the main conclusion (weather explains a lot beyond calendar and season).
- **A and B perform alike**, so the heavy use of Toronto City in A is not hurting; forcing stations apart did not help either. Neither choice can be called better on these data.
- Only one test period is available, and the weights and station picks come from the same 2015-2022 years the models train on, so this does not show the picks would hold in other years.
- This test shows the weighted series fits a little better; it cannot show why.

### Does the weather gain hold when the cut moves? (`python -m wdp.rolling_origin`)

The main results use one cut (train 2015-2022, test 2023-2025). To see whether that is a lucky period, the weather gain was measured again with the cut moved: for each test year 2018-2025, train on every earlier year (2015 up to the year before) and test on that one calendar year. Same models (calendar + week of year, with and without Toronto temperature), same Toronto-only weather, same cut convention (midnight fixed EST).

**Rule fixed before running:** the gain is "stable" if it is positive in every test year and the 2023-2025 values lie inside the range of the earlier years. 2020 is reported but is the pandemic year.

| Test year | Train years | R-squared week | R-squared week + weather | R-squared gain | RMSE week to week + weather (MW) | RMSE reduction | Bias of best model (MW) |
|---|---|---|---|---|---|---|---|
| 2018 | 3 | 0.685 | 0.905 | +0.220 | 1,302 to 714 | 45.1% | +67 |
| 2019 | 4 | 0.752 | 0.913 | +0.161 | 1,128 to 669 | 40.8% | -46 |
| 2020 (pandemic) | 5 | 0.675 | 0.858 | +0.183 | 1,424 to 940 | 33.9% | -452 |
| 2021 | 6 | 0.669 | 0.893 | +0.224 | 1,324 to 751 | 43.3% | -64 |
| 2022 | 7 | 0.739 | 0.898 | +0.159 | 1,180 to 738 | 37.5% | +307 |
| 2023 | 8 | 0.730 | 0.857 | +0.127 | 1,116 to 812 | 27.3% | +414 |
| 2024 | 9 | 0.646 | 0.802 | +0.156 | 1,353 to 1,011 | 25.3% | +693 |
| 2025 | 10 | 0.499 | 0.729 | +0.230 | 1,739 to 1,278 | 26.5% | +1,036 |

**Against the rule:**
- **Positive in every year: yes.** The R-squared gain runs from +0.127 to +0.230.
- **2023-2025 inside the earlier range: no.** The RMSE reduction is 25-27% in 2023-2025 against 34-45% before. The R-squared gain is mixed: 2023 (0.127) and 2024 (0.156) sit just below the earlier range of 0.159-0.224, and 2025 (0.230) just above it. So by the rule as written the gain is not "stable", though it is never small.
- **Probable reason, not tested:** the best model's bias is under +310 MW through 2022 and then +414, +693 and +1,036 MW. The weather model cannot remove an error that has nothing to do with weather, so that error takes a larger share of the total and the percentage gain shrinks. The 2025 R-squared gain is high because the week-only model does especially badly that year (0.499).
- **What it means for the main result:** the weather gain does not look like an artefact of one test period (the cuts overlap in their training years, so they are not independent tests). Its size varies by year (roughly 25-45% RMSE reduction), and it is smallest in the years the level shift affects most. The main result's +0.164 sits inside the yearly range; its -24% RMSE is typical of recent years and low for earlier ones.

**Fixed cut against refitting each year, on the same 2023-2025 hours:**

| Setup | R-squared week | R-squared week + weather | R-squared gain | RMSE with weather | RMSE reduction |
|---|---|---|---|---|---|
| Fixed cut (train 2015-2022 once, the main result) | 0.612 | 0.776 | +0.164 | 1,102 MW | 24.1% |
| Rolling (refit before each year) | 0.626 | 0.797 | +0.171 | 1,051 MW | 26.3% |

Refitting each year gives a slightly lower error (about 51 MW), but not in every year: 2023 is identical, because its rolling training years are the same 2015-2022. The gain comes from 2024 (-32 MW) and 2025 (-99 MW), and it is all in the average error. Splitting each year's error into bias (average error) and the spread left after removing it:

| Year | Fixed: RMSE / bias / spread | Rolling: RMSE / bias / spread |
|---|---|---|
| 2023 | 812 / +414 / 698 | 812 / +414 / 698 |
| 2024 | 1,043 / +742 / 734 | 1,011 / +693 / 736 |
| 2025 | 1,377 / +1,150 / 757 | 1,278 / +1,036 / 749 |

The spread barely changes (734 to 736, 757 to 749), so refitting does not follow the hourly pattern any better. It only moves the average level up, and by little: 50 to 115 MW of a 700 to 1,150 MW average error, because demand keeps climbing. This is consistent with the level shift described under Limitations, but that link is inferred and not isolated here. The fixed cut remains the headline because it was set in advance and is the more conservative of the two.

**With the level shift taken out (`python -m wdp.rolling_no_shift`, a diagnostic).** The reason given above for the smaller 2023-2025 gain was inferred. To test it, in each test year each model's own average error was subtracted from its errors, so both models are scored on the spread of their errors only. **Rule fixed before running:** the level-shift explanation is supported if the 2023, 2024 and 2025 values all lie inside the 2018-2022 range of the same measure.

| Test year | RMSE reduction from weather, as scored | RMSE reduction, average error removed | Week-only bias | Week + weather bias (MW) |
|---|---|---|---|---|
| 2018 | 45.1% | 44.4% | +247 | +67 |
| 2019 | 40.8% | 40.8% | -77 | -46 |
| 2020 (pandemic) | 33.9% | 39.2% | -433 | -452 |
| 2021 | 43.3% | 43.2% | -137 | -64 |
| 2022 | 37.5% | 41.1% | +312 | +307 |
| 2023 | 27.3% | 36.2% | +221 | +414 |
| 2024 | 25.3% | 40.9% | +530 | +693 |
| 2025 | 26.5% | 43.8% | +1,115 | +1,036 |

- **Against the rule: not supported, narrowly.** The 2018-2022 range without the average error is 39.2% to 44.4%. 2024 (40.9%) and 2025 (43.8%) are inside it. 2023 (36.2%) is 3 points below it.
- **Most of the drop goes away.** With the average error removed, the reduction in 2023-2025 is 36-44% instead of 25-27%, close to the earlier years' 39-44%. So the level shift accounts for most of the smaller gain in 2024 and 2025. It does not account for all of 2023.
- **2023 is not explained here.** Its week-only model had a smaller average error (+221 MW) than the weather model (+414 MW), so the weather model's extra bias takes a larger share. I did not test why. One year is also within normal year-to-year variation, and no intervals were calculated, so I would not read 3 points as a clear departure.
- **This is a diagnostic, not a result to quote.** Subtracting a year's own average error uses that year's actual demand, which a forecast never has. It says what the weather gain looks like with the level fixed. It does not say a model could reach it.

**Intervals on the yearly gains (`python -m wdp.rolling_intervals`).** For each test year, whole days were resampled with replacement (2,000 times, fixed seed) and the gain recomputed each time. **Rule fixed before running:** 2023's shortfall in the average-removed gain counts as within noise if its interval overlaps the 2018-2022 range (39.2% to 44.4%).

| Test year | RMSE reduction as scored (95% interval) | RMSE reduction, average error removed (95% interval) |
|---|---|---|
| 2018 | 45.1% (41.5 to 48.4) | 44.4% (40.8 to 47.5) |
| 2019 | 40.8% (37.6 to 43.7) | 40.8% (37.5 to 43.7) |
| 2020 (pandemic) | 33.9% (29.9 to 37.6) | 39.2% (35.1 to 42.6) |
| 2021 | 43.3% (39.9 to 46.5) | 43.2% (39.5 to 46.4) |
| 2022 | 37.5% (33.9 to 40.9) | 41.1% (37.9 to 44.1) |
| 2023 | 27.3% (21.8 to 32.2) | 36.2% (31.1 to 40.8) |
| 2024 | 25.3% (21.1 to 29.0) | 40.9% (37.7 to 43.9) |
| 2025 | 26.5% (22.3 to 30.3) | 43.8% (40.1 to 47.4) |

- **2023's shortfall is within noise, by the rule.** Its average-removed interval (31.1 to 40.8) overlaps the 2018-2022 range (39.2 to 44.4). The earlier "not supported" verdict rested on a 3-point gap that a different sample of 2023's days could have closed. It does not show that the level-shift explanation fails in 2023, and it does not show that it holds there either.
- **The drop as scored is more than noise.** The 2023-2025 intervals as scored (top end 32.2%) lie below the lowest earlier year's value (33.9%, 2020). The weather gain really is smaller in those years before the average error is removed, which is consistent with the level-shift explanation.
- **What the intervals cover:** which days of that one year were sampled. They do not cover the uncertainty in the fitted models or how much gains differ from year to year, so they are narrower than the true uncertainty.

Limits of this check: the training window grows from 3 to 10 years, so early cuts have less data; each year is one sample and the cuts overlap in their training data, so they are not independent tests; the intervals given above cover only which days were sampled; it uses Toronto temperature, not the weighted multi-station series.

## Limitations

- Explanatory power, not causation. These scores say how well a model fits unseen years, not why demand moves.
- Season is separated by month, and checked with week of year (see Results). Both are stand-ins: daylight hours, the school year and industrial schedules change within a week or month too, so a small part of the weather gain may still be seasonal. The month and calendar effects are added together, not allowed to interact.
- The main results use one city's weather for a whole province. Demand is province-wide (`ontario_demand_mw`) and the main tables use one Toronto station. A zone-weighted multi-station temperature was tested (see above) and lowered test RMSE by only about 10 MW (under 1%), so Toronto is a good stand-in for the 2023-2025 test period (one period only), but the zone-to-station mapping is data-driven, not verified against IESO's own zone boundaries.
- One station (Toronto City). 304 of 96,432 hours (0.3%) have no clean temperature and are not in the model.
- Holidays are the 9 statutory Ontario holidays on their actual dates. Civic Holiday, Easter Monday and weekend substitute days are not flagged, and nearby "bridge" days are not either.
- 2020 (the pandemic) stays in the training years and is not treated specially.
- The 2026 demand (8,089 hours at the 2026-12-04 pull) is not used because there is no 2026 weather.
- **Demand level shift, accepted as a limit and not fitted away.** Demand has run above the model's expectation since 2022, by +414 MW on average in 2023, +742 in 2024 and +1,150 in 2025 for the best model, and the model (trained on 2015-2022) cannot know that. This is about half of the best model's remaining squared error (26% in 2023, 51% in 2024, 70% in 2025). The cause is not in these data. Re-levelling with the previous year's error would have cut test RMSE by 28%, but it was not chosen on validation years and only works if the climb continues, so it is not used. All reported scores include this error, so the weather gain is measured against a model that is already off by the shift. Read the test-year scores as 'on years after the training window', not as a forecast of any later year.

## Not done

What is left undone, in the order I would take it. Everything else in this project's plan is finished and documented above.

- **Season by daylight hours or an annual smooth curve** instead of week of year. Week of year is done and shrank the weather gain beyond season from +0.178 to +0.164.
- **More weather than one temperature per zone** (humidity, wind), or other zone weights such as population.
- **Intervals that include the fitted models and year-to-year variation.** The current intervals cover which days were sampled only.
- **The level shift.** It is kept as a stated limitation, not corrected (see Limitations). The validation of re-levelling was redone with out-of-sample offsets and chose the same thing (see "Re-levelling again"), so that caveat is closed. Not done: any correction that would be validated before use, for example a trend term.
- **Generating `config.ECCC_STATIONS`** from the coverage output. A check now fails the run if they disagree, but the list is still a hand-kept copy because its folder names are chosen by hand.
- **Point-in-time snapshots.** Not needed so far: the only revision seen is the newest IESO hour (assumption 5), which no model uses.

## Licence

The code, tests and documentation in this repository are released under the MIT licence (see `LICENSE`): you may use, copy, modify and share them, keeping the copyright notice. The licence covers this repository only. It does not cover the ECCC or IESO data the pipeline downloads, which is not in the repository and is subject to those organisations' own terms; those terms were not checked here, so check them before redistributing any of the data.

## Reproducibility, checks and data

The detail behind the quick start: how the runner works, how the results were checked, where the data lives, and what the CI covers. It is a record of what was run and when; the findings are above.

### Run it

```bash
python -m venv .venv && source .venv/bin/activate
make setup      # installs polars, duckdb, dbt-duckdb, pytest
make test       # unit tests first
                # (GitHub Actions runs the same unit tests on every push, plus a dbt build on synthetic data: .github/workflows/tests.yml)
make all
```

**Dependencies.** `pyproject.toml` declares each direct dependency with a range (the major versions this project was run with; PyYAML is now declared, it was only arriving through dbt). `requirements.lock` lists the exact versions of everything installed when the results in this README were produced (`pip install -r requirements.lock`, then `pip install --no-deps -e .`). Checked on 2026-12-04 in a fresh virtual environment on Windows: the lock installs, `pip check` reports no broken requirements, dbt imports, and the unit tests passed (86 then; the suite has 107 now). Not checked: other operating systems, or the full pipeline from the fresh environment (only the unit tests were run). GitHub Actions still installs from `pyproject.toml` (newest versions inside the ranges), so it also tells us if a new release breaks the tests.

The steps are defined once, in `src/wdp/run_all.py`, and run in order with plain Python, so `make` is optional: `python -m wdp.run_all` (everything), `--list` (the steps), `--skip-network` (everything except the downloads), `--from clean-data`, `--only analysis,crosscheck`, `--dry-run`. It stops at the first failing step. The Makefile targets just call it. The order is: `ingest-eccc` and `ingest-ieso` (all 40 ECCC stations about 4 GB, Ontario-wide demand, the 10 zonal files), `station-coverage`, `check-stations` (fails if `config.ECCC_STATIONS` differs from the coverage output), `clean-data`, `profile`, `dbt`, `station-quality`, `zone-stations` (regenerates the dbt seed `zone_station_weights.csv`), `check-seed` (fails if the regenerated seed differs from the committed one, meaning the station picks changed and need review), `dbt-zone-a`, `dbt-zone-b`, `crosscheck`, the twelve analysis modules, then `manifest`. The last step writes `data/run_manifest.json`: the git commit (and any uncommitted files), package versions, the size and SHA-256 of every raw file the cleaning step read (newest pull of each), rows per stage (clean, quarantine, and hours in each dbt mart), and the hash of the seed and of `model_results.json`. It lets a result be traced to the exact inputs; it is not a lock, and nothing yet compares one manifest with another.

**Rebuilt from a fresh clone (2026-12-04).** The repository was cloned from GitHub into an empty folder (commit `5926604`; it was `332a48f` when the run was made, before a history rewrite that changed one author email and so every commit hash), a new virtual environment was built from `requirements.lock` (`pip check` clean, 97 unit tests pass), the existing raw files were linked in read-only, `station-coverage` was run (its output is byte-identical to the original), and `python -m wdp.run_all --skip-network` was run: all 21 steps exited 0 in about 3 minutes, including `check-seed` (the regenerated dbt seed equals the committed one) and all dbt checks (40 of 40 on each of three targets). The new `model_results.json` matches the original on all 1,064 values compared, to within 3.4e-13. The input file hashes, row counts at every stage, seed hash and package versions in `run_manifest.json` are identical. The check also found that `wdp.clock_compare` was not a runner step, so a full run never regenerated the clock table; it is now step `clock-compare` and was run in the clone (same numbers). Not covered: another operating system (Windows only), the three download steps in the clone beyond `station-coverage` (they were run for real in the original folder on 2026-12-04, see above), and a run with the raw data re-downloaded rather than linked. The unit tests cover the step order, selection and stop-on-failure. The three download steps were run for real the same day in the original folder (`ingest-eccc` 802 s, `ingest-ieso` 17 s, `station-coverage` 11 s, all exit 0). They added a second pull of every file without touching the first (raw files went from 465 to 929), and the pipeline re-run on the new pulls gave the same results to within 1e-9, with cleaning using the newest pull only. The runner now has 27 steps (24 without the downloads). The 40 stations in `config.ECCC_STATIONS` match the station-coverage output exactly. The list is still a hand-kept copy, but the `check-stations` step compares it with the coverage output on every run and stops with the differences if they disagree (it never edits either one; checked by passing it a list with one station removed and one invented). `make` is not installed on the Windows machine this was developed on, so the Makefile itself has never been executed; it only forwards to the runner.


### How to verify it

Every check below was run on 2026-12-04. The first three run anywhere; the rest need the raw files in `data/raw/` (about 4 GB for the newest pulls, see "Where the data lives").

| What it checks | How to run it | Passing looks like |
|---|---|---|
| The code's own logic (cleaning rules, time conversion, models, bootstrap, runner order) | `python -m pytest -q` | All pass (107 on 2026-12-04). GitHub Actions runs this on every push. |
| The dbt SQL and its tests on well-formed data | `python -m wdp.ci_fixture`, then in `dbt_project/`: `dbt build --profiles-dir . --target ci --select +hourly_demand_weather --indirect-selection cautious --vars "{clean_dir: ../data/ci_fixture, weather_file: ../data/ci_fixture/weather.parquet}"` | 32 checks pass. This is the second CI job. The data is synthetic, so it checks the SQL, not any number in this README. |
| The environment | `pip install -r requirements.lock`, then `pip install --no-deps -e .`, then `pip check` | "No broken requirements found". |
| The whole pipeline, from a clean checkout | clone the repo, build the environment above, put the raw files in `data/raw/`, then `python -m wdp.run_all --skip-network` (run `python -m wdp.run_all --only station-coverage` first, which is a short download) | Every step exits 0 (21 steps in about 3 minutes when this was run on 2026-12-04; the runner has since gained `check-readme`). |
| The results are the same as the ones in this README | compare `data/model_results.json` from two runs | Every value within about 1e-9. The 2026-12-04 fresh-clone run matched on 1,064 values (largest difference 3.4e-13). |
| The inputs are the same | compare `data/run_manifest.json` from two runs | The SHA-256 of every raw file, the row counts at each stage, and the package versions are identical. |
| The station choices have not drifted | runs inside the pipeline: `check-seed` (the dbt seed regenerated from the data equals the committed one) and `check-stations` (`config.ECCC_STATIONS` equals the coverage output) | Both exit 0. If the data changes enough to change a pick, they stop the run so the change is reviewed. |
| No row is lost in cleaning | runs inside `clean-data` | Rows in = clean + quarantined, or the step raises an error. |
| The README's figures are current | `python -m wdp.check_readme` (the last runner step; needs `model_results.json` and `run_manifest.json`) | "README.md contains all 81 figures checked against the latest results". Otherwise it lists each figure that differs. It never edits the README. |

**Not automated.**
- **Part of the README numbers.** `check-readme` covers the 81 figures that come from `model_results.json` and the run manifest: the results tables, slopes, raw-vs-clean, clock, error tables, level-shift, station comparison, rolling checks, retraining and the main row counts. It does not cover the station and zone tables, zone shares, the data dictionary ranges, the assumptions about the raw files, or any prose. Those (about 60 more values) were checked by hand on 2026-12-04 with scripts that were not kept, and should be checked again after a new pull of the data. That hand check found one non-reproducible table (since fixed) and several stale counts.
- **Revisions in the source data.** The comparison of two pulls (assumption 5) was done once, by hand. Nothing repeats it, and nothing compares one manifest with another automatically.
- **Other systems.** Everything has been run on one Windows machine. The CI jobs run on Linux, but they cover only the unit tests and the dbt build on synthetic data.


### Where the data lives

Everything under `data/` is git-ignored (so are the `.duckdb` files). The repository holds code, the dbt seed and this README only. Sizes as of 2026-12-04:

| Path | Size | What it is | Can it be rebuilt? |
|---|---|---|---|
| `data/raw/eccc/` | 8.0 GB (880 files, 40 stations) | ECCC JSON, one file per station and year, one folder per station | **Only partly.** A re-download gives ECCC's data as of that day. If ECCC changes a past value, the old value survives only in the saved pull. No revision seen so far (assumption 5). |
| `data/raw/ieso/`, `data/raw/ieso_zonal/` | 6 MB and 14 MB | IESO yearly demand and zonal CSVs | Same: re-downloadable, but only as IESO publishes them now. IESO revised its newest hour once (assumption 5). |
| `data/clean/`, `data/quarantine/` | 30 MB and 40 KB | typed Parquet, with `reject_reason` in quarantine | Yes: `python -m wdp.run_all --only clean-data` from the raw files. |
| `data/warehouse*.duckdb` | about 13 MB each, four files | dbt output (Toronto, zone A, zone B, raw-weather path) | Yes: the `dbt`, `dbt-zone-a`, `dbt-zone-b` and `raw-vs-clean` steps. |
| `data/model_results.json`, `run_manifest.json`, CSVs, `profile_report.md` | under 100 KB each | results and the record of what produced them | Yes, from the steps above. |

- **Why raw is twice the size it needs to be.** Every download is kept with its `received_at` in the file name and is never overwritten. After the second full pull on 2026-12-04, each ECCC file exists twice. Cleaning reads only the newest pull of each (440 ECCC files, 4.3 GB, plus 12 IESO and 11 zonal files), and the run manifest records the size and SHA-256 of exactly those. The older pulls are 3.7 GB of extra copies that exist for revision checks.
- **Every full download adds about 4 GB.** `ingest-eccc` takes about 13 minutes. Re-running it only when a revision check is wanted keeps the folder from growing without bound. Nothing deletes old pulls, by design; removing them is a manual decision.
- **Backup.** The raw folder is the one thing that is not reproducible, and it is not backed up by git. It lives on one laptop. If the raw files are lost, the code can re-download current data, but the project would lose the exact inputs behind the published numbers, and only the manifest's hashes would show they had changed.
- **Dropped on purpose.** The per-row demand and weather data is not committed because of its size and because it is public data that can be re-fetched. The project's own outputs worth keeping (`zone_station_weights.csv`) are small and are committed.

**dbt in CI (2026-12-04).** The second GitHub Actions job (`dbt-fixture`) runs `python -m wdp.ci_fixture` and then `dbt build` for the Toronto mart on that output, target `ci`. The fixture is **synthetic**: a formula (no randomness) for temperature and demand at the Toronto station for every hour of 2015-2025, labelled `SYNTHETIC` in its columns and written to `data/ci_fixture/`, never to `data/clean`. It exists so the SQL and its 32 checks (calendar anchors, holidays, joins, ranges, uniqueness) run on every push without the real data. It says nothing about the real data or any number in this README. The zone-weighted models are not built in CI (they need the other stations picked for the zones: 6 distinct stations in assignment A and 8 in B, while the fixture holds Toronto City only). Checked locally with the same commands: all 32 checks pass, the mart has all 96,432 hours, and a copy of the fixture with one demand value set to 99,999 MW fails the build (`assert_demand_in_range`). Not checked: the job on GitHub itself, which needs a push.
