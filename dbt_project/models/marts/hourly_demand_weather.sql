-- One row per demand hour, with Toronto temperature and calendar features.
-- Inner join on purpose: hours without weather are excluded here and counted in the README.
-- Calendar features use the clock chosen by var calendar_clock (dbt_project.yml):
--   fixed_est (default): UTC-5 all year, how IESO labels its hours.
--   toronto: America/Toronto local time, which moves with daylight saving.
-- The UTC -> calendar clock shift is written ONCE, as est_ts in the demand CTE below; every
-- calendar column derives from it. (The column names say est_ for both clocks.)
-- is_holiday: the EST calendar date is an Ontario statutory holiday (seed ontario_holidays).

-- Temperature comes from var temperature_source: toronto (default) or zone_a / zone_b
-- (the weighted series in zone_weighted_temp). Everything else in this model is identical.
with weather as (
{% if var('temperature_source') == 'toronto' %}
    select hour_start_utc, avg(temp_c) as temp_c
    from {{ ref('stg_weather') }}
    where station_id = '{{ var("primary_station") }}'
    group by 1
{% elif var('temperature_source') in ['zone_a', 'zone_b'] %}
    select hour_start_utc, temp_c
    from {{ ref('zone_weighted_temp') }}
    where assignment = '{{ var("temperature_source")[-1] }}'
{% else %}
    {{ exceptions.raise_compiler_error("temperature_source must be toronto, zone_a or zone_b") }}
{% endif %}
),

demand as (
    select
        *,
{% if var('calendar_clock') == 'fixed_est' %}
        (hour_start_utc at time zone 'UTC') - interval 5 hour as est_ts  -- naive fixed-EST wall clock
{% elif var('calendar_clock') == 'toronto' %}
        hour_start_utc at time zone 'America/Toronto' as est_ts  -- naive Toronto wall clock
{% else %}
        {{ exceptions.raise_compiler_error("calendar_clock must be fixed_est or toronto") }}
{% endif %}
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
    least((dayofyear(d.est_ts) - 1) // 7 + 1, 52) as est_week,  -- days 1-7 = week 1; day 365/366 folded into 52
    cast(d.est_ts as date) as est_date,
    h.holiday_date is not null as is_holiday
from demand d
join weather w using (hour_start_utc)
left join {{ ref('ontario_holidays') }} h
    on h.holiday_date = cast(d.est_ts as date)
