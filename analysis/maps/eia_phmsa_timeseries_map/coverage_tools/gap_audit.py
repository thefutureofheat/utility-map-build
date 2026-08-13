#!/usr/bin/env python3
"""What is left on the table, from both directions.

  A) polygons on the map with no data attached  — geometry looking for a utility
  B) matched EIA/PHMSA pairs with no geometry   — a utility looking for geometry

These are two sides of one problem, so the interesting number is the overlap: an
unclaimed polygon and a homeless pair that plausibly belong together. What remains
outside the overlap is a hard limit — geometry that exists for no filer, or filers
for whom no boundary was ever drawn.

Name matching uses the place-token guard: strip generic utility words and require
the remaining place tokens to nest. Scoring alone is what put NICOR on the wrong
polygon.

Writes gap_audit_polygons.csv and gap_audit_pairs.csv next to this script.
"""
import json, os, re
from collections import defaultdict
import pandas as pd
from rapidfuzz import fuzz

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")
MERGE = os.path.join(MAPD, "../merging eia phmsa geojson/eia176_geojson_merged.geojson")

STOP = re.compile(r"\b(CITY|CITIES|TOWN|VILLAGE|BOROUGH|OF|THE|AND|INC|LLC|LP|CO|CORP|"
                  r"COMPANY|GAS|NATURAL|NAT|UTILITY|UTILITIES|UTIL|SYSTEM|SYSTEMS|SYS|"
                  r"DEPT|DEPARTMENT|MUNICIPAL|MUN|BOARD|BD|DIST|DISTRICT|SERVICE|"
                  r"SERVICES|SVC|ENERGY|DIV|DIVISION|PUBLIC|PUB|WORKS|AUTHORITY|AUTH|"
                  r"POWER|WATER|COUNTY|COUNTIES|ASSOCIATION|ASSN|COOPERATIVE|COOP)\b")


def core(s):
    s = re.sub(r"[^A-Z0-9 ]", " ", str(s).upper())
    return " ".join(w for w in STOP.sub(" ", s).split())


def nest(a, b):
    sa, sb = set(a.split()), set(b.split())
    return bool(sa and sb) and (sa == sb or sa <= sb or sb <= sa)


def plausible(n1, n2):
    return fuzz.token_set_ratio(str(n1).upper(), str(n2).upper()) >= 80 and nest(core(n1), core(n2))


tiled = json.load(open(os.path.join(MAPD, "eia176_phmsa_for_mapping.geojson")))
pmap = json.load(open(os.path.join(MAPD, "poly_map.json")))
eia = json.load(open(os.path.join(MAPD, "eia_timeseries.json")))
ph = json.load(open(os.path.join(MAPD, "phmsa_timeseries.json")))
idmap = json.load(open(os.path.join(MAPD, "id_map.json")))


def poly_ids(p):
    """What the map resolves for this polygon, mirroring resolveIds()."""
    st = p.get("geo_LOCATION") or p.get("STATE")
    o = p.get("phmsa_OPERATOR_ID")
    stop = p.get("phmsa_STOP") or p.get("geo_phmsa_STOP") or st
    pk = f"{int(o)}_{stop}" if o is not None and stop else None
    eid = p.get("ID")
    ov = (pmap.get(f"{p.get('geo_NAME')}|{st}|{pk}") if pk else None) or pmap.get(f"{p.get('geo_NAME')}|{st}")
    if ov:
        eid = ov.get("e") or eid
        pk = ov.get("p") or pk
    return eid, pk, st


# ── who is already spoken for ────────────────────────────────────────────────
used_eia, used_ph, blank = set(), set(), []
for f in tiled["features"]:
    if not f.get("geometry"):
        continue
    p = f["properties"]
    eid, pk, st = poly_ids(p)
    if eid:
        used_eia.add(eid)
    if pk:
        used_ph.add(pk)
    if not eid and not pk:
        blank.append((p.get("geo_NAME"), st))

# ── A) polygons with nothing attached, and what could fill them ─────────────
eia_by_state, ph_by_state = defaultdict(list), defaultdict(list)
for k, v in eia.items():
    if k not in used_eia:
        eia_by_state[v.get("state")].append((k, v.get("name") or ""))
for k, v in ph.items():
    if k not in used_ph:
        ph_by_state[v.get("state")].append((k, v.get("name") or ""))

rows_a = []
for name, st in blank:
    ec = [(k, n) for k, n in eia_by_state.get(st, []) if plausible(name, n)]
    pc = [(k, n) for k, n in ph_by_state.get(st, []) if plausible(name, n)]
    rows_a.append(dict(territory=name, state=st,
                       eia_candidate=ec[0][0] if ec else "", eia_cand_name=ec[0][1] if ec else "",
                       phmsa_candidate=pc[0][0] if pc else "", phmsa_cand_name=pc[0][1] if pc else "",
                       matchable=bool(ec or pc)))
A = pd.DataFrame(rows_a)

# ── B) matched pairs with no geometry, and whether a polygon could host them ─
merged = json.load(open(MERGE))
free_polys = defaultdict(list)
for name, st in blank:
    free_polys[st].append(name)

rows_b = []
for f in merged["features"]:
    if f.get("geometry"):
        continue
    p = f["properties"]
    eid, pn = p.get("ID"), p.get("phmsa_OPERATOR_NAME")
    if not eid or not pn:
        continue
    if eid in used_eia:
        continue                      # already re-homed onto a polygon
    st = str(p.get("EIA_state") or "").strip()
    cands = [t for t in free_polys.get(st, []) if plausible(p.get("Name"), t)]
    d = eia.get(eid, {}).get("data", {})
    vol = max((r.get("Residential Sales [VL]") or 0) for r in d.values()) if d else 0
    rows_b.append(dict(eia_id=eid, eia_name=p.get("Name"), state=st, phmsa_name=pn,
                       polygon_candidate=cands[0] if cands else "",
                       hostable=bool(cands), peak_res_vol=int(vol)))
B = pd.DataFrame(rows_b).sort_values("peak_res_vol", ascending=False)

A.to_csv(os.path.join(HERE, "gap_audit_polygons.csv"), index=False)
B.to_csv(os.path.join(HERE, "gap_audit_pairs.csv"), index=False)

print(f"polygons in tileset                     : {len(tiled['features'])}")
print(f"  with a utility resolved               : {len(tiled['features']) - len(blank)}")
print(f"  with nothing attached                 : {len(blank)}")
print(f"     of those, a plausible EIA filer    : {int((A.eia_candidate != '').sum())}")
print(f"     of those, a plausible PHMSA op     : {int((A.phmsa_candidate != '').sum())}")
print(f"     matchable either way               : {int(A.matchable.sum())}")
print(f"     no candidate at all                : {int((~A.matchable).sum())}")
print()
print(f"matched EIA/PHMSA pairs with no geometry : {len(B)}")
print(f"  a free polygon could host them         : {int(B.hostable.sum())}")
print(f"  no polygon available                   : {int((~B.hostable).sum())}")
print(f"  volume behind the hostable ones        : {B[B.hostable].peak_res_vol.sum():,} Mcf (peak res)")
print(f"  volume behind the unhostable ones      : {B[~B.hostable].peak_res_vol.sum():,} Mcf (peak res)")

if int(A.matchable.sum()):
    print("\n=== polygons that could be filled ===")
    for r in A[A.matchable].itertuples(index=False):
        tgt = f"EIA {r.eia_candidate} {r.eia_cand_name}" if r.eia_candidate else ""
        tgt += ("  " if tgt else "") + (f"PHMSA {r.phmsa_candidate} {r.phmsa_cand_name}" if r.phmsa_candidate else "")
        print(f"  {r.state} {str(r.territory)[:40]:42} <- {tgt}")

top = B[B.hostable].head(15)
if len(top):
    print("\n=== homeless pairs with a polygon available (largest first) ===")
    for r in top.itertuples(index=False):
        print(f"  {r.state} {str(r.eia_name)[:34]:36} peak {r.peak_res_vol:>11,} -> {str(r.polygon_candidate)[:38]}")
print(f"\nwrote gap_audit_polygons.csv and gap_audit_pairs.csv")
