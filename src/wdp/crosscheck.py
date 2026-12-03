"""Compute daily mean temperature two ways (Polars and DuckDB SQL) and diff them."""
import duckdb
import polars as pl

from . import config


def main() -> None:
    path = str(config.CLEAN / "weather.parquet")

    pl_daily = (
        pl.read_parquet(path)
        .group_by(["station_id", pl.col("utc_ts").dt.truncate("1d").dt.strftime("%Y-%m-%d").alias("day")])
        .agg(pl.col("temp_c").mean().alias("mean_polars"))
    )

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    sql_daily = con.execute(
        f"""
        select station_id,
               strftime(date_trunc('day', utc_ts), '%Y-%m-%d') as day,
               avg(temp_c) as mean_sql
        from read_parquet('{path}')
        group by 1, 2
        """
    ).pl()

    joined = pl_daily.join(sql_daily, on=["station_id", "day"], how="full", coalesce=True)
    missing = joined.filter(pl.col("mean_polars").is_null() | pl.col("mean_sql").is_null()).height
    max_diff = joined.select((pl.col("mean_polars") - pl.col("mean_sql")).abs().max()).item()
    print(f"days compared: {joined.height:,}; days in only one result: {missing}; max abs diff: {max_diff}")
    if missing or (max_diff is not None and max_diff > 1e-9):
        raise SystemExit("CROSS-CHECK FAILED")
    print("CROSS-CHECK PASSED")


if __name__ == "__main__":
    main()
