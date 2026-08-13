#!/usr/bin/env python3
"""
generate_predecessor_candidates.py

Scans eia_timeseries.json for pairs of utilities in the same state where one
ends shortly before the other begins, suggesting a rename or acquisition.

Outputs suggested_predecessors.csv for manual review.  Once you've verified
which pairs are correct, add them to predecessor_map.json and re-run
s08_build_eia_timeseries_json.py to backfill the historical data.

Usage (from repo root):
    python3 "analysis/maps/eia_phmsa_timeseries_map/generate_predecessor_candidates.py"
"""

import os, json, csv
from difflib import SequenceMatcher

HERE     = os.path.dirname(os.path.abspath(__file__))
SRC      = os.path.join(HERE, "eia_timeseries.json")
PRED_MAP = os.path.join(HERE, "predecessor_map.json")
OUT_CSV  = os.path.join(HERE, "suggested_predecessors.csv")

MAX_GAP_YEARS    = 3   # predecessor can end up to this many years before successor starts
MIN_OVERLAP_WARN = 0   # flag pairs that overlap (both active same year)


def name_similarity(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def main():
    print(f"Loading {SRC} ...")
    with open(SRC) as f:
        eia = json.load(f)
    print(f"  {len(eia):,} entries")

    # Load existing predecessor_map to skip already-mapped successors
    already_mapped = set()
    if os.path.exists(PRED_MAP):
        with open(PRED_MAP) as f:
            pm = json.load(f)
        for k, v in pm.items():
            if not k.startswith("_"):
                already_mapped.add(k)
                for pred in v.get("predecessors", []):
                    already_mapped.add(pred)

    # Build per-state index: state → list of {id, name, min_yr, max_yr}
    by_state = {}
    for eid, entry in eia.items():
        if eid.startswith("_"):
            continue
        state = entry.get("state", "")
        years = [int(y) for y in entry["data"].keys()]
        if not years:
            continue
        by_state.setdefault(state, []).append({
            "id":      eid,
            "name":    entry["name"],
            "min_yr":  min(years),
            "max_yr":  max(years),
            "n_years": len(years),
        })

    candidates = []
    for state, entries in by_state.items():
        # Potential predecessors: stopped before 2024
        stoppers = [e for e in entries if e["max_yr"] < 2024]
        # Potential successors: started after 1997
        starters = [e for e in entries if e["min_yr"] > 1997]

        for succ in starters:
            for pred in stoppers:
                if pred["id"] == succ["id"]:
                    continue
                gap = succ["min_yr"] - pred["max_yr"]
                if gap < 1 or gap > MAX_GAP_YEARS:
                    continue
                sim = name_similarity(pred["name"], succ["name"])
                candidates.append({
                    "successor_id":    succ["id"],
                    "successor_name":  succ["name"],
                    "successor_start": succ["min_yr"],
                    "predecessor_id":  pred["id"],
                    "predecessor_name": pred["name"],
                    "predecessor_end": pred["max_yr"],
                    "gap_years":       gap,
                    "name_similarity": round(sim, 2),
                    "state":           state,
                    "already_mapped":  succ["id"] in already_mapped or pred["id"] in already_mapped,
                })

    # Sort: already-mapped first (to show them at top for reference), then by
    # name similarity descending (high similarity = likely rename, not acquisition)
    candidates.sort(key=lambda c: (-c["name_similarity"], c["state"], c["successor_start"]))

    # Write CSV
    fieldnames = [
        "state", "successor_id", "successor_name", "successor_start",
        "predecessor_id", "predecessor_name", "predecessor_end",
        "gap_years", "name_similarity", "already_mapped",
    ]
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(candidates)

    print(f"\nFound {len(candidates):,} candidate predecessor→successor pairs")
    print(f"  Already mapped (for reference): {sum(1 for c in candidates if c['already_mapped'])}")
    print(f"  New candidates: {sum(1 for c in candidates if not c['already_mapped'])}")
    print(f"\nTop 20 by name similarity (most likely renames):")
    for c in candidates[:20]:
        flag = " [already mapped]" if c["already_mapped"] else ""
        print(f"  {c['predecessor_id']} ({c['predecessor_name'][:30]}, ends {c['predecessor_end']})")
        print(f"    → {c['successor_id']} ({c['successor_name'][:30]}, starts {c['successor_start']})")
        print(f"       state={c['state']}  gap={c['gap_years']}yr  name_sim={c['name_similarity']}{flag}")

    print(f"\nFull list written to {OUT_CSV}")
    print("Review the CSV, then add confirmed pairs to predecessor_map.json.")


if __name__ == "__main__":
    main()
