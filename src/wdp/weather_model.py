"""Simple weather model: the calendar baseline plus a heating and a cooling effect.

    demand = average for this (weekday, hour, holiday)
             + heat_mw_per_degree * heating_degrees
             + cool_mw_per_degree * cooling_degrees

heating_degrees = max(18 - temp_c, 0), cooling_degrees = max(temp_c - 18, 0), built
in dbt (base temperature 18 C). The two slopes are fitted by least squares on the
training years only. This is ordinary least squares with one intercept per calendar
cell, solved by subtracting each cell's average first, so only a 2x2 system is left
and no numpy is needed.

Explanatory power only: the slopes describe how demand and temperature move together
in these years, not what causes demand.
"""
import polars as pl

from .modeling import CALENDAR_KEYS, TARGET

WEATHER = ["heating_degrees", "cooling_degrees"]


def solve_slopes(d: pl.DataFrame):
    """Least-squares slopes of y on h and c, where y, h and c are already stripped of their
    calendar (and season) averages. Returns (heat_slope, cool_slope). 2x2, solved by hand."""
    hh, cc, hc = (float((d["h"] * d["h"]).sum()), float((d["c"] * d["c"]).sum()),
                  float((d["h"] * d["c"]).sum()))
    hy, cy = float((d["h"] * d["y"]).sum()), float((d["c"] * d["y"]).sum())
    det = hh * cc - hc * hc
    if abs(det) < 1e-9:
        raise ValueError("cannot fit: heating or cooling degrees do not vary in the training data")
    return (hy * cc - cy * hc) / det, (cy * hh - hy * hc) / det


def fit_weather_model(train: pl.DataFrame) -> dict:
    cols = [TARGET, *WEATHER]
    cells = train.group_by(CALENDAR_KEYS).agg([pl.col(c).mean().alias(f"{c}_cell") for c in cols])
    d = train.join(cells, on=CALENDAR_KEYS).select(
        (pl.col(TARGET) - pl.col(f"{TARGET}_cell")).alias("y"),
        (pl.col("heating_degrees") - pl.col("heating_degrees_cell")).alias("h"),
        (pl.col("cooling_degrees") - pl.col("cooling_degrees_cell")).alias("c"),
    )
    heat, cool = solve_slopes(d)
    return {
        "cells": cells,
        "heat_mw_per_degree": heat,
        "cool_mw_per_degree": cool,
    }


def predict_weather_model(model: dict, df: pl.DataFrame) -> pl.DataFrame:
    """Add `pred`. A calendar cell never seen in training is an error, not a silent guess."""
    out = df.join(model["cells"], on=CALENDAR_KEYS, how="left")
    unseen = out[f"{TARGET}_cell"].is_null().sum()
    if unseen:
        raise ValueError(f"{unseen} rows have a weekday/hour/holiday combination not seen in training")
    return out.with_columns(
        (
            pl.col(f"{TARGET}_cell")
            + model["heat_mw_per_degree"] * (pl.col("heating_degrees") - pl.col("heating_degrees_cell"))
            + model["cool_mw_per_degree"] * (pl.col("cooling_degrees") - pl.col("cooling_degrees_cell"))
        ).alias("pred")
    ).drop(f"{TARGET}_cell", "heating_degrees_cell", "cooling_degrees_cell")
