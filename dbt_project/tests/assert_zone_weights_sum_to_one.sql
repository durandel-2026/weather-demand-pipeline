-- Singular test: returns rows that FAIL. Each assignment's zone weights must sum to 1 (to rounding)
-- and cover all 10 zones.
select assignment, sum(weight) as total, count(*) as zones
from {{ ref('zone_station_weights') }}
group by 1
having abs(sum(weight) - 1) > 0.001 or count(*) != 10
