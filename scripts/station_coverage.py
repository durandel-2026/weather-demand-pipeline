"""List Ontario ECCC stations eligible as weather sources, and how complete each one is.

Eligibility (fixed in advance, see README "Weather stations across Ontario"):
  1. ECCC says the station has hourly data, first hourly date <= 2015 and last >= 2025.
  2. Every year 2015-2025 has at least MIN_COVERAGE of that year's hours as rows in
     climate-hourly (row count only; whether the TEMP values are usable is checked after download).
  3. One station per site: stations within SAME_SITE_DEG (0.06 degrees, about 6 km) of each other are
     one site. Keep the primary station (Toronto City) if it is one of them, else the best coverage.
Writes data/station_coverage.csv (one row per station, one column per year with the row count).
Only the number of matching rows is requested, so this downloads almost nothing.
Run: python scripts/station_coverage.py
"""
import calendar
import csv
from concurrent.futures import ThreadPoolExecutor

import requests

STATIONS_URL = "https://api.weather.gc.ca/collections/climate-stations/items"
HOURLY_URL = "https://api.weather.gc.ca/collections/climate-hourly/items"
YEARS = range(2015, 2026)
MIN_COVERAGE = 0.97
SAME_SITE_DEG = 0.06
PRIMARY = "6158355"  # config.PRIMARY_STATION; kept so the existing Toronto series stays continuous


def ontario_hourly_stations(session):
    rows, offset = [], 0
    while True:
        r = session.get(STATIONS_URL, params={"PROV_STATE_TERR_CODE": "ON", "HAS_HOURLY_DATA": "Y",
                                              "limit": 500, "offset": offset, "f": "json"}, timeout=120)
        r.raise_for_status()
        batch = [f["properties"] for f in r.json()["features"]]
        rows += batch
        if len(batch) < 500:
            return [p for p in rows if p["HLY_FIRST_DATE"] and p["HLY_LAST_DATE"]
                    and p["HLY_FIRST_DATE"][:4] <= "2015" and p["HLY_LAST_DATE"][:4] >= "2025"]
        offset += 500


def row_count(session, climate_id, year):
    for attempt in range(3):
        try:
            r = session.get(HOURLY_URL, params={"CLIMATE_IDENTIFIER": climate_id, "LOCAL_YEAR": year,
                                                "limit": 1, "f": "json"}, timeout=120)
            r.raise_for_status()
            return r.json()["numberMatched"]
        except (requests.RequestException, KeyError):
            if attempt == 2:
                raise


def degrees(v):  # ECCC stores DDMMSSsss as an integer
    sign, v = (-1 if v < 0 else 1), abs(v)
    return round(sign * (v // 10_000_000 + (v // 100_000 % 100) / 60 + (v % 100_000) / 100_000 / 3600), 3)


def main() -> None:
    session = requests.Session()
    stations = ontario_hourly_stations(session)
    jobs = [(s["CLIMATE_IDENTIFIER"], y) for s in stations for y in YEARS]
    with ThreadPoolExecutor(max_workers=6) as pool:
        counts = dict(zip(jobs, pool.map(lambda j: row_count(session, *j), jobs)))
    out = []
    for s in stations:
        cid = s["CLIMATE_IDENTIFIER"]
        by_year = {y: counts[(cid, y)] for y in YEARS}
        hours = {y: 8784 if calendar.isleap(y) else 8760 for y in YEARS}
        worst = min(by_year[y] / hours[y] for y in YEARS)
        out.append({"climate_id": cid, "name": s["STATION_NAME"], "lat": degrees(s["LATITUDE"]),
                    "lon": degrees(s["LONGITUDE"]), **{str(y): by_year[y] for y in YEARS},
                    "worst_year_coverage": round(worst, 4), "eligible": worst >= MIN_COVERAGE})
    kept = []
    for r in sorted((r for r in out if r["eligible"]), key=lambda r: (r["climate_id"] != PRIMARY, -r["worst_year_coverage"])):
        near = [k for k in kept if abs(k["lat"] - r["lat"]) <= SAME_SITE_DEG and abs(k["lon"] - r["lon"]) <= SAME_SITE_DEG]
        r["site_keeper"] = not near
        r["same_site_as"] = near[0]["climate_id"] if near else ""
        if not near:
            kept.append(r)
    for r in out:
        r.setdefault("site_keeper", False)
        r.setdefault("same_site_as", "")
    out.sort(key=lambda r: (not r["site_keeper"], not r["eligible"], r["name"]))
    path = "data/station_coverage.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    ok = [r for r in out if r["site_keeper"]]
    print(f"{len(stations)} stations span 2015-2025; {sum(r['eligible'] for r in out)} have >= {MIN_COVERAGE:.0%} "
          f"of hours in every year; {len(ok)} remain after one per site")
    for r in out:
        if r["eligible"] and not r["site_keeper"]:
            print(f"  dropped (same site as {r['same_site_as']}): {r['climate_id']} {r['name']}")
    for r in ok:
        print(f"  {r['climate_id']:9}{r['name']:38}{r['lat']:>8}{r['lon']:>9}  worst year {r['worst_year_coverage']:.1%}")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
