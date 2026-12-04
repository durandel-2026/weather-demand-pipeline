"""Calendar + season: the baseline with a season effect (month or week of year) added.

Why: temperature moves with the season, so a weather model partly picks up "it is winter"
rather than "it is cold". To see what weather adds beyond season, the comparison model must
already know the season. The season is a mart column: est_month (12 values, the default)
or est_week (52 values, a finer season).

    demand = cell effect (weekday, hour, holiday) + season effect

Two sets of averages that overlap, fitted together by alternating: subtract the cell
averages, then the season averages, and repeat until nothing changes. Training rows only.
No extra libraries. Explanatory power only, no causal claim.
"""
import polars as pl

from .modeling import CALENDAR_KEYS, TARGET
from .weather_model import WEATHER, solve_slopes

MONTH = "est_month"  # default season column; est_week is the finer choice


def _with_season(df: pl.DataFrame, season: str) -> pl.DataFrame:
    """The season column comes from the dbt mart, the one place the UTC->EST shift is written."""
    if season not in df.columns:
        raise ValueError(f"{season} is missing: build the mart with `dbt build` (it computes the calendar columns)")
    return df


def _two_way(df: pl.DataFrame, cols: list, season: str, tol: float = 1e-9, max_iter: int = 1000):
    """Remove cell averages and season averages from each column in `cols`, alternating
    until stable. Returns (residuals, cell_effects, month_effects), where an effect table
    holds, per cell (or season value), the total amount subtracted."""
    keys = df.select(CALENDAR_KEYS + [season])
    work = df.select(cols)
    zeros = pl.Series([0.0] * df.height)
    cum = {"cell": {c: zeros for c in cols}, "season": {c: zeros for c in cols}}
    for _ in range(max_iter):
        biggest = 0.0
        for name, group in (("cell", CALENDAR_KEYS), ("season", [season])):
            for c in cols:
                step = keys.hstack(work.select(c)).select(pl.col(c).mean().over(group)).to_series()
                work = work.with_columns((work[c] - step).alias(c))
                cum[name][c] = cum[name][c] + step
                biggest = max(biggest, float(step.abs().max()))
        if biggest < tol:
            break
    else:
        raise ValueError(f"season and calendar effects did not settle after {max_iter} rounds")

    def table(name, group):
        t = keys.select(group).hstack(pl.DataFrame({f"{name}_{c}": cum[name][c] for c in cols}))
        return t.unique(subset=group)

    return work, table("cell", CALENDAR_KEYS), table("season", [season])


def fit_season_baseline(train: pl.DataFrame, season: str = MONTH) -> dict:
    """Cell effect + season effect for demand, from training rows only."""
    _, cell, seas = _two_way(_with_season(train, season), [TARGET], season)
    return {"cell": cell, "season": seas, "season_col": season}


def predict_season_baseline(model: dict, df: pl.DataFrame) -> pl.DataFrame:
    """Add `pred`. A weekday/hour/holiday cell or a season value never seen in training is an error."""
    col = model["season_col"]
    out = (
        _with_season(df, col)
        .join(model["cell"], on=CALENDAR_KEYS, how="left")
        .join(model["season"], on=[col], how="left")
    )
    unseen = out.select(pl.col(f"cell_{TARGET}").is_null() | pl.col(f"season_{TARGET}").is_null()).to_series().sum()
    if unseen:
        raise ValueError(f"{unseen} rows have a calendar cell or {col} not seen in training")
    return out.with_columns((pl.col(f"cell_{TARGET}") + pl.col(f"season_{TARGET}")).alias("pred")).drop(
        f"cell_{TARGET}", f"season_{TARGET}"
    )


def fit_season_weather_model(train: pl.DataFrame, season: str = MONTH) -> dict:
    """Weekday/hour/holiday effect + season effect + straight-line heating and cooling effects.

    The slopes come only from the variation in demand and degrees left after the calendar
    and season averages are removed. So a temperature pattern that is just "winter" earns the
    weather no credit; only temperature that differs from what is normal for that season counts.
    """
    train = _with_season(train, season)
    resid, _, _ = _two_way(train, [TARGET, *WEATHER], season)
    heat, cool = solve_slopes(resid.select(
        pl.col(TARGET).alias("y"), pl.col("heating_degrees").alias("h"), pl.col("cooling_degrees").alias("c")))
    adjusted = train.with_columns(
        (pl.col(TARGET) - heat * pl.col("heating_degrees") - cool * pl.col("cooling_degrees")).alias("adjusted"))
    _, cell, seas = _two_way(adjusted, ["adjusted"], season)
    return {"cell": cell, "season": seas, "season_col": season,
            "heat_mw_per_degree": heat, "cool_mw_per_degree": cool}


def predict_season_weather_model(model: dict, df: pl.DataFrame) -> pl.DataFrame:
    col = model["season_col"]
    out = (
        _with_season(df, col)
        .join(model["cell"], on=CALENDAR_KEYS, how="left")
        .join(model["season"], on=[col], how="left")
    )
    unseen = out.select(pl.col("cell_adjusted").is_null() | pl.col("season_adjusted").is_null()).to_series().sum()
    if unseen:
        raise ValueError(f"{unseen} rows have a calendar cell or {col} not seen in training")
    return out.with_columns(
        (pl.col("cell_adjusted") + pl.col("season_adjusted")
         + model["heat_mw_per_degree"] * pl.col("heating_degrees")
         + model["cool_mw_per_degree"] * pl.col("cooling_degrees")).alias("pred")
    ).drop("cell_adjusted", "season_adjusted")
