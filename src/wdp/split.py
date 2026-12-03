"""The one train/test split. Time-based only: every training hour is earlier than
every test hour. The cut date lives in config.TEST_START_UTC."""
import polars as pl

from . import config


def time_split(df: pl.DataFrame, ts_col: str = "hour_start_utc"):
    """Return (train, test). Hours before the cut are train, hours at or after are test."""
    train = df.filter(pl.col(ts_col) < config.TEST_START_UTC)
    test = df.filter(pl.col(ts_col) >= config.TEST_START_UTC)
    if train.height + test.height != df.height:
        raise ValueError("split lost rows (null timestamps?)")
    if train.height == 0 or test.height == 0:
        raise ValueError("split produced an empty train or test set")
    return train, test
