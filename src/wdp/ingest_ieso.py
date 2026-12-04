"""Download IESO hourly demand CSVs (Ontario-wide, and optionally per zone), untouched,
with received_at in the filename."""
import argparse
from datetime import datetime, timezone

import requests

from . import config


def download(session, url: str, stem: str, folder: str = "ieso") -> None:
    out_dir = config.RAW / folder
    out_dir.mkdir(parents=True, exist_ok=True)
    received_at = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    resp = session.get(url, timeout=120)
    resp.raise_for_status()
    path = out_dir / f"{stem}__{received_at}.csv"
    path.write_bytes(resp.content)
    print(f"{url} -> {path.name} ({len(resp.content):,} bytes)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--years", type=int, nargs="*", default=[],
        help="Also fetch the yearly files PUB_Demand_{year}.csv (the name pattern was checked against IESO's listing, see config.py).",
    )
    ap.add_argument(
        "--zonal-years", type=int, nargs="*", default=[],
        help="Fetch the yearly zonal demand files (PUB_DemandZonal_{year}.csv) into data/raw/ieso_zonal/.",
    )
    args = ap.parse_args()

    session = requests.Session()
    if args.years or not args.zonal_years:
        download(session, config.IESO_LATEST_URL, "PUB_Demand")
    for year in args.years:
        download(session, config.IESO_YEAR_URL.format(year=year), f"PUB_Demand_{year}")
    for year in args.zonal_years:
        download(session, config.IESO_ZONAL_YEAR_URL.format(year=year), f"PUB_DemandZonal_{year}", "ieso_zonal")


if __name__ == "__main__":
    main()
