#!/usr/bin/env python3
"""
Build phmsa_timeseries.json from phmsa_all_years.csv.

Output structure:
  {
    "18_KS": {                          # key = OPERATOR_ID_STOP
      "name": "ABBYVILLE, CITY OF",
      "state": "KS",
      "data": {
        "2004": { "MMILES_TOTAL": 2.5, "KNOWN_LEAKS": 0, ... },
        "2010": { ... },
        ...
      }
    },
    ...
  }

Null values are dropped from each year dict to minimize file size.
Floats are rounded to 3 decimal places.
"""

import os, json, math
import pandas as pd

HERE            = os.path.dirname(os.path.abspath(__file__))
SRC             = os.path.join(HERE, "..", "intermediate", "phmsa_all_years.csv")
PREDECESSOR_MAP = os.path.join(HERE, "..", "inputs", "phmsa_predecessor_map.json")
OUT_DIR         = os.path.join(HERE, "..", "final")
OUT_FILE        = os.path.join(OUT_DIR, "phmsa_timeseries.json")

# ---------------------------------------------------------------------------
# Columns to include in the timeseries JSON
# ---------------------------------------------------------------------------
KEY_COLS = ["OPERATOR_ID", "STOP", "REPORT_YEAR", "OPERATOR_NAME", "COMBINED_REPORT"]

METRIC_COLS = [
    # --- Infrastructure totals ---
    "MMILES_TOTAL", "NUM_SRVCS_TOTAL", "AVERAGE_LENGTH",

    # --- Material summary (mains) ---
    # These are the form's Part B.1 general-table categories, and together they reconcile
    # to MMILES_TOTAL in 116 of 116 NH filings. Do NOT add the Part B.2 by-diameter totals
    # (MMILES_CI_WR_TOTAL and friends) alongside them: those are the SAME quantities
    # reported a second time, and the panel's % Iron sum would double-count cast iron.
    "MMILES_STEEL_UNP_BARE", "MMILES_STEEL_UNP_COATED",
    "MMILES_STEEL_CP_BARE", "MMILES_STEEL_CP_COATED",
    "MMILES_PLASTIC", "MMILES_CI", "MMILES_RCI", "MMILES_DI", "MMILES_CU", "MMILES_OTHER",

    # --- Plastic subtypes ---
    "MMILES_PE_TOTAL", "MMILES_ABS_TOTAL", "MMILES_OTH_PLSTC_TOTAL",

    # --- Size distribution (mains totals) ---
    "MMILES_LT2IN_TOTAL", "MMILES_2IN_TO_4IN_TOTAL",
    "MMILES_4IN_TO_8IN_TOTAL", "MMILES_8IN_TO_12IN_TOTAL", "MMILES_GT12IN_TOTAL",

    # --- Decade-installed mains ---
    "MMILES_BY_DCD_UNK",
    "MMILES_BY_DCD_PRE1940",     "MMILES_BY_DCD_1940_TO_1949",
    "MMILES_BY_DCD_1950_TO_1959","MMILES_BY_DCD_1960_TO_1969",
    "MMILES_BY_DCD_1970_TO_1979","MMILES_BY_DCD_1980_TO_1989",
    "MMILES_BY_DCD_1990_TO_1999","MMILES_BY_DCD_2000_TO_2009",
    "MMILES_BY_DCD_2010_TO_2019","MMILES_BY_DCD_2020_TO_2029",
    "MMILES_BY_DCD_TOTAL",

    # --- Decade-installed services ---
    "NUM_SRVS_BY_DCD_UNK",
    "NUM_SRVS_BY_DCD_PRE1940",     "NUM_SRVS_BY_DCD_1940_TO_1949",
    "NUM_SRVS_BY_DCD_1950_TO_1959","NUM_SRVS_BY_DCD_1960_TO_1969",
    "NUM_SRVS_BY_DCD_1970_TO_1979","NUM_SRVS_BY_DCD_1980_TO_1989",
    "NUM_SRVS_BY_DCD_1990_TO_1999","NUM_SRVS_BY_DCD_2000_TO_2009",
    "NUM_SRVS_BY_DCD_2010_TO_2019","NUM_SRVS_BY_DCD_2020_TO_2029",
    "NUM_SRVS_BY_DCD_TOTAL",

    # --- Service counts by material ---
    "NUM_SRVS_PLASTIC", "NUM_SRVS_CI", "NUM_SRVS_RCI", "NUM_SRVS_DI", "NUM_SRVS_CU",
    "NUM_SRVS_OTHER", "NUM_SRVS_STEEL_CP_COATED",
    "NUM_SRVS_STEEL_UNP_BARE", "NUM_SRVS_STEEL_UNP_COATED", "NUM_SRVS_STEEL_CP_BARE",

    # --- Leak summary ---
    "KNOWN_LEAKS", "FED_LAND_LEAKS_REPAIRED",
    "MECHANICAL_JOINT_LEAKS", "PERCENT_UNACC_GAS",

    # --- Leaks by cause — mains ---
    "TOTAL_LEAKS_COR_MAINS", "TOTAL_LEAKS_NF_MAINS", "TOTAL_LEAKS_EX_MAINS",
    "TOTAL_LEAKS_OF_DAM_MAINS", "TOTAL_LEAKS_MAT_WELD_MAINS",
    "TOTAL_LEAKS_EQ_MAINS", "TOTAL_LEAKS_OP_MAINS", "TOTAL_LEAKS_OT_MAINS",

    # --- Leaks by cause — services ---
    "TOTAL_LEAKS_COR_SRVS", "TOTAL_LEAKS_NF_SRVS", "TOTAL_LEAKS_EX_SRVS",
    "TOTAL_LEAKS_OF_DAM_SRVS", "TOTAL_LEAKS_MAT_WELD_SRVS",
    "TOTAL_LEAKS_EQ_SRVS", "TOTAL_LEAKS_OP_SRVS", "TOTAL_LEAKS_OT_SRVS",

    # --- Hazardous leaks by cause — mains ---
    "TOTAL_HAZLEAKS_COR_MAINS", "TOTAL_HAZLEAKS_NF_MAINS", "TOTAL_HAZLEAKS_EX_MAINS",
    "TOTAL_HAZLEAKS_OF_DAM_MAINS", "TOTAL_HAZLEAKS_MAT_WELD_MAINS",
    "TOTAL_HAZLEAKS_EQ_MAINS", "TOTAL_HAZLEAKS_OP_MAINS", "TOTAL_HAZLEAKS_OT_MAINS",

    # --- Hazardous leaks by cause — services ---
    "TOTAL_HAZLEAKS_COR_SRVS", "TOTAL_HAZLEAKS_NF_SRVS", "TOTAL_HAZLEAKS_EX_SRVS",
    "TOTAL_HAZLEAKS_OF_DAM_SRVS", "TOTAL_HAZLEAKS_MAT_WELD_SRVS",
    "TOTAL_HAZLEAKS_EQ_SRVS", "TOTAL_HAZLEAKS_OP_SRVS", "TOTAL_HAZLEAKS_OT_SRVS",

    # --- Excavation damage prevention (present ~2015+) ---
    "PARTDTOTDAMAGES", "PARTDTOTTICKETS",
]


def clean_val(v):
    """Return None for missing/inf; coerce numeric strings to float; round floats to 3 dp."""
    if v is None:
        return None
    # Coerce strings that should be numbers (e.g. object-dtype columns from older Excel files)
    if isinstance(v, str):
        v = v.strip()
        if v == '' or v.lower() in ('nan', 'none', 'null', 'na', 'n/a', '#n/a'):
            return None
        try:
            v = float(v)
        except ValueError:
            return v  # genuinely non-numeric string — keep as-is
    try:
        if math.isnan(v) or math.isinf(v):
            return None
        if isinstance(v, float):
            return round(v, 3)
        return v
    except TypeError:
        return v if v == v else None  # catches NaT-style objects


def main():
    print(f"Loading {SRC} ...")
    df = pd.read_csv(SRC, low_memory=False)
    print(f"  {len(df):,} rows × {len(df.columns)} columns")

    # Only keep columns we need
    keep = KEY_COLS + [c for c in METRIC_COLS if c in df.columns]
    if "OPERATOR_TYPE" in df.columns:   # ownership, as the operator itself reports it
        keep.append("OPERATOR_TYPE")
    for c in ("N_REPORTS",       # how many filings the year had before one was picked
              "STATE_MATCHED",   # row re-labelled from a combined STOP by continuity
              "SPLIT_ESTIMATE"): # combined multi-state total apportioned across states
        if c in df.columns:
            keep.append(c)
    missing = [c for c in METRIC_COLS if c not in df.columns]
    if missing:
        print(f"  WARNING: {len(missing)} metric columns not found and will be skipped:")
        for c in missing:
            print(f"    {c}")
    df = df[keep].copy()

    df["OPERATOR_ID"] = df["OPERATOR_ID"].astype(int)
    df["REPORT_YEAR"] = df["REPORT_YEAR"].astype(int)
    if "COMBINED_REPORT" not in df.columns:
        df["COMBINED_REPORT"] = 0
    df["COMBINED_REPORT"] = df["COMBINED_REPORT"].fillna(0).astype(int)

    out = {}
    metric_cols_present = [c for c in METRIC_COLS if c in df.columns]
    has_combined_col = "COMBINED_REPORT" in df.columns

    for (op_id, stop), grp in df.groupby(["OPERATOR_ID", "STOP"]):
        key = f"{op_id}_{stop}"
        # Most recent name for the operator (names can change slightly over years)
        name = grp.sort_values("REPORT_YEAR")["OPERATOR_NAME"].iloc[-1]

        year_data = {}
        for row in grp.itertuples(index=False):
            year_str = str(row.REPORT_YEAR)
            rec = {}
            for col in metric_cols_present:
                v = clean_val(getattr(row, col))
                if v is not None:
                    rec[col] = v
            # Include combined-report flag only when set (keeps JSON compact)
            if has_combined_col and getattr(row, "COMBINED_REPORT", 0):
                rec["COMBINED_REPORT"] = True
            if getattr(row, "SPLIT_ESTIMATE", 0):
                # our apportionment of a combined multi-state filing, not a filed figure
                rec["SPLIT_ESTIMATE"] = True
            n_rep = clean_val(getattr(row, "N_REPORTS", None))
            if n_rep and n_rep > 1:
                rec["_n_reports"] = int(n_rep)   # collected below, then removed
            if clean_val(getattr(row, "STATE_MATCHED", None)):
                rec["_state_matched"] = True     # ditto
            ot = getattr(row, "OPERATOR_TYPE", None)
            if isinstance(ot, str) and ot.strip():
                rec["OPERATOR_TYPE"] = ot.strip()
            year_data[year_str] = rec

        out[key] = {"name": name, "state": stop, "data": year_data}

    # Values are reported exactly as filed, including zeros that cannot be literal — a
    # utility with 1,409 miles of main and 0 service lines. PHMSA offers filers no way to
    # record "not reported" (the field is blank in at most two rows a year and never once
    # from 2004 on, while literal zeros run 18-60 a year), so a zero cannot be
    # distinguished from a missing figure and the map does not guess at it.
    #
    # What IS on the record is how many filings a year had. Where several exist the
    # pipeline picks the most complete one, so _multi_report lists those years and the
    # map notes that the figures come from one report of several.
    multi = matched = 0
    for key, entry in out.items():
        picks, relabelled = [], []
        for y, rec in entry["data"].items():
            if rec.pop("_n_reports", 0) > 1:
                picks.append(int(y))
            if rec.pop("_state_matched", False):
                relabelled.append(int(y))
        if picks:
            entry["_multi_report"] = sorted(picks)
            multi += len(picks)
        if relabelled:
            entry["_state_matched"] = sorted(relabelled)
            matched += len(relabelled)
    print(f"  {multi:,} operator-state-years had more than one filing (noted in the map)")
    print(f"  {matched:,} re-labelled from a combined STOP by continuity (also noted)")

    print(f"\nBuilding JSON for {len(out):,} operator-state keys ...")

    # ── Predecessor backfill (multi-pass until stable) ────────────────────────
    # Same mechanism as s08_build_eia_timeseries_json.py: successor operators that
    # took over a territory (mergers, sales, name changes) get missing years
    # backfilled from their predecessor's data.
    if os.path.exists(PREDECESSOR_MAP):
        with open(PREDECESSOR_MAP) as f:
            pred_map = json.load(f)
        print(f"\nApplying predecessor map ({PREDECESSOR_MAP}) ...")
        pairs = []
        windows = {}
        for successor_key, entry in pred_map.items():
            if successor_key.startswith("_"):
                continue
            if successor_key not in out:
                print(f"  WARNING: successor {successor_key} not in timeseries — skipping")
                continue
            for spec in entry.get("predecessors", []):
                # plain key, or {"id":..,"from":..,"to":..} to restrict the years it
                # supplies (needed when an entry fills LATER years, so that summing
                # does not also add it into the early ones)
                if isinstance(spec, dict):
                    pred_key = spec.get("id"); lo, hi = spec.get("from"), spec.get("to")
                else:
                    pred_key, lo, hi = spec, None, None
                if pred_key not in out:
                    print(f"  WARNING: predecessor {pred_key} not found — skipping")
                    continue
                pairs.append((pred_key, successor_key))
                windows[(pred_key, successor_key)] = (lo, hi)

        succ_preds = {}
        for pred_key, successor_key in pairs:
            succ_preds.setdefault(successor_key, []).append(pred_key)

        # Mileage and counts add; percentages and averages do not.
        def is_additive(key):
            return not (key.startswith("PERCENT_") or key.startswith("AVERAGE_")
                        or key == "COMBINED_REPORT")

        def magnitude(rec):
            return rec.get("MMILES_TOTAL") or rec.get("NUM_SRVCS_TOTAL") or 0

        provenance = {succ: {} for succ in succ_preds}   # succ → {pred_key: {years}}
        summed     = {succ: {} for succ in succ_preds}   # succ → {year: n_contributors}

        allow_level_change = {k for k, v in pred_map.items()
                              if isinstance(v, dict) and v.get("allow_level_change")}
        SANITY_METRIC = "MMILES_TOTAL"
        skipped_partial = 0
        pass_num = 0
        while True:
            pass_num += 1
            total_backfilled = 0
            for successor_key, preds in succ_preds.items():
                successor_data = out[successor_key]["data"]
                avail = {}
                for pred_key in preds:
                    lo, hi = windows.get((pred_key, successor_key), (None, None))
                    for yr in out[pred_key]["data"]:
                        y = int(yr)
                        if (lo is not None and y < lo) or (hi is not None and y > hi):
                            continue
                        avail.setdefault(yr, []).append(pred_key)
                for yr, contributors in avail.items():
                    if yr in successor_data:
                        continue
                    # Refuse a partial sum. If a predecessor whose span covers this year
                    # has no record for it, adding up only the others silently
                    # undercounts: Narragansett read 674 miles for 2000-2001 against a
                    # real 3,050 because New England Gas has a gap there. Leaving the
                    # year missing is honest; a wrong number is not.
                    gap = False
                    for pred_key in preds:
                        lo, hi = windows.get((pred_key, successor_key), (None, None))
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
                    # A real level change looks identical to a collapse from here, so the
                    # guard can reject good years. Northwest Natural Minnesota drops 145 to 78
                    # miles in 2002 and the successor's own 2004 reads 79.6, confirming the
                    # lower level is genuine — the guard was throwing away 2002 and 2003.
                    # allow_level_change opts a single successor out, and is only justified
                    # where the successor's own figures corroborate the drop.
                    if len(avail) >= 4 and successor_key not in allow_level_change:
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
                    inherit = {}
                    if any(r.get("COMBINED_REPORT") for r in recs):
                        inherit["COMBINED_REPORT"] = True
                    if any(r.get("SPLIT_ESTIMATE") for r in recs):
                        inherit["SPLIT_ESTIMATE"] = True
                    merged = {}
                    for r in recs:
                        for k, v in r.items():
                            if is_additive(k) and isinstance(v, (int, float)):
                                merged[k] = merged.get(k, 0) + v
                    biggest = max(recs, key=magnitude)
                    for k, v in biggest.items():
                        if not is_additive(k):
                            merged[k] = v
                    merged.update(inherit)
                    successor_data[yr] = merged
                    total_backfilled += 1
                    for p in contributors:
                        provenance[successor_key].setdefault(p, set()).add(int(yr))
                    if len(contributors) > 1:
                        summed[successor_key][int(yr)] = len(contributors)
            print(f"  Pass {pass_num}: {total_backfilled} year-records backfilled")
            if pass_num == 1 and skipped_partial:
                print(f"    {skipped_partial} year-records skipped: a contributing predecessor was missing that year")
            if total_backfilled == 0:
                break

        for successor_key, pred_years in provenance.items():
            if not pred_years:
                continue
            backfill_list = []
            for pred_key, yrs in pred_years.items():
                pred_name = out[pred_key]["name"]
                # When several utilities are summed and only one of them files across
                # states, the reader cannot tell which. Black Hills Wyoming sums three
                # predecessors and only SourceGas is multi-state, so say so per name.
                pd_data = out[pred_key]["data"]
                flags = [pd_data.get(str(y), {}) for y in yrs]
                # Carry the predecessor's operator id so the map can pull its incidents:
                # incidents are keyed on operator id, and the name alone cannot find them.
                item = {"name": pred_name, "from": min(yrs), "to": max(yrs),
                        "op": int(pred_key.rsplit("_", 1)[0])}
                if any(f.get("COMBINED_REPORT") for f in flags):
                    item["multistate"] = "combined"
                elif any(f.get("SPLIT_ESTIMATE") for f in flags):
                    item["multistate"] = "apportioned"
                backfill_list.append(item)
            backfill_list.sort(key=lambda x: x["from"])
            out[successor_key]["_backfill"] = backfill_list
            if summed[successor_key]:
                yrs = sorted(summed[successor_key])
                out[successor_key]["_summed"] = {
                    "from": yrs[0], "to": yrs[-1],
                    "n": max(summed[successor_key].values()),
                }
                print(f"  {successor_key}: {yrs[0]}-{yrs[-1]} summed from "
                      f"{max(summed[successor_key].values())} predecessors")

        for pred_key, successor_key in pairs:
            print(f"  {pred_key} → {successor_key}: {len(out[successor_key]['data'])} total years now in successor")
    else:
        print(f"\n(No phmsa_predecessor_map.json found — skipping backfill)")

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_FILE, "w") as f:
        json.dump(out, f, separators=(",", ":"))

    size_mb = os.path.getsize(OUT_FILE) / 1e6
    print(f"\nWrote {OUT_FILE}")
    print(f"  File size: {size_mb:.1f} MB")
    print(f"  Keys (operator-state pairs): {len(out):,}")

    # Sample verification
    sample_key = "18_KS"
    if sample_key in out:
        entry = out[sample_key]
        print(f"\nSample — {sample_key} ({entry['name']}):")
        years_avail = sorted(entry["data"].keys())
        print(f"  Years present: {years_avail}")
        yr = years_avail[-1]
        sample_rec = entry["data"][yr]
        print(f"  {yr} data ({len(sample_rec)} non-null fields):")
        for k, v in list(sample_rec.items())[:10]:
            print(f"    {k}: {v}")
        if len(sample_rec) > 10:
            print(f"    ... (+{len(sample_rec)-10} more)")

    # Coverage report
    print(f"\nColumn coverage across all year-records:")
    total_recs = sum(len(e["data"]) for e in out.values())
    col_counts = {}
    for entry in out.values():
        for yr_data in entry["data"].values():
            for col in yr_data:
                col_counts[col] = col_counts.get(col, 0) + 1
    for col in metric_cols_present:
        pct = 100 * col_counts.get(col, 0) / total_recs
        print(f"  {col:<45} {pct:5.1f}%")

    print("\nDone.")


if __name__ == "__main__":
    main()
