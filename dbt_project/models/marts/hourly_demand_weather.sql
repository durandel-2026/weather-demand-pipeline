-- One row per demand hour, with Toronto temperature and calendar features.
-- Inner join on purpose: hours without weather are excluded here and counted in the README.
-- Calendar features use fixed EST (UTC-5) to match how IESO labels its hours. The UTC->EST shift is
-- written ONCE, as est_ts in the demand CTE below; every calendar column derives from it.
-- is_holiday: the EST calendar date is an Ontario statutory holiday (seed ontario_holidays).

with weather as (
    select hour_start_utc, avg(temp_c) as temp_c
    from {{ ref('stg_weather') }}
    where station_id = '{{ var("primary_station") }}'
    group by 1
),

demand as (
    select
        *,
        (hour_start_utc at time zone 'UTC') - interval 5 hour as est_ts  -- naive EST wall clock
    from {{ ref('stg_demand') }}
)

select
    d.hour_start_utc,
    d.ontario_demand_mw,
    d.market_demand_mw,
    w.temp_c,
    greatest({{ var("base_temp_c") }} - w.temp_c, 0) as heating_degrees,
    greatest(w.temp_c - {{ var("base_temp_c") }}, 0) as cooling_degrees,
    extract(hour from d.est_ts) as est_hour,
    dayofweek(d.est_ts) as est_dow,
    extract(month from d.est_ts) as est_month,
    cast(d.est_ts as date) as est_date,
    h.holiday_date is not null as is_holiday
from demand d
join weather w using (hour_start_utc)
left join {{ ref('ontario_holidays') }} h
    on h.holiday_date = cast(d.est_ts as date)
