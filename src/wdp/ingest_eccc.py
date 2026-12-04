"""Pull ECCC hourly observations to raw JSON, one file per station-year.

Raw files are never overwritten: the filename carries received_at, and the same
timestamp is stored inside the file as '_received_at'. Re-running tomorrow gives a
second file, which is how you later test whether ECCC revises past values.

Uses only queryables confirmed on the collection: CLIMATE_IDENTIFIER, LOCAL_YEAR.
"""
import argparse
import json
import time
from datetime import datetime, timezone

import requests

from . import config


def check_complete(climate_id: str, year: int, received: int, matched) -> None:
    """Refuse to save a pull that is empty or shorter than the API says it should be.

    Every station in config.ECCC_STATIONS has data in every year 2015-2025, so an empty answer is an
    outage or an error, not a real empty year. If it were saved as a normal raw file, the clean step would
    treat it as the newest pull and ignore the earlier complete one, and the hours would vanish with no
    quarantine record. `matched` is the API's own `numberMatched` (None if the API did not send it)."""
    if received == 0 or (matched is not None and received != matched):
        raise RuntimeError(f"{climate_id} {year}: got {received:,} rows but the API reports {matched}. "
                           "Not saved. Re-run when the API is back; earlier pulls are untouched.")


def fetch_year(session, climate_id: str, year: int, limit: int = 10_000) -> list:
    features, offset, matched = [], 0, None
    while True:
        params = {
            "CLIMATE_IDENTIFIER": climate_id,
            "LOCAL_YEAR": year,
            "limit": limit,
            "offset": offset,
            "f": "json",
        }
        for attempt in range(3):
            try:
                resp = session.get(config.ECCC_ITEMS_URL, params=params, timeout=120)
                resp.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))
        body = resp.json()
        matched = body.get("numberMatched", matched)
        batch = body.get("features", [])
        features.extend(batch)
        if len(batch) < limit:
            check_complete(climate_id, year, len(features), matched)
            return features
        offset += limit


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-year", type=int, required=True)
    ap.add_argument("--end-year", type=int, required=True)
    ap.add_argument("--stations", help="comma-separated names from config.ECCC_STATIONS (default: all)")
    args = ap.parse_args()
    wanted = args.stations.split(",") if args.stations else list(config.ECCC_STATIONS)
    unknown = [n for n in wanted if n not in config.ECCC_STATIONS]
    if unknown:
        raise SystemExit(f"unknown station names: {unknown}")

    session = requests.Session()
    for name in wanted:
        climate_id = config.ECCC_STATIONS[name]
        out_dir = config.RAW / "eccc" / name
        out_dir.mkdir(parents=True, exist_ok=True)
        for year in range(args.start_year, args.end_year + 1):
            received_at = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            features = fetch_year(session, climate_id, year)
            path = out_dir / f"{year}__{received_at}.json"
            payload = {
                "type": "FeatureCollection",
                "_received_at": received_at,
                "_climate_id": climate_id,
                "features": features,
            }
            path.write_text(json.dumps(payload))
            print(f"{name} {year}: {len(features):>6} rows -> {path.name}")


if __name__ == "__main__":
    main()
