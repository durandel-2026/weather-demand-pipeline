-- Weighted temperature per hour for each station assignment (seed zone_station_weights).
-- For each hour: sum(weight * temperature) / sum(weight) over the stations that have a clean
-- temperature that hour, so a missing station is re-weighted among the others. An hour is kept
-- only if the stations present carry at least var min_zone_weight of the total weight (else
-- the hour has no weighted temperature and drops out of the mart, counted in the README).
-- Several zones can share a station (e.g. Toronto City); its temperature then counts once per zone.
with station_hour as (
    select station_id, hour_start_utc, avg(temp_c) as temp_c
    from {{ ref('stg_weather') }}
    group by 1, 2
)

select
    w.assignment,
    s.hour_start_utc,
    sum(w.weight * s.temp_c) / sum(w.weight) as temp_c,
    sum(w.weight) as available_weight
from {{ ref('zone_station_weights') }} w
join station_hour s using (station_id)
group by 1, 2
having sum(w.weight) >= {{ var("min_zone_weight") }}
