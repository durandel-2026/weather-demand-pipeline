-- Singular test: returns rows that FAIL.
-- Each year 2015-2025 has 9 holidays, and the mart covers every EST day of those years,
-- so 9 distinct holiday days per year must be flagged. A different number means the
-- holiday join dropped days (for example a date or time-zone mismatch).
with flagged as (
    select
        year(cast((hour_start_utc at time zone 'UTC') - interval 5 hour as date)) as yr,
        count(distinct cast((hour_start_utc at time zone 'UTC') - interval 5 hour as date)) as holiday_days
    from {{ ref('hourly_demand_weather') }}
    where is_holiday
    group by 1
)
select * from flagged where holiday_days != 9
