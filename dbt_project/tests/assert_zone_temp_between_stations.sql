-- Singular test: returns rows that FAIL. A weighted average must lie between the coldest and warmest
-- station temperature of that hour (among the assigned stations), and the weight present must be in (0, 1].
with station_hour as (
    select station_id, hour_start_utc, avg(temp_c) as temp_c
    from {{ ref('stg_weather') }}
    group by 1, 2
),
bounds as (
    select w.assignment, s.hour_start_utc, min(s.temp_c) as lo, max(s.temp_c) as hi
    from {{ ref('zone_station_weights') }} w
    join station_hour s using (station_id)
    group by 1, 2
)
select z.assignment, z.hour_start_utc, z.temp_c, b.lo, b.hi, z.available_weight
from {{ ref('zone_weighted_temp') }} z
join bounds b using (assignment, hour_start_utc)
where z.temp_c < b.lo - 1e-9 or z.temp_c > b.hi + 1e-9
   or z.available_weight <= 0 or z.available_weight > 1.001
