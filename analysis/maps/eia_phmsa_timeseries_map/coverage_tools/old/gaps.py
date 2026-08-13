#!/usr/bin/env python3
"""Classify interior year gaps (missing years surrounded by present years).

Predecessor mapping can only fix a gap when some OTHER entity holds those years.
So split gaps into:
  alias-fixable  - a similarly-named entity in the same state has the gap years
  absent         - nobody has them; the source simply has no filing
"""
import json
from collections import defaultdict
from rapidfuzz import fuzz

PH = "/tmp/utility-map/docs/phmsa_timeseries.json"
EI = "/tmp/utility-map/docs/eia_timeseries.json"


def interior_gaps(years):
    ys = sorted(years)
    return [y for y in range(ys[0], ys[-1] + 1) if y not in set(ys)]


def analyse(path, label, name_of, state_of, years_of, size_of):
    d = json.load(open(path))
    by_state = defaultdict(list)
    for k, v in d.items():
        by_state[state_of(v)].append((k, name_of(v), set(years_of(v))))

    alias, absent = [], []
    for k, v in d.items():
        ys = years_of(v)
        if len(ys) < 2:
            continue
        gaps = interior_gaps(ys)
        if not gaps:
            continue
        nm = name_of(v).upper()
        covered = set()
        who = None
        for k2, n2, y2 in by_state[state_of(v)]:
            if k2 == k:
                continue
            if fuzz.token_set_ratio(nm, n2.upper()) < 88:
                continue
            hit = set(gaps) & y2
            if hit:
                covered |= hit
                who = who or n2
        rec = (k, name_of(v), len(gaps), gaps[:6], size_of(v), who)
        (alias if covered else absent).append(rec)

    print(f"\n=== {label} ===")
    print(f"  entities with an interior gap : {len(alias) + len(absent)}")
    print(f"    a similar entity HAS those years (predecessor/alias fixable) : {len(alias)}")
    print(f"    nobody has them (missing from source)                       : {len(absent)}")
    if alias:
        print("  largest alias-fixable:")
        for r in sorted(alias, key=lambda x: -(x[4] or 0))[:10]:
            print(f"    {r[0]:12} {r[1][:34]:36} gaps={r[2]:2} {r[3]}  ~ {r[5]}")
    print("  largest genuinely-absent:")
    for r in sorted(absent, key=lambda x: -(x[4] or 0))[:8]:
        print(f"    {r[0]:12} {r[1][:34]:36} gaps={r[2]:2} {r[3]}")


analyse(PH, "PHMSA (main mileage)",
        name_of=lambda v: v.get("name") or "",
        state_of=lambda v: v.get("state"),
        years_of=lambda v: [int(y) for y in v.get("data", {})],
        size_of=lambda v: max((r.get("MMILES_TOTAL") or 0)
                              for r in v.get("data", {}).values()) if v.get("data") else 0)

analyse(EI, "EIA (sales volume)",
        name_of=lambda v: v.get("name") or "",
        state_of=lambda v: v.get("state"),
        years_of=lambda v: [int(y) for y in v.get("data", {})],
        size_of=lambda v: max((r.get("Residential Sales [VL]") or 0)
                              for r in v.get("data", {}).values()) if v.get("data") else 0)
