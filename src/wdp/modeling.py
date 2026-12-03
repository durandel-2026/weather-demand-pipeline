"""Shared pieces for the analysis: load the mart, score predictions, calendar baseline.

Explanatory power only. These numbers say how much of the hour-to-hour variation in
demand a model accounts for on years it has not seen. They say nothing about causes.
"""
import duckdb
import polars as pl

from . import config

TARGET = "ontario_demand_mw"
CALENDAR_KEYS = ["est_dow", "est_hour", "is_holiday"]  # est_dow: Sunday=0 (DuckDB)


def load_mart() -> pl.DataFrame:
    """hourly_demand_weather from the dbt warehouse, with timestamps read as UTC."""
    con = duckdb.connect(str(config.DATA / "warehouse.duckdb"), read_only=True)
    con.sql("SET TimeZone='UTC'")  # Python would otherwise show Toronto time, and merge the repeated hour
    return con.sql("select * from hourly_demand_weather order by hour_start_utc").pl()


def score(actual: pl.Series, predicted: pl.Series) -> dict:
    """RMSE and MAE in MW, and R-squared against the mean of `actual` (the test years)."""
    err = actual - predicted
    sse = float((err ** 2).sum())
    sst = float(((actual - actual.mean()) ** 2).sum())
    return {
        "rows": actual.len(),
        "rmse_mw": (sse / actual.len()) ** 0.5,
        "mae_mw": float(err.abs().mean()),
        "r2": 1 - sse / sst,
    }


def fit_calendar_baseline(train: pl.DataFrame) -> dict:
    """Average demand per (weekday, hour, holiday), plus fallbacks. Training rows only."""
    return {
        "full": train.group_by(CALENDAR_KEYS).agg(pl.col(TARGET).mean().alias("pred_full")),
        "coarse": train.group_by(["est_dow", "est_hour"]).agg(pl.col(TARGET).mean().alias("pred_coarse")),
        "overall": float(train[TARGET].mean()),
    }


def predict_calendar_baseline(model: dict, df: pl.DataFrame) -> pl.DataFrame:
    """Add `pred` (and `used_fallback`) to df. A weekday/hour/holiday combination never seen
    in training falls back to the weekday/hour average, then to the overall average."""
    out = (
        df.join(model["full"], on=CALENDAR_KEYS, how="left")
        .join(model["coarse"], on=["est_dow", "est_hour"], how="left")
    )
    return out.with_columns(
        pl.coalesce("pred_full", "pred_coarse", pl.lit(model["overall"])).alias("pred"),
        pl.col("pred_full").is_null().alias("used_fallback"),
    ).drop("pred_full", "pred_coarse")


def add_calendar_features(df: pl.DataFrame, ts_col: str = "hour_start_utc") -> pl.DataFrame:
    """est_hour, est_dow (Sunday=0) and is_holiday from a UTC hour start, in Python.

    The dbt mart computes the same columns in SQL. This copy exists only for the raw-vs-clean
    comparison, which needs them for hours that are not in the mart. raw_vs_clean.py checks it
    against the mart on every mart row before using it.
    """
    holidays = pl.read_csv(config.ROOT / "dbt_project" / "seeds" / "ontario_holidays.csv",
                           try_parse_dates=True)["holiday_date"]
    est = pl.col(ts_col) - pl.duration(hours=5)  # IESO's fixed-EST clock
    return df.with_columns(
        est.dt.hour().cast(pl.Int64).alias("est_hour"),
        (est.dt.weekday() % 7).cast(pl.Int64).alias("est_dow"),  # polars Mon=1..Sun=7 -> Sun=0
        est.dt.date().is_in(holidays.implode()).alias("is_holiday"),
    )


def add_degrees(df: pl.DataFrame, temp_col: str = "temp_c") -> pl.DataFrame:
    """heating_degrees / cooling_degrees around config.BASE_TEMP_C, as in the dbt mart."""
    return df.with_columns(
        (config.BASE_TEMP_C - pl.col(temp_col)).clip(lower_bound=0).alias("heating_degrees"),
        (pl.col(temp_col) - config.BASE_TEMP_C).clip(lower_bound=0).alias("cooling_degrees"),
    )


def add_est_month(df: pl.DataFrame, ts_col: str = "hour_start_utc") -> pl.DataFrame:
    """est_month (1-12) from a UTC hour start, on IESO's fixed-EST clock.
    The dbt mart has no month column; this is the one place it is computed."""
    return df.with_columns(
        (pl.col(ts_col) - pl.duration(hours=5)).dt.month().cast(pl.Int64).alias("est_month")
    )
