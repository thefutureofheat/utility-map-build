#!/usr/bin/env python3
"""Sweep every mapped polygon for a wrong-utility join.

Both NICOR and Delta were found by eye: a polygon inherited whichever EIA id the
fuzzy matcher picked, and nothing checked that the two sides were the same SIZE.
This does that check for all of them.

The test is EIA customers against PHMSA service lines. Every premise a utility
serves needs a service line, so for a correct join the two should be within a
factor of about two. NICOR read 8,056 EIA customers against ~800k PHMSA services.

Counted carefully:
  EIA customers  = residential + commercial + industrial, SALES and TRANSPORT
                   (transport matters: Atlanta Gas Light sells nothing but serves
                   1.5M customers, so sales-only would look like a mis-join)
  PHMSA services = NUM_SRVCS_TOTAL, skipping COMBINED_REPORT years where one
                   filing covers several states and its services are duplicated
                   into each of them

Writes join_sweep.csv next to this script.
"""
import json, os, re
import pandas as pd
from rapidfuzz import fuzz

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")

EIA_CT = [f"{s} {k} [CT]" for s in ("Residential", "Commercial", "Industrial")
          for k in ("Sales", "Transport")]


def load():
    gj = json.load(open(os.path.join(MAPD, "intermediate/eia176_phmsa_for_mapping.geojson")))
    pmap = json.load(open(os.path.join(MAPD, "final/poly_map.json")))
    idmap = json.load(open(os.path.join(MAPD, "inputs/id_map.json")))
    rev = {v: k for k, v in idmap.items()}
    eia = json.load(open(os.path.join(MAPD, "final/eia_timeseries.json")))
    ph = json.load(open(os.path.join(MAPD, "final/phmsa_timeseries.json")))
    return gj, pmap, rev, eia, ph


def resolve(p, pmap, rev):
    """Mirror the map's own resolveIds() so the sweep tests what users actually see."""
    st = p.get("geo_LOCATION") or p.get("STATE")
    o, s = p.get("phmsa_OPERATOR_ID"), p.get("phmsa_STOP")
    stop = s or p.get("geo_phmsa_STOP") or st
    pk = f"{int(o)}_{stop}" if o is not None and stop else None
    eid = p.get("ID")
    base = f"{p.get('geo_NAME')}|{st}"
    # match resolveIds(): the disambiguated key wins over the plain one
    ov = (pmap.get(f"{base}|{pk}") if pk else None) or pmap.get(base)
    if ov:
        eid = ov.get("e") or eid
        pk = ov.get("p") or pk
    if not eid and pk:
        eid = rev.get(pk)
    return eid, pk


def main():
    gj, pmap, rev, eia, ph = load()
    rows, seen = [], set()
    for f in gj["features"]:
        if not f.get("geometry"):
            continue
        p = f["properties"]
        eid, pk = resolve(p, pmap, rev)
        if not eid or not pk or (eid, pk) in seen:
            continue
        seen.add((eid, pk))
        e, q = eia.get(eid), ph.get(pk)
        if not e or not q:
            continue
        # latest year where both sides report, ignoring PHMSA combined filings
        yrs = sorted(set(e["data"]) & set(q["data"]), reverse=True)
        pick = None
        for y in yrs:
            if q["data"][y].get("COMBINED_REPORT"):
                continue
            svc = q["data"][y].get("NUM_SRVCS_TOTAL")
            cust = sum((e["data"][y].get(c) or 0) for c in EIA_CT)
            if svc and svc > 0 and cust > 0:
                pick = (y, cust, svc)
                break
        if not pick:
            continue
        y, cust, svc = pick
        ratio = cust / svc
        rows.append(dict(
            year=int(y), eia_id=eid, eia_name=e.get("name", ""), phmsa_key=pk,
            phmsa_name=q.get("name", ""), territory=p.get("geo_NAME"),
            state=p.get("geo_LOCATION") or p.get("STATE"),
            eia_customers=int(cust), phmsa_services=int(svc), ratio=round(ratio, 3),
            name_score=round(fuzz.token_set_ratio(e.get("name", "").upper(),
                                                  q.get("name", "").upper())),
            overridden=bool((pmap.get(f"{p.get('geo_NAME')}|{p.get('geo_LOCATION') or p.get('STATE')}|{pk}") if pk else None)
                            or pmap.get(f"{p.get('geo_NAME')}|{p.get('geo_LOCATION') or p.get('STATE')}")),
        ))

    df = pd.DataFrame(rows)
    df["severity"] = df.ratio.apply(lambda r: max(r, 1 / r) if r else 999)
    df = df.sort_values("severity", ascending=False)
    df.to_csv(os.path.join(HERE, "join_sweep.csv"), index=False)

    print(f"joins tested: {len(df)}")
    q = df.ratio.quantile([.05, .25, .5, .75, .95]).round(2)
    print(f"ratio percentiles  5%:{q[.05]}  25%:{q[.25]}  50%:{q[.5]}  75%:{q[.75]}  95%:{q[.95]}")
    for lo, hi, lab in [(0, .2, "EIA far SMALLER than PHMSA (the NICOR/Delta signature)"),
                        (5, 9e9, "EIA far LARGER than PHMSA")]:
        sub = df[(df.ratio >= lo) & (df.ratio < hi)]
        print(f"\n===== {lab}: {len(sub)} =====")
        for r in sub.itertuples(index=False):
            print(f"  ratio {r.ratio:>7.3f} {r.state} {r.year}  {r.eia_customers:>9,} cust vs "
                  f"{r.phmsa_services:>9,} svc  ns {r.name_score:>3}"
                  f"{'  [overridden]' if r.overridden else ''}")
            print(f"      EIA   {r.eia_id} {r.eia_name[:52]}")
            print(f"      PHMSA {r.phmsa_key} {r.phmsa_name[:52]}")
    print(f"\nwrote {os.path.join(HERE, 'join_sweep.csv')}")


main()
