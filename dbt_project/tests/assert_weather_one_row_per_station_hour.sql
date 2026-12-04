-- Singular test: returns (station, hour) pairs that appear more than once, which would multiply
-- demand rows in the join. Cleaning rejects duplicate (station, timestamp); this checks the
-- hourly key the mart actually joins on.
select station_id, hour_start_utc, count(*) as n_rows
from {{ ref('stg_weather') }}
group by station_id, hour_start_utc
having count(*) > 1
