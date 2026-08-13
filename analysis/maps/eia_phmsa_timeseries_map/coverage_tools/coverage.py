#!/usr/bin/env python3
"""Coverage audit: what share of the raw source data actually reaches the map?

EIA metric      : sales volume, LINE 1010-1060, ATYPE=VL, RKEY=1
EIA denominator : distribution-type filers only (those reporting residential or
                  commercial customers that year), which excludes interstate
                  pipelines, LNG and storage operators that will never have a
                  distribution territory
PHMSA metric    : MMILES_TOTAL, 1997+, counted at the AS-FILED level so one
                  combined "TX LA MS" filing contributes its mileage once

"On the map" = reachable from a polygon that has geometry: matched on ID, via the
poly_map override, via the id_map reverse lookup, or as a predecessor backfilled
into a reachable successor.

Writes eia_coverage.csv / phmsa_coverage.csv next to this script.
"""
import os, sys, json, glob, importlib.util
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")
GD = os.path.abspath(os.path.join(MAPD, "../../.."))
PHD = os.path.join(GD, "resources/phmsa_gd_annual/raw")
EIA_CSV = os.path.join(GD, "resources/eia176/processed/all_data_176_labeled.csv")


def load_build_module():
    p = os.path.join(MAPD, "scripts/s06_build_phmsa_timeseries.py")
    spec = importlib.util.spec_from_file_location("bpt", p)
    m = importlib.util.module_from_spec(spec)
    sys.modules["bpt"] = m
    spec.loader.exec_module(m)
    return m


def build_reach():
    gj = json.load(open(os.path.join(MAPD, "intermediate/eia176_phmsa_for_mapping.geojson")))
    idmap = json.load(open(os.path.join(MAPD, "inputs/id_map.json")))
    rev = {v: k for k, v in idmap.items()}
    pmap = {}
    pp = os.path.join(MAPD, "final/poly_map.json")
    if os.path.exists(pp):
        pmap = json.load(open(pp))

    eia, phmsa, superseded, still = set(), set(), set(), set()
    for f in gj["features"]:
        if not f.get("geometry"):
            continue
        p = f["properties"]
        st = p.get("geo_LOCATION") or p.get("STATE")
        key = f"{p.get('geo_NAME')}|{st}"
        ov = pmap.get(key)
        o, s = p.get("phmsa_OPERATOR_ID"), p.get("phmsa_STOP")
        bph = f"{int(o)}_{s}" if o is not None and s else None
        if bph:
            phmsa.add(bph)
        if ov:
            if ov.get("e"):
                eia.add(ov["e"])
                if p.get("ID") and p["ID"] != ov["e"]:
                    superseded.add(p["ID"])
            if ov.get("p"):
                phmsa.add(ov["p"])
            continue
        if p.get("ID"):
            eia.add(p["ID"]); still.add(p["ID"]); continue
        if bph and rev.get(bph):
            eia.add(rev[bph])
    eia -= (superseded - still)

    for fn, s in [("predecessor_map.json", eia), ("phmsa_predecessor_map.json", phmsa)]:
        fp = os.path.join(MAPD, fn)
        if not os.path.exists(fp):
            continue
        pm = json.load(open(fp))
        for k, v in pm.items():
            if k.startswith("_") or not isinstance(v, dict):
                continue
            if k in s:
                # a predecessor may be a plain id or {"id":..,"from":..,"to":..}
                for spec in v.get("predecessors", []):
                    s.add(spec["id"] if isinstance(spec, dict) else spec)
    return eia, phmsa


def eia_coverage(reach):
    df = pd.read_csv(EIA_CSV, low_memory=False)
    df = df[df.RKEY == 1]
    d = df[(df.ATYPE == "CT") & (df.LINE.isin([1010, 1020, 1110, 1120])) & (df.VALUE > 0)]
    distr = set(map(tuple, d[["YEAR", "ID"]].drop_duplicates().values))
    v = df[(df.ATYPE == "VL") & (df.LINE.between(1010, 1060))].copy()
    v = v[[(y, i) in distr for y, i in zip(v.YEAR, v.ID)]]
    tot = v.groupby("YEAR").VALUE.sum()
    cov = v[v.ID.isin(reach)].groupby("YEAR").VALUE.sum().reindex(tot.index).fillna(0)
    n_t = v.groupby("YEAR").ID.nunique()
    n_c = v[v.ID.isin(reach)].groupby("YEAR").ID.nunique().reindex(tot.index).fillna(0)
    return pd.DataFrame({"year": tot.index, "pct": (cov / tot * 100).values,
                         "n_mapped": n_c.values.astype(int), "n_filers": n_t.values})


def phmsa_coverage(m, reach):
    f10 = sorted(glob.glob(f"{PHD}/annual_gas_distribution_2010_present/annual_gas_distribution_20*.xlsx"))
    f04 = sorted(glob.glob(f"{PHD}/annual_gas_distribution_2004_2009/annual_gas_distribution_200*.xlsx"))
    f97 = sorted(glob.glob(f"{PHD}/annual_gas_distribution_1970_2003/annual_gas_distribution_199[7-9].xlsx") +
                 glob.glob(f"{PHD}/annual_gas_distribution_1970_2003/annual_gas_distribution_200[0-3].xlsx"))
    parts = [m.load_2010_file(p) for p in f10] + [m.load_2004_file(p) for p in f04] + \
            [m.load_1970_file(p) for p in f97]
    df = pd.concat(parts, ignore_index=True).dropna(subset=["MMILES_TOTAL"])

    def mapped(r):
        if pd.isna(r.OPERATOR_ID):
            return False
        o = int(r.OPERATOR_ID)
        return any(f"{o}_{s}" in reach for s in m._STATE_RE.findall(str(r.STOP)))

    df["mapped"] = [mapped(r) for r in df.itertuples(index=False)]
    tot = df.groupby("REPORT_YEAR").MMILES_TOTAL.sum()
    cov = df[df.mapped].groupby("REPORT_YEAR").MMILES_TOTAL.sum().reindex(tot.index).fillna(0)
    n_t = df.groupby("REPORT_YEAR").size()
    n_c = df[df.mapped].groupby("REPORT_YEAR").size().reindex(tot.index).fillna(0)
    out = pd.DataFrame({"year": tot.index, "pct": (cov / tot * 100).values,
                        "n_mapped": n_c.values.astype(int), "n_filings": n_t.values})
    return out[(out.year >= 1997) & (out.year <= 2024)]


if __name__ == "__main__":
    re_eia, re_ph = build_reach()
    print(f"reachable: {len(re_eia)} EIA ids, {len(re_ph)} PHMSA keys\n")
    e = eia_coverage(re_eia)
    e.to_csv(os.path.join(HERE, "eia_coverage.csv"), index=False)
    print("EIA sales-volume coverage:")
    print(e.to_string(index=False))
    m = load_build_module()
    p = phmsa_coverage(m, re_ph)
    p.to_csv(os.path.join(HERE, "phmsa_coverage.csv"), index=False)
    print("\nPHMSA main-mileage coverage:")
    print(p.to_string(index=False))
    for lab, df_, col in [("EIA", e, "pct"), ("PHMSA", p, "pct")]:
        print(f"\n{lab}: 2024 {df_[df_.year == 2024][col].iloc[0]:.1f}%  "
              f"min {df_[col].min():.1f}%  years>=90%: {(df_[col] >= 90).sum()}/{len(df_)}")
