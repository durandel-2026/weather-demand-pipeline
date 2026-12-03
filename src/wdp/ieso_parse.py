"""Parse raw IESO demand CSVs without third-party packages.

File layout (confirmed on the real 2015-2026 files): three comment lines starting
with two backslashes, then the header Date,Hour,Market Demand,Ontario Demand. The
parser is still tolerant: it skips leading comment lines, finds the header row by
looking for 'Date' and 'Hour', and looks columns up by name. If the header is not
what it expects it raises an error that shows the header it saw, so you can adjust.

Rows that fail to parse are KEPT with hour_start_utc = None, so the cleaning step
can quarantine them with a reason instead of losing them. Rows with too few fields
are kept too, with parse_reject_reason = SHORT_ROW.
"""
import csv
from pathlib import Path

from .rules import SHORT_ROW
from .timeutil import ieso_hour_ending_to_utc_start


def _to_float(text):
    try:
        return float(str(text).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def parse_ieso_csv(path: Path) -> list:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        lines = [ln for ln in fh.read().splitlines() if ln.strip()]

    header_idx = next(
        (i for i, ln in enumerate(lines)
         if ln.lower().startswith("date") and "hour" in ln.lower()),
        None,
    )
    if header_idx is None:
        raise ValueError(f"{path.name}: no header row with Date and Hour. First lines: {lines[:5]}")

    reader = csv.reader(lines[header_idx:])
    header = [h.strip().lower() for h in next(reader)]
    try:
        i_date, i_hour = header.index("date"), header.index("hour")
        i_ont = header.index("ontario demand")
    except ValueError:
        raise ValueError(f"{path.name}: unexpected header {header}") from None
    i_mkt = header.index("market demand") if "market demand" in header else None

    rows = []
    for rec in reader:
        if len(rec) <= max(i_date, i_hour, i_ont):
            # Too few fields to read date, hour and demand. Keep it for quarantine.
            rows.append({
                "hour_start_utc": None,
                "ontario_demand_mw": None,
                "market_demand_mw": None,
                "source_file": path.name,
                "raw_date": rec[i_date] if len(rec) > i_date else None,
                "raw_hour": rec[i_hour] if len(rec) > i_hour else None,
                "parse_reject_reason": SHORT_ROW,
            })
            continue
        try:
            ts = ieso_hour_ending_to_utc_start(rec[i_date], int(rec[i_hour]))
        except (ValueError, TypeError):
            ts = None
        rows.append({
            "hour_start_utc": ts,
            "ontario_demand_mw": _to_float(rec[i_ont]),
            "market_demand_mw": _to_float(rec[i_mkt]) if i_mkt is not None and len(rec) > i_mkt else None,
            "source_file": path.name,
            "raw_date": rec[i_date],
            "raw_hour": rec[i_hour],
            "parse_reject_reason": None,
        })
    return rows
