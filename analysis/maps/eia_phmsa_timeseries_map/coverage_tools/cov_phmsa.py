#!/usr/bin/env python3
"""PHMSA main-mileage coverage only (the EIA side is unchanged this round).

Denominator: as-filed rows in the raw source, so a combined "TX LA MS" filing
counts its mileage once. Numerator: filings whose operator is reachable from a
map polygon, including predecessors backfilled into a reachable successor.
"""
import os, sys, json, glob, importlib.util
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.abspath(os.path.join(HERE, ".."))
GD = os.path.abspath(os.path.join(MAPD, "../../.."))
PHD = f"{GD}/resources/phmsa_gd_annual/raw"

spec = importlib.util.spec_from_file_location("bpt", f"{MAPD}/scripts/s06_build_phmsa_timeseries.py")
m = importlib.util.module_from_spec(spec); sys.modules["bpt"] = m
spec.loader.exec_module(m)

# reachable PHMSA operator keys
gj = json.load(open(f"{MAPD}/intermediate/eia176_phmsa_for_mapping.geojson"))
pmap = json.load(open(f"{MAPD}/final/poly_map.json"))
reach = set()
for f in gj["features"]:
    p = f["properties"]
    st = p.get("geo_LOCATION") or p.get("STATE")
    ov = pmap.get(f"{p.get('geo_NAME')}|{st}")
    if ov and ov.get("p"):
        reach.add(ov["p"])
    o, s = p.get("phmsa_OPERATOR_ID"), p.get("phmsa_STOP")
    if o is not None and s:
        reach.add(f"{int(o)}_{s}")
pm = json.load(open(f"{MAPD}/inputs/phmsa_predecessor_map.json"))
for k, v in pm.items():
    if k.startswith("_") or not isinstance(v, dict):
        continue
    if k in reach:
        # a spec is a plain key, or {"id":..,"from":..,"to":..} when it supplies only
        # some years — normalise to the key, the same way s07 does
        reach.update(spec["id"] if isinstance(spec, dict) else spec
                     for spec in v.get("predecessors", []))
print(f"reachable PHMSA keys: {len(reach)}")

f2010 = sorted(glob.glob(f"{PHD}/annual_gas_distribution_2010_present/annual_gas_distribution_20*.xlsx"))
f2004 = sorted(glob.glob(f"{PHD}/annual_gas_distribution_2004_2009/annual_gas_distribution_200*.xlsx"))
f1970 = sorted(glob.glob(f"{PHD}/annual_gas_distribution_1970_2003/annual_gas_distribution_199[7-9].xlsx") +
               glob.glob(f"{PHD}/annual_gas_distribution_1970_2003/annual_gas_distribution_200[0-3].xlsx"))
parts = [m.load_2010_file(p) for p in f2010] + [m.load_2004_file(p) for p in f2004] + \
        [m.load_1970_file(p) for p in f1970]
df = pd.concat(parts, ignore_index=True).dropna(subset=["MMILES_TOTAL"])

def mapped(r):
    if pd.isna(r.OPERATOR_ID):
        return False
    o = int(r.OPERATOR_ID)
    return any(f"{o}_{s}" in reach for s in m._STATE_RE.findall(str(r.STOP)))

df["mapped"] = [mapped(r) for r in df.itertuples(index=False)]
tot = df.groupby("REPORT_YEAR").MMILES_TOTAL.sum()
cov = df[df.mapped].groupby("REPORT_YEAR").MMILES_TOTAL.sum().reindex(tot.index).fillna(0)
out = pd.DataFrame({"year": tot.index, "pct": (cov / tot * 100).values})
out = out[(out.year >= 1997) & (out.year <= 2024)]
out.to_csv("/tmp/phmsa_cov_new.csv", index=False)
print(out.to_string(index=False))
print(f"\n>=90%: {(out.pct>=90).sum()}/{len(out)}   min {out.pct.min():.1f} ({int(out.loc[out.pct.idxmin(),'year'])})"
      f"   2024 {out[out.year==2024].pct.iloc[0]:.1f}")
