#!/usr/bin/env python3
"""
Build eia_timeseries.json from all_data_176_labeled.csv.

Output structure:
  {
    "17605690TN": {                     # EIA utility ID (already encodes state)
      "name": "LOCUST RIDGE GAS CO",
      "state": "TN",
      "data": {
        "1997": {
          "Residential Sales [VL]": 1234.5,
          "Residential Sales [CS]": 5678.9,
          "Residential Sales [CT]": 890.0,
          ...
        },
        "2024": { ... }
      }
    },
    ...
  }

Column names match the GeoJSON property names exactly ("{Description} [{ATYPE}]")
so JavaScript can look up historical values using the same keys as the static GeoJSON.

Only RKEY=1 rows (main utility totals) are included; RKEY>1 are county sub-rows.
Null values are dropped from each year dict to minimize file size.
Floats are rounded to 3 decimal places.
"""

import os, json, math
import pandas as pd

HERE           = os.path.dirname(os.path.abspath(__file__))
PREDECESSOR_MAP = os.path.join(HERE, "predecessor_map.json")
SRC      = os.path.join(HERE, "../../../resources/all_ng_data/processed/all_data_176_labeled.csv")
OUT_DIR  = HERE
OUT_FILE = os.path.join(OUT_DIR, "eia_timeseries.json")

# LINE codes to include (most useful for map display and analysis)
KEEP_LINES = {
    # Customer choice / policy
    5, 6, 7, 8,       # Customer Choice Residential/Commercial (Eligible/Participating)
    9,                 # Sales/Acquisitions flag
    # Supply
    400,               # Receipts at Citygate
    700,               # Total Supply
    900,               # Heat Content of Delivered Gas (BTU/cf)
    # Sales by sector — all 6 sectors × 3 ATYPE (VL, CS, CT)
    1010, 1020, 1030, 1040, 1050, 1060,
    # Transport by sector — all 6 sectors × available ATYPE
    1110, 1120, 1130, 1140, 1150, 1160,
    # Disposition / losses
    1700,              # Losses from Leaks
    1900,              # Total Disposition
    2000,              # Unaccounted For
}


def clean_val(v):
    """Return None for missing/inf; round floats to 3 dp; keep ints as ints."""
    if v is None:
        return None
    try:
        if math.isnan(float(v)) or math.isinf(float(v)):
            return None
        f = float(v)
        if f == int(f) and abs(f) < 1e12:
            return int(f)
        return round(f, 3)
    except (TypeError, ValueError):
        return None


def main():
    print(f"Loading {SRC} ...")
    df = pd.read_csv(SRC, low_memory=False)
    print(f"  {len(df):,} rows × {len(df.columns)} columns")

    # Keep only main report rows (RKEY=1); RKEY>1 are county-level sub-entries
    df = df[df["RKEY"] == 1].copy()
    print(f"  After RKEY=1 filter: {len(df):,} rows")

    # Keep only the LINE codes we want
    df = df[df["LINE"].isin(KEEP_LINES)].copy()
    print(f"  After LINE filter ({len(KEEP_LINES)} lines): {len(df):,} rows")

    # Build column name matching GeoJSON property format: "{Description} [{ATYPE}]"
    df["col_name"] = df["Description"].str.strip() + " [" + df["ATYPE"].str.strip() + "]"

    # Handle the handful of duplicates by keeping the last value
    df = df.sort_values(["YEAR", "ID", "LINE", "ATYPE"])
    df = df.drop_duplicates(subset=["ID", "YEAR", "col_name"], keep="last")
    print(f"  After dedup: {len(df):,} rows")

    # Build the nested dict: {id → {name, state, data: {year → {col: val}}}}
    # Pre-extract name/state per ID (use latest year for stability)
    meta = (
        df.sort_values("YEAR")
        .drop_duplicates(subset=["ID"], keep="last")[["ID", "Name", "AREA1"]]
        .set_index("ID")
    )

    print(f"\nBuilding JSON ...")
    out = {}

    for eid, grp in df.groupby("ID"):
        row_meta = meta.loc[eid] if eid in meta.index else None
        name  = row_meta["Name"]  if row_meta is not None else ""
        state = row_meta["AREA1"] if row_meta is not None else ""

        year_data = {}
        for year, yr_grp in grp.groupby("YEAR"):
            rec = {}
            for _, r in yr_grp.iterrows():
                v = clean_val(r["VALUE"])
                if v is not None:
                    rec[r["col_name"]] = v
            if rec:
                year_data[str(year)] = rec

        out[str(eid)] = {"name": name, "state": state, "data": year_data}

    print(f"  Utility entries: {len(out):,}")

    # ── Predecessor backfill (multi-pass until stable) ────────────────────────
    # Multi-pass is needed for two-hop chains, e.g.:
    #   New England Gas → Narragansett Electric → RIEnergy
    # A single pass processes them in JSON order, so the second hop may not yet
    # have the data from the first hop. We repeat until nothing changes.
    if os.path.exists(PREDECESSOR_MAP):
        with open(PREDECESSOR_MAP) as f:
            pred_map = json.load(f)
        print(f"\nApplying predecessor map ({PREDECESSOR_MAP}) ...")
        pairs = []
        for successor_id, entry in pred_map.items():
            if successor_id.startswith("_"):
                continue
            if successor_id not in out:
                print(f"  WARNING: successor {successor_id} not in timeseries — skipping")
                continue
            for pred_id in entry.get("predecessors", []):
                if pred_id not in out:
                    print(f"  WARNING: predecessor {pred_id} not found — skipping")
                    continue
                pairs.append((pred_id, successor_id))

        # Track which predecessor name/years were contributed to each successor.
        # Maps successor_id → list of {name, years} dicts (one per predecessor).
        provenance = {succ: {} for _, succ in pairs}  # succ → {pred_id: set of years}

        pass_num = 0
        while True:
            pass_num += 1
            total_backfilled = 0
            for pred_id, successor_id in pairs:
                pred_data = out[pred_id]["data"]
                successor_data = out[successor_id]["data"]
                for yr, yr_rec in pred_data.items():
                    if yr not in successor_data:
                        successor_data[yr] = yr_rec
                        total_backfilled += 1
                        provenance[successor_id].setdefault(pred_id, set()).add(int(yr))
            print(f"  Pass {pass_num}: {total_backfilled} year-records backfilled")
            if total_backfilled == 0:
                break

        # Write provenance into each successor entry as _backfill list.
        # Each item: {"name": "PREDECESSOR NAME", "from": 1997, "to": 2000}
        # Only written when at least one year was actually backfilled.
        for successor_id, pred_years in provenance.items():
            if not pred_years:
                continue
            backfill_list = []
            for pred_id, yrs in pred_years.items():
                pred_name = out[pred_id]["name"]
                backfill_list.append({
                    "name": pred_name,
                    "from": min(yrs),
                    "to":   max(yrs),
                })
            # Sort chronologically (oldest predecessor first)
            backfill_list.sort(key=lambda x: x["from"])
            out[successor_id]["_backfill"] = backfill_list

        # Print final summary
        for pred_id, successor_id in pairs:
            print(f"  {pred_id} → {successor_id}: {len(out[successor_id]['data'])} total years now in successor")
    else:
        print(f"\n(No predecessor_map.json found — skipping backfill)")

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_FILE, "w") as f:
        json.dump(out, f, separators=(",", ":"))

    size_mb = os.path.getsize(OUT_FILE) / 1e6
    print(f"\nWrote {OUT_FILE}")
    print(f"  File size: {size_mb:.1f} MB")

    # Sample verification — pick a large utility
    sample_id = None
    for k, v in out.items():
        if "2024" in v["data"] and len(v["data"]["2024"]) > 10:
            sample_id = k
            break

    if sample_id:
        entry = out[sample_id]
        years = sorted(entry["data"].keys())
        print(f"\nSample — {sample_id} ({entry['name']}, {entry['state']}):")
        print(f"  Years present: {years}")
        yr = years[-1]
        rec = entry["data"][yr]
        print(f"  {yr} data ({len(rec)} fields):")
        for k, v in list(rec.items())[:15]:
            print(f"    {k}: {v}")
        if len(rec) > 15:
            print(f"    ... (+{len(rec)-15} more)")

    # Coverage summary
    print(f"\nColumn coverage (% of all year-records that include each column):")
    total_yr_recs = sum(len(e["data"]) for e in out.values())
    col_counts = {}
    for entry in out.values():
        for yr_data in entry["data"].values():
            for col in yr_data:
                col_counts[col] = col_counts.get(col, 0) + 1
    for col in sorted(col_counts, key=lambda c: -col_counts[c]):
        pct = 100 * col_counts[col] / total_yr_recs
        print(f"  {col:<55} {pct:5.1f}%")

    print("\nDone.")


if __name__ == "__main__":
    main()
