-- Singular test: returns rows that FAIL.
-- ECCC observations are on the hour, so rounding to the hour must not move them.
-- If it does, the database session time zone is not UTC: date_trunc then works in
-- local time, and the repeated 01:00 hour each November collapses two UTC hours into
-- one. That silently drops weather/demand matches. All joins must be on UTC hours.
select *
from {{ ref('stg_weather') }}
where hour_start_utc != obs_ts_utc
