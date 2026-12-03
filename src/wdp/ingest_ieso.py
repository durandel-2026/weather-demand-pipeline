"""Download IESO hourly demand CSVs, untouched, with received_at in the filename."""
import argparse
from datetime import datetime, timezone

import requests

from . import config


def download(session, url: str, stem: str) -> None:
    out_dir = config.RAW / "ieso"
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
        help="Also fetch yearly files. File names are UNVERIFIED: check config.py first.",
    )
    args = ap.parse_args()

    session = requests.Session()
    download(session, config.IESO_LATEST_URL, "PUB_Demand")
    for year in args.years:
        download(session, config.IESO_YEAR_URL.format(year=year), f"PUB_Demand_{year}")


if __name__ == "__main__":
    main()
