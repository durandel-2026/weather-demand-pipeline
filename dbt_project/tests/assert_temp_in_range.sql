-- Singular test: returns rows that FAIL. Keep the range in step with src/wdp/rules.py.
select *
from {{ ref('hourly_demand_weather') }}
where temp_c < -50 or temp_c > 45
