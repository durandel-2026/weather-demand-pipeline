# Project rules for Claude

This repo is a portfolio data engineering project: a validated pipeline joining ECCC Toronto weather and IESO Ontario hourly demand. Read `README.md` first for the question, pipeline steps and open assumptions.

## Working style
- Work in small steps. One change per commit, and say what you ran to check it.
- Run `python -m pytest -q` before and after changes. Do not claim something works unless you ran it.
- If a package is missing or the network blocks a download, say so plainly. Do not fake data to get past it.
- Keep code readable for someone who must explain it in an interview. Prefer simple over clever.

## Data engineering rules
- Never drop rows silently. Anything failing validation goes to quarantine with a `reject_reason` from `src/wdp/rules.py`.
- Raw files are never edited or overwritten. Every pull is saved with a `received_at` timestamp.
- All joins happen on UTC hour starts. Time conversion lives only in `src/wdp/timeutil.py`.
- Validation thresholds live only in `src/wdp/rules.py`. Keep `dbt_project/tests/` ranges in step with it.
- Use explicit types when writing Parquet.
- Do not guess ECCC flag meanings or IESO file layouts. Check real files, then update `README.md` ("Assumptions to verify").

## Analysis rules
- Time-based train/test split only. No random shuffling.
- No fancy models until the calendar baseline (hour, weekday, holiday) is beaten by a simple weather model.
- Claim explanatory power only, never causation. No "alpha" or "trading signal" language.
- Report how much data cleaning changes the result (raw vs cleaned weather).

## Stack
Python, Polars, Parquet, DuckDB, dbt (dbt-duckdb), pytest. Run `make test`, `make all`.
