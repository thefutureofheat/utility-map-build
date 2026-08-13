#!/usr/bin/env python3
"""Audit every predecessor mapping for an incomplete merge.

A correct mapping joins seamlessly: the predecessor's last year and the successor's
first own year should be comparable. A large step means the predecessor set is
incomplete — Black Hills Wyoming jumps 419 to 3,396 miles because only one of its
predecessors was mapped.

Two checks per successor:
  boundary   predecessor total in the handover year vs the successor's first own year
  partial    a summed year where a predecessor whose span covers it has no record,
             so the sum silently undercounts (Narragansett 2000-2001 read 674 miles
             against a real 3,050 because New England Gas has a gap there)

For anything flagged it looks for same-state entities ending in the handover year
that would close the gap.
"""
import json, os, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")

SETS = [("PHMSA", "phmsa_predecessor_map.json", "phmsa_timeseries.json", "MMILES_TOTAL"),
        # Customers, not volume, for EIA: sales volume swings with the weather, so a
        # correct merge can look 24% out. Minnesota Energy Resources' two divisions
        # matched their successor to 0.998 on customers but only 0.76 on volume,
        # because 2012 was a warm winter (70 Mcf/customer) and 2013 a cold one (92).
        ("EIA", "predecessor_map.json", "eia_timeseries.json", "Residential Sales [CT]")]


def spec_id(s):
    return s["id"] if isinstance(s, dict) else s


def spec_window(s):
    return (s.get("from"), s.get("to")) if isinstance(s, dict) else (None, None)


for label, mapfn, tsfn, metric in SETS:
    mp = os.path.join(MAPD, mapfn)
    if not os.path.exists(mp):
        continue
    pm = json.load(open(mp))
    ts = json.load(open(os.path.join(MAPD, tsfn)))

    # the successor's OWN years are the backfilled ones removed
    def own_years(k):
        v = ts.get(k) or {}
        allv = {int(y) for y in v.get("data", {})}
        bf = set()
        for b in v.get("_backfill", []):
            bf |= set(range(b["from"], b["to"] + 1))
        return sorted(allv - bf), sorted(allv)

    def val(k, y):
        return (ts.get(k) or {}).get("data", {}).get(str(y), {}).get(metric) or 0

    print(f"\n{'='*78}\n{label}\n{'='*78}")
    by_state = defaultdict(list)
    for k, v in ts.items():
        ys = sorted(int(y) for y in v.get("data", {}))
        if ys:
            by_state[v.get("state")].append((k, v.get("name") or "", ys[0], ys[-1]))

    flagged = []
    for succ, entry in pm.items():
        if succ.startswith("_") or not isinstance(entry, dict):
            continue
        if succ not in ts:
            continue
        preds = [spec_id(s) for s in entry.get("predecessors", [])]
        wins = {spec_id(s): spec_window(s) for s in entry.get("predecessors", [])}
        own, allyrs = own_years(succ)
        if not own or not preds:
            continue
        first_own = own[0]
        # predecessors that supply the year immediately before, honouring windows
        contrib, spanning = [], []
        for p in preds:
            lo, hi = wins.get(p, (None, None))
            pys = sorted(int(y) for y in (ts.get(p) or {}).get("data", {}))
            if not pys:
                continue
            eligible = [y for y in pys
                        if (lo is None or y >= lo) and (hi is None or y <= hi)]
            if not eligible:
                continue
            if max(eligible) == first_own - 1:
                contrib.append(p)
            if min(eligible) <= first_own - 1 <= max(eligible):
                spanning.append(p)
        if not contrib:
            continue
        # Compare the SERIES either side of the handover rather than recomputing from
        # predecessors that end exactly the prior year. A correct merge can leave the
        # immediately preceding year skipped as a partial sum (Narragansett 2001), and
        # judging by that year alone reported a fixed merge as still broken.
        prior = [y for y in allyrs if y < first_own]
        if not prior:
            continue
        pred_tot = val(succ, max(prior))
        succ_val = val(succ, first_own)
        if not pred_tot or not succ_val:
            continue
        ratio = pred_tot / succ_val
        # partial-sum years: a spanning predecessor with no record that year
        partial = []
        for y in range(min(min(int(x) for x in (ts.get(p) or {}).get('data', {}) or [9999]) for p in spanning) if spanning else first_own, first_own):
            present = [p for p in spanning if str(y) in (ts.get(p) or {}).get("data", {})]
            if present and len(present) < len(spanning):
                partial.append(y)
        if not (0.7 <= ratio <= 1.4) or partial:
            flagged.append((succ, ts[succ].get("name", ""), ratio, pred_tot, succ_val,
                            first_own, contrib, partial, ts[succ].get("state")))

    if not flagged:
        print("  no incomplete merges detected")
    for succ, name, ratio, pt, sv, fy, contrib, partial, st in sorted(flagged, key=lambda x: x[2]):
        print(f"\n  {succ}  {name[:44]}  ({st})")
        print(f"    predecessors supply {pt:,.0f} in {fy-1}; successor reports {sv:,.0f} in {fy}"
              f"   ratio {ratio:.2f}")
        if partial:
            print(f"    PARTIAL SUM years (a contributing predecessor has no record): {partial}")
        if not (0.7 <= ratio <= 1.4):
            need = sv - pt
            print(f"    looks INCOMPLETE — about {need:,.0f} unaccounted for. candidates ending {fy-1}:")
            mapped = set(contrib) | {succ}
            for k, n, a, b in sorted(by_state.get(st, []), key=lambda x: -val(x[0], fy - 1)):
                if k in mapped or b != fy - 1:
                    continue
                v = val(k, fy - 1)
                if v <= 0:
                    continue
                print(f"        {k:12} {n[:40]:42} {a}-{b}  {v:,.0f}"
                      f"{'   <-- closes the gap' if 0.7 <= (pt+v)/sv <= 1.4 else ''}")
