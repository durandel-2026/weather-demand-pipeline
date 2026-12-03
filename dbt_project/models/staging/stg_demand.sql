select
    hour_start_utc,
    ontario_demand_mw,
    market_demand_mw
from read_parquet('{{ var("clean_dir") }}/demand.parquet')
