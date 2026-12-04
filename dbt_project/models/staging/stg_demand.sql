select
    hour_start_utc,
    ontario_demand_mw,
    market_demand_mw
from {{ source('clean', 'demand') }}
