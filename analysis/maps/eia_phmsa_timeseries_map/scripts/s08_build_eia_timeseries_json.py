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
PREDECESSOR_MAP = os.path.join(HERE, "..", "inputs", "predecessor_map.json")
SRC      = os.path.join(HERE, "../../../../resources/eia176/processed/all_data_176_labeled.csv")
OUT_DIR  = os.path.join(HERE, "..", "final")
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
        windows = {}
        # "additive": true means the successor's OWN filing is a FRAGMENT of what it
        # reports later, so predecessor values must be ADDED to it rather than only
        # filling years it is missing. Ameren Illinois filed one of its three divisions
        # for 2005-2009 — ~170k customers against ~700k before and ~745k after — and
        # those years are present, so plain backfill skips them entirely. UGI Utilities
        # is the same shape from the other direction: its 2018 filing absorbed Central
        # Penn and Penn Natural Gas, so the earlier years need them added to stay
        # continuous. Off by default: adding to a year that is already complete would
        # double-count.
        # "exclude_own" lists years where the successor's own filing DUPLICATES a
        # predecessor rather than adding to it, so the predecessor sum replaces it instead
        # of being added to it. Ameren Illinois 2005 is the case: all three predecessors
        # filed that year AND Ameren filed 171,430 separately, and adding gives 904,863
        # against a true ~733,000.
        additive, excl_own = set(), {}
        for successor_id, entry in pred_map.items():
            if successor_id.startswith("_"):
                continue
            if isinstance(entry, dict) and entry.get("additive"):
                additive.add(successor_id)
            if isinstance(entry, dict) and entry.get("exclude_own"):
                excl_own[successor_id] = set(entry["exclude_own"])
            if successor_id not in out:
                print(f"  WARNING: successor {successor_id} not in timeseries — skipping")
                continue
            for spec in entry.get("predecessors", []):
                # A predecessor may be a plain id, or {"id":..,"from":..,"to":..} to
                # restrict which years it supplies. The window matters when an entry
                # is listed to fill LATER years (a successor used as a data source):
                # without it, summing would add that entity into the early years too.
                if isinstance(spec, dict):
                    pred_id = spec.get("id")
                    lo, hi = spec.get("from"), spec.get("to")
                else:
                    pred_id, lo, hi = spec, None, None
                if pred_id not in out:
                    print(f"  WARNING: predecessor {pred_id} not found — skipping")
                    continue
                pairs.append((pred_id, successor_id))
                windows[(pred_id, successor_id)] = (lo, hi)

        # succ → [preds].  A merger has several predecessors covering the SAME
        # years (Ameren Illinois = Illinois Power + CILCO + CIPS), so those years
        # must be summed, not taken from whichever pair happened to be processed
        # first — that would understate the combined utility.
        succ_preds = {}
        for pred_id, successor_id in pairs:
            succ_preds.setdefault(successor_id, []).append(pred_id)

        # Rates and flags cannot be added. Heat content is BTU/cf and the
        # sales/acquisitions field is a 0/1 flag; both are taken from the largest
        # contributor instead.
        def is_additive(key):
            return "BTU/cf" not in key and "Sales/Acquisitions" not in key

        def magnitude(rec):
            return (rec.get("Total Supply [VL]")
                    or rec.get("Residential Sales [VL]") or 0)

        provenance = {succ: {} for succ in succ_preds}   # succ → {pred_id: {years}}
        summed     = {succ: {} for succ in succ_preds}   # succ → {year: n_contributors}

        SANITY_METRIC = "Residential Sales [CT]"
        skipped_partial = 0
        pass_num = 0
        while True:
            pass_num += 1
            total_backfilled = 0
            for successor_id, preds in succ_preds.items():
                successor_data = out[successor_id]["data"]
                # which predecessors can supply each year
                avail = {}
                for pred_id in preds:
                    lo, hi = windows.get((pred_id, successor_id), (None, None))
                    for yr in out[pred_id]["data"]:
                        y = int(yr)
                        if lo is not None and y < lo:
                            continue
                        if hi is not None and y > hi:
                            continue
                        avail.setdefault(yr, []).append(pred_id)
                for yr, contributors in avail.items():
                    own = successor_data.get(yr)
                    replace_own = int(yr) in excl_own.get(successor_id, ())
                    add_to_own = (own is not None and successor_id in additive
                                  and not replace_own)
                    if own is not None and replace_own and successor_id in additive:
                        add_to_own = True
                        own = {}          # predecessors replace it rather than add to it
                    if own is not None and not add_to_own:
                        continue
                    if add_to_own and all(int(yr) in provenance[successor_id].get(p, set())
                                          for p in contributors):
                        continue          # already added on an earlier pass
                    # Refuse a partial sum. If a predecessor whose span covers this year
                    # has no record for it, adding up only the others silently
                    # undercounts: Narragansett read 674 miles for 2000-2001 against a
                    # real 3,050 because New England Gas has a gap there. Leaving the
                    # year missing is honest; a wrong number is not.
                    gap = False
                    for pred_key in ([] if add_to_own else preds):
                        lo, hi = windows.get((pred_key, successor_id), (None, None))
                        pys = [int(y) for y in out[pred_key]["data"]
                               if (lo is None or int(y) >= lo) and (hi is None or int(y) <= hi)]
                        if not pys:
                            continue
                        if min(pys) <= int(yr) <= max(pys) and yr not in out[pred_key]["data"]:
                            gap = True
                            break
                    if gap:
                        skipped_partial += 1
                        continue
                    # A predecessor whose series simply ENDS early is not a gap by the
                    # span test above, yet the territory still existed. Narragansett 2001
                    # summed to 6,633 customers against ~215,000 either side, because two
                    # of its three predecessors stop at 2000 in the truncated 2001 EIA
                    # source year. Compare each summed year against the median of the
                    # others and drop the ones that collapse.
                    if len(avail) >= 4 and not add_to_own:
                        totals = {}
                        for yy, cc in avail.items():
                            totals[yy] = sum((out[p]["data"].get(yy, {}).get(SANITY_METRIC) or 0)
                                             for p in cc)
                        vals = sorted(v for v in totals.values() if v > 0)
                        if vals:
                            med = vals[len(vals) // 2]
                            if med > 0 and 0 < totals.get(yr, 0) < 0.6 * med:
                                skipped_partial += 1
                                continue
                    recs = [out[p]["data"][yr] for p in contributors]
                    merged = {}
                    if add_to_own:
                        # start from what the successor itself filed, then add the parts
                        # that were still filing separately that year
                        for k, v in own.items():
                            if not k.startswith("_"):
                                merged[k] = v
                        recs = recs + [own]
                    for r in recs:
                        if add_to_own and r is own:
                            continue      # already seeded above
                        for k, v in r.items():
                            if is_additive(k) and isinstance(v, (int, float)):
                                merged[k] = merged.get(k, 0) + v
                    biggest = max(recs, key=magnitude)
                    for k, v in biggest.items():
                        if not is_additive(k):
                            merged[k] = v
                    successor_data[yr] = merged
                    total_backfilled += 1
                    for p in contributors:
                        provenance[successor_id].setdefault(p, set()).add(int(yr))
                    if len(contributors) > 1:
                        summed[successor_id][int(yr)] = len(contributors)
            print(f"  Pass {pass_num}: {total_backfilled} year-records backfilled")
            if pass_num == 1 and skipped_partial:
                print(f"    {skipped_partial} year-records skipped: a contributing predecessor was missing that year")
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
            # Flag the year range where more than one predecessor was combined, so
            # the map can say so instead of implying a single-utility series.
            if summed[successor_id]:
                yrs = sorted(summed[successor_id])
                out[successor_id]["_summed"] = {
                    "from": yrs[0], "to": yrs[-1],
                    "n": max(summed[successor_id].values()),
                }
                print(f"  {successor_id}: {yrs[0]}-{yrs[-1]} summed from "
                      f"{max(summed[successor_id].values())} predecessors")

        # Print final summary
        for successor_id, preds in succ_preds.items():
            print(f"  {'+'.join(preds)} → {successor_id}: {len(out[successor_id]['data'])} total years now in successor")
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
