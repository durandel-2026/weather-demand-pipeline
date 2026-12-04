-- Singular test: returns rows that FAIL.
-- Heating and cooling degrees come from one base temperature, so they can never both be above
-- zero, and heating minus cooling must equal base - temperature. Replaces the Python degree test.
select hour_start_utc, temp_c, heating_degrees, cooling_degrees
from {{ ref('hourly_demand_weather') }}
where (heating_degrees > 0 and cooling_degrees > 0)
   or heating_degrees < 0 or cooling_degrees < 0
   or abs((heating_degrees - cooling_degrees) - ({{ var("base_temp_c") }} - temp_c)) > 1e-9
