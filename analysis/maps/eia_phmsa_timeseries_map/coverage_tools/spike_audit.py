#!/usr/bin/env python3
"""Find single-year spikes and dips in the PHMSA series.

The signature of a bad record is a year that disagrees with BOTH of its neighbours.
A genuine change — an acquisition, a divestiture — steps to a new level and stays
there, so comparing against both sides distinguishes a bad filing from real growth.

Checked on total main mileage and total services, plus the material categories, since
a filing can be right in total and wrong in the breakdown.

Combined multi-state filings are excluded: those legitimately repeat the whole
system's figures in each state, which is flagged in the map with a multi-state badge.

Writes spike_audit.csv next to this script.
"""
import json, os
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")

TOTALS = [("MMILES_TOTAL", "main miles"), ("NUM_SRVCS_TOTAL", "services")]
MATERIAL = ["MMILES_STEEL_UNP_BARE", "MMILES_STEEL_UNP_COATED", "MMILES_STEEL_CP_BARE",
            "MMILES_STEEL_CP_COATED", "MMILES_PLASTIC", "MMILES_CI", "MMILES_DI",
            "NUM_SRVS_PLASTIC", "NUM_SRVS_STEEL_CP_COATED", "NUM_SRVS_STEEL_UNP_BARE"]

LOW, HIGH = 0.6, 1.7          # dip below / spike above both neighbours
MIN_SCALE = 25                # ignore tiny systems where noise dominates


def spikes(ph, field, min_scale=MIN_SCALE, multi_only=None):
    """Anomalies in `field`. multi_only=True restricts to years PHMSA holds more than one
    filing for, False to single-filing years — the split matters because a multi-filing
    year is a pick between alternatives and a single-filing year has no alternative."""
    out = []
    for k, v in ph.items():
        d = v.get("data", {})
        multi = set(v.get("_multi_report") or [])
        ys = sorted(int(y) for y in d)
        for i in range(1, len(ys) - 1):
            y0, y1, y2 = ys[i - 1], ys[i], ys[i + 1]
            if y1 - y0 != 1 or y2 - y1 != 1:
                continue                      # need true neighbours
            r1 = d[str(y1)]
            if r1.get("COMBINED_REPORT"):
                continue
            if multi_only is not None and (y1 in multi) != multi_only:
                continue
            a = d[str(y0)].get(field)
            b = r1.get(field)
            c = d[str(y2)].get(field)
            if a is None or b is None or c is None:
                continue
            if max(a, c) < min_scale:
                continue
            lo, hi = min(a, c), max(a, c)
            if b < LOW * lo:
                kind, ref = "DIP", lo
            elif b > HIGH * hi:
                kind, ref = "SPIKE", hi
            else:
                continue
            out.append(dict(key=k, name=v.get("name", ""), state=v.get("state"),
                            field=field, year=y1, prev=a, value=b, next=c,
                            kind=kind, severity=round(max(ref / b if b else 999, b / ref), 2)))
    return out


if __name__ == "__main__":
    ph = json.load(open(os.path.join(MAPD, "final/phmsa_timeseries.json")))
    rows = []
    for f, _ in TOTALS:
        rows += spikes(ph, f)
    mat = []
    for f in MATERIAL:
        mat += spikes(ph, f, min_scale=100)
    df = pd.DataFrame(rows).sort_values("severity", ascending=False)
    dm = pd.DataFrame(mat).sort_values("severity", ascending=False)
    pd.concat([df, dm]).to_csv(os.path.join(HERE, "spike_audit.csv"), index=False)

    print(f"TOTALS — single-year spikes/dips: {len(df)}")
    for f, lab in TOTALS:
        s = df[df.field == f]
        print(f"  {lab:12} {len(s):4}  ({(s.kind=='DIP').sum()} dips, {(s.kind=='SPIKE').sum()} spikes)")
    print(f"  operator-states involved: {df.key.nunique()}")
    print(f"\nMATERIAL categories — single-year spikes/dips: {len(dm)}"
          f" across {dm.key.nunique() if len(dm) else 0} operator-states")

    mult = []
    for f, _ in TOTALS:
        mult += spikes(ph, f, multi_only=True)
    for f in MATERIAL:
        mult += spikes(ph, f, min_scale=100, multi_only=True)
    print(f"of which fall in a year with MULTIPLE filings on record: {len(mult)}"
          f"  (the map notes these; the figure shown is the most complete filing)")

    print("\nworst 20 on the totals:")
    for r in df.head(20).itertuples(index=False):
        print(f"  {r.kind:5} x{r.severity:<6.1f} {r.state} {r.year}  {r.name[:32]:34} "
              f"{r.field.replace('MMILES_TOTAL','mi').replace('NUM_SRVCS_TOTAL','svc'):3} "
              f"{r.prev:>10,.0f} -> {r.value:>10,.0f} -> {r.next:>10,.0f}")
    print(f"\nwrote spike_audit.csv")
