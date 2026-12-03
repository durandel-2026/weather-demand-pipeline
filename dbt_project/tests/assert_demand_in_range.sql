-- Singular test: returns rows that FAIL. Keep the range in step with src/wdp/rules.py.
select *
from {{ ref('hourly_demand_weather') }}
where ontario_demand_mw < 5000 or ontario_demand_mw > 30000
