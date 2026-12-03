select
    station_id,
    utc_ts as obs_ts_utc,
    date_trunc('hour', utc_ts) as hour_start_utc,
    temp_c,
    temp_flag
from read_parquet('{{ var("clean_dir") }}/weather.parquet')
