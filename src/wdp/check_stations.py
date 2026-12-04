"""Fail if config.ECCC_STATIONS and the station-coverage output disagree.

config.ECCC_STATIONS is a hand-kept list (folder name -> climate ID). scripts/station_coverage.py decides
which stations qualify (hourly 2015-2025 with enough coverage every year, one per site) and writes
data/station_coverage.csv. This compares the two, so a changed ECCC catalogue shows up as an error
and not as a silently different station set. It never edits either one.
Run: python -m wdp.check_stations   (after station-coverage)
"""
import csv

from . import config


def station_list_diff(config_ids, coverage_rows) -> dict:
    """Climate IDs only in the config list, and only in the coverage output (eligible and kept per site)."""
    wanted = {r["climate_id"] for r in coverage_rows if r["eligible"] == "True" and r["site_keeper"] == "True"}
    have = set(config_ids)
    return {"only_in_config": sorted(have - wanted), "only_in_coverage": sorted(wanted - have)}


def main() -> None:
    path = config.DATA / "station_coverage.csv"
    if not path.exists():
        raise SystemExit(f"{path} not found. Run the station-coverage step first.")
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    diff = station_list_diff(config.ECCC_STATIONS.values(), rows)
    if diff["only_in_config"] or diff["only_in_coverage"]:
        names = {r["climate_id"]: r["name"] for r in rows}
        lines = [f"  only in config.ECCC_STATIONS: {i} {names.get(i, '(not in coverage file)')}" for i in diff["only_in_config"]]
        lines += [f"  only in the coverage output:  {i} {names[i]}" for i in diff["only_in_coverage"]]
        raise SystemExit("config.ECCC_STATIONS does not match data/station_coverage.csv:\n" + "\n".join(lines)
                         + "\nReview, then update config.py by hand (and download the new stations).")
    print(f"config.ECCC_STATIONS matches data/station_coverage.csv ({len(config.ECCC_STATIONS)} stations)")


if __name__ == "__main__":
    main()
