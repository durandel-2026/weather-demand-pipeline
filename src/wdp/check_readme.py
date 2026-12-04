"""Check that the numbers quoted in README.md match the results files, so a stale README is caught.

Reads data/model_results.json (written by the analysis steps) and data/run_manifest.json (row counts),
rebuilds the exact text of each table row and sentence the README quotes from them, and reports every one
that is not in README.md. It only reads; it never edits the README. It does not check prose, only the
numbers it knows how to rebuild (see `expected`), so a passing check means "these figures are current",
not "the README is right". Numbers that come from other files (station tables, zone shares, assumptions
about the raw data) are not covered.
Run: python -m wdp.check_readme      (after the analysis steps and `manifest`)
"""
import json

from . import config

MODELS = [("calendar_baseline", "Calendar baseline"), ("calendar_plus_month", "Calendar + month"),
          ("calendar_plus_weather", "Calendar + weather"), ("calendar_plus_month_plus_weather", "Calendar + month + weather"),
          ("calendar_plus_week", "Calendar + week of year"), ("calendar_plus_week_plus_weather", "Calendar + week of year + weather")]


def f0(x):
    return f"{x:,.0f}"


def expected(r: dict, manifest: dict) -> list:
    """(label, text) pairs: each text must appear in the README."""
    out = []
    add = lambda label, text: out.append((label, text))
    # Results table
    for key, _ in MODELS + [("training_average_floor", "")]:
        m = r[key]
        add(f"results row {key}", f"| {m['rows']:,} | {f0(m['rmse_mw'])} | {f0(m['mae_mw'])} | {m['r2']:.3f} |")
    add("weather gain", f"+{r['gain']['r2_points']:.3f}")
    add("weather gain beyond month", f"+{r['gain_beyond_season']['r2_points']:.3f}")
    for key in ("calendar_plus_weather", "calendar_plus_month_plus_weather"):
        add(f"slopes {key}", f"+{r[key]['heat_mw_per_degree']:.0f} MW")
        add(f"slopes {key} cool", f"+{r[key]['cool_mw_per_degree']:.0f} MW")
    wk, wkw = r["calendar_plus_week"], r["calendar_plus_week_plus_weather"]
    add("week gain", f"+{wkw['r2'] - wk['r2']:.3f}")
    add("week slopes", f"+{wkw['heat_mw_per_degree']:.1f} MW per heating degree C and +{wkw['cool_mw_per_degree']:.1f} MW")
    # raw vs clean
    for label, k in (("cleaned", "cleaned"), ("raw", "raw_zero_fill")):
        c = r["raw_vs_clean"][k]
        add(f"raw vs clean {label}", f"{c['train_hours']:,} / {c['test_hours']:,} | {c['with_weather']['r2']:.4f} | "
            f"{c['with_weather']['rmse_mw']:,.1f} | {c['heat_mw_per_degree']:.2f} | {c['cool_mw_per_degree']:.2f}")
    # clock table
    cc = r["calendar_clock_comparison"]
    for key, lab in (("base", "Calendar baseline"), ("season", "+ month"), ("weather", "+ weather"), ("season_weather", "+ month + weather")):
        a, b = cc["fixed_est"][key], cc["toronto"][key]
        add(f"clock {lab}", f"| {lab} | {f0(a['rmse_mw'])} / {a['r2']:.3f} | {f0(b['rmse_mw'])} / {b['r2']:.3f} |")
    # errors by year, season, time of day
    eb = r["errors_breakdown"]
    yr = {(x["year"], x["model"]): x for x in eb["year"]}
    for y in (2023, 2024, 2025):
        b, best = yr[(y, "calendar")], yr[(y, "calendar_week_weather")]
        add(f"errors {y}", f"| {y} | {b['rows']:,} | {f0(b['rmse_mw'])} | {f0(best['rmse_mw'])} | {b['bias_mw']:+,.0f} | {best['bias_mw']:+,.0f} |")
    se = {(x["season"], x["model"]): x for x in eb["season"]}
    for s, lab in (("winter", "Winter (Dec-Feb)"), ("spring", "Spring (Mar-May)"), ("summer", "Summer (Jun-Aug)"), ("autumn", "Autumn (Sep-Nov)")):
        g = lambda m: f0(se[(s, m)]["rmse_mw"])
        add(f"season {s}", f"| {lab} | {se[(s, 'calendar')]['rows']:,} | {g('calendar')} | {g('calendar_month')} | {g('calendar_weather')} | {g('calendar_week_weather')} |")
    td = {(x["time_of_day"], x["model"]): x for x in eb["time_of_day"]}
    for t in sorted({k[0] for k in td}):
        add(f"time of day {t}", f"| {td[(t, 'calendar')]['rows']:,} | {f0(td[(t, 'calendar')]['rmse_mw'])} | {f0(td[(t, 'calendar_week_weather')]['rmse_mw'])} |")
    # level shift
    ls = r["level_shift"]
    for k in ("0", "1", "2"):
        v = [x["rmse_mw"] for x in ls["validation"][k]]
        t = [x["rmse_mw"] for x in ls["test"][k]]
        add(f"level shift k={k}", f"{f0(v[0])} / {f0(v[1])} / {f0(v[2])}")
        add(f"level shift k={k} test", f"{f0(t[0])} / {f0(t[1])} / {f0(t[2])}")
        add(f"level shift k={k} overall", f"{f0(ls['test'][k + '_overall_rmse'])}")
    # station comparison
    sc = r["station_compare"]
    add("station common hours", f"{sc['common_hours']:,} hours")
    add("station test hours", f"{sc['test_hours']:,} test hours")
    for key, lab in (("calendar_weather", "Calendar + weather"), ("calendar_month_weather", "Calendar + month + weather"),
                     ("calendar_week_weather", "Calendar + week + weather")):
        cells = " | ".join(f"{sc['scores'][s][key]['r2']:.3f} ({f0(sc['scores'][s][key]['rmse_mw'])})" for s in ("toronto", "zone_a", "zone_b"))
        add(f"station table {lab}", f"| {lab} | {cells} |")
    pb = sc["paired_bootstrap"]
    for key, lab in (("zone_a_vs_toronto", "Zone A minus Toronto"), ("zone_b_vs_toronto", "Zone B minus Toronto"), ("zone_b_vs_zone_a", "Zone B minus Zone A")):
        v = pb["calendar_week_weather__" + key]
        bold = "**" if key == "zone_a_vs_toronto" else ""   # the README bolds the first one
        add(f"bootstrap {lab}", f"{v['diff_rmse_mw']:.1f} MW{bold} [{v['ci95_low']:.1f}, {v['ci95_high']:+.1f}]")
    # rolling origin
    ro = r["rolling_origin"]
    for x in ro["yearly"]:
        add(f"rolling {x['test_year']}", f"| {x['train_years']} | {x['r2_week']:.3f} | {x['r2_week_weather']:.3f} | +{x['r2_gain']:.3f} | "
            f"{f0(x['rmse_week'])} to {f0(x['rmse_week_weather'])} | {x['rmse_gain_pct']:.1f}% | {x['bias_best_mw']:+,.0f} |")
    for label, k in (("fixed", "fixed_cut"), ("rolling", "rolling")):
        x = ro["same_hours_2023_2025"][k]
        add(f"fixed vs rolling {label}", f"| {x['r2_week']:.3f} | {x['r2_week_weather']:.3f} | +{x['r2_gain']:.3f} | {f0(x['rmse_week_weather'])} MW | {x['rmse_gain_pct']:.1f}% |")
    for y, v in ro["bias_split"].items():
        f, g = v["fixed"], v["rolling"]
        add(f"bias split {y}", f"| {y} | {f0(f['rmse_mw'])} / {f['bias_mw']:+,.0f} / {f0(f['rmse_without_bias_mw'])} | "
            f"{f0(g['rmse_mw'])} / {g['bias_mw']:+,.0f} / {f0(g['rmse_without_bias_mw'])} |")
    for x in r["rolling_no_shift"]["yearly"]:
        add(f"no shift {x['test_year']}", f"| {x['gain_pct']:.1f}% | {x['gain_pct_no_bias']:.1f}% | {x['bias_week']:+,.0f} | {x['bias_week_weather']:+,.0f} |")
    for x in r["rolling_intervals"]["yearly"]:
        a, b = x["scored"], x["average_removed"]
        add(f"intervals {x['test_year']}", f"| {a['gain_pct']:.1f}% ({a['ci95_low']:.1f} to {a['ci95_high']:.1f}) | "
            f"{b['gain_pct']:.1f}% ({b['ci95_low']:.1f} to {b['ci95_high']:.1f}) |")
    for y, x in r["retrain_window"].items():
        add(f"retrain {y}", f"| {y} | {f0(x['fixed_2015_2022']['rmse_mw'])} |")
        add(f"retrain {y} last 4", f"| {f0(x['last_4_years']['rmse_mw'])} |")
    # row counts (manifest)
    rows = manifest["rows"]
    add("weather rows, all stations", f"{rows['clean']['weather']:,} rows clean and {rows['quarantine']['weather']:,} quarantined")
    add("clean demand rows", f"{rows['clean']['demand']:,}")
    add("zonal rows", f"{rows['clean']['zonal']:,} clean")
    add("mart hours", f"{rows['mart_hours']['warehouse.duckdb']:,} rows")
    return out


def missing(readme: str, items: list) -> list:
    return [(label, text) for label, text in items if text not in readme]


def main() -> None:
    results = json.loads((config.DATA / "model_results.json").read_text(encoding="utf-8"))
    manifest = json.loads((config.DATA / "run_manifest.json").read_text(encoding="utf-8"))
    readme = (config.ROOT / "README.md").read_text(encoding="utf-8")
    items = expected(results, manifest)
    bad = missing(readme, items)
    if bad:
        lines = "\n".join(f"  {label}: expected '{text}'" for label, text in bad)
        raise SystemExit(f"README.md does not contain {len(bad)} of {len(items)} figures from the latest results:\n{lines}\n"
                         "Either the results changed (update the README) or the README was edited by hand.")
    print(f"README.md contains all {len(items)} figures checked against the latest results")


if __name__ == "__main__":
    main()
