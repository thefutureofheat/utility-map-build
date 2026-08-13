#!/usr/bin/env python3
"""Rank predecessor opportunities for the early years.

A mapped utility whose series starts late is a candidate: some other entity in
the same state whose series ENDS just before it starts is a likely predecessor.
Ranked by the volume/mileage the predecessor would actually add to the map.
"""
import json, re
from collections import defaultdict
from rapidfuzz import fuzz

GD = "/Users/kieramurray/Library/CloudStorage/GoogleDrive-kiera@thefutureofheat.com/Shared drives/Intern & Fellow Projects/Kiera"
MAPD = f"{GD}/analysis/maps/eia_phmsa_timeseries_map"
DOC = "/tmp/utility-map/docs"

STOP = re.compile(r"\b(CITY|CITIES|TOWN|VILLAGE|BOROUGH|OF|THE|AND|INC|LLC|LP|CO|CORP|"
                  r"COMPANY|GAS|NATURAL|NAT|UTILITY|UTILITIES|UTIL|SYSTEM|SYSTEMS|SYS|"
                  r"DEPT|DEPARTMENT|MUNICIPAL|MUN|BOARD|BD|DIST|DISTRICT|SERVICE|"
                  r"SERVICES|SVC|ENERGY|DIV|DIVISION|PUBLIC|PUB|WORKS|AUTHORITY|AUTH|"
                  r"POWER|WATER|COUNTY|COUNTIES|ASSOCIATION|ASSN|COOPERATIVE|COOP)\b")


def core(s):
    s = re.sub(r"[^A-Z0-9 ]", " ", str(s).upper())
    return " ".join(w for w in STOP.sub(" ", s).split())


def reachable_eia():
    """EIA ids the map can actually display (polygon-backed, incl. poly_map)."""
    gj = json.load(open(f"{MAPD}/eia176_phmsa_for_mapping.geojson"))
    pmap = json.load(open(f"{MAPD}/poly_map.json"))
    idmap = json.load(open(f"{MAPD}/id_map.json"))
    rev = {v: k for k, v in idmap.items()}
    out = set()
    for f in gj["features"]:
        p = f["properties"]
        st = p.get("geo_LOCATION") or p.get("STATE")
        ov = pmap.get(f"{p.get('geo_NAME')}|{st}")
        if ov and ov.get("e"):
            out.add(ov["e"]); continue
        eid = p.get("ID")
        if eid:
            out.add(eid); continue
        o, s = p.get("phmsa_OPERATOR_ID"), p.get("phmsa_STOP")
        if o is not None and s:
            r = rev.get(f"{int(o)}_{s}")
            if r: out.add(r)
    return out


def run(path, label, metric, already, reach=None):
    d = json.load(open(path))
    pm = json.load(open(already)) if already else {"entries": {}}
    mapped_pred = set()
    for k, v in (pm.items() if isinstance(pm, dict) else []):
        if k.startswith("_") or not isinstance(v, dict):
            continue
        mapped_pred.update(v.get("predecessors", []))
        mapped_pred.add(k)

    info = {}
    for k, v in d.items():
        ys = sorted(int(y) for y in v.get("data", {}))
        if not ys:
            continue
        vals = [(r.get(metric) or 0) for r in v["data"].values()]
        info[k] = dict(name=(v.get("name") or ""), state=v.get("state"),
                       first=ys[0], last=ys[-1], years=set(ys),
                       size=max(vals) if vals else 0)

    by_state = defaultdict(list)
    for k, i in info.items():
        by_state[i["state"]].append(k)

    rows = []
    for k, i in info.items():
        if i["first"] <= 1998:
            continue                                  # already covers the early era
        if reach is not None and k not in reach:
            continue                                  # not displayable on the map
        if k in mapped_pred:
            continue                                  # already handled
        cn = core(i["name"])
        best = None
        for k2 in by_state[i["state"]]:
            if k2 == k:
                continue
            j = info[k2]
            if j["last"] >= i["first"]:
                continue                              # must end before this one starts
            if j["first"] > i["first"] - 1:
                continue
            sc = fuzz.token_set_ratio(i["name"].upper(), j["name"].upper())
            gain = sum(1 for y in j["years"] if y not in i["years"])
            cand = (gain, sc, k2)
            if best is None or cand > best:
                best = cand
        if not best:
            continue
        gain, sc, k2 = best
        j = info[k2]
        rows.append(dict(succ=k, succ_name=i["name"], state=i["state"],
                         starts=i["first"], size=i["size"],
                         pred=k2, pred_name=j["name"],
                         pred_span=f"{j['first']}-{j['last']}", years_gained=gain,
                         score=sc, place_ok=core(j["name"]) and cn and
                         (set(cn.split()) <= set(core(j['name']).split()) or
                          set(core(j['name']).split()) <= set(cn.split()))))
    rows.sort(key=lambda r: -(r["size"] * r["years_gained"]))
    print(f"\n=== {label}: {len(rows)} mapped utilities starting after 1998 with a plausible predecessor ===")
    print(f"{'succ':12} {'name':30} {'st':3} {'from':5} {'pred name':30} {'span':10} {'+yrs':4} {'sc':3} place")
    for r in rows[:20]:
        print(f"{r['succ']:12} {r['succ_name'][:29]:30} {r['state']:3} {r['starts']:5} "
              f"{r['pred_name'][:29]:30} {r['pred_span']:10} {r['years_gained']:4} {r['score']:3.0f} "
              f"{'Y' if r['place_ok'] else '-'}")
    return rows


reach = reachable_eia()
print(f"map-displayable EIA ids: {len(reach)}")
e = run(f"{DOC}/eia_timeseries.json", "EIA sales volume", "Residential Sales [VL]",
        f"{MAPD}/predecessor_map.json", reach)
p = run(f"{DOC}/phmsa_timeseries.json", "PHMSA main mileage", "MMILES_TOTAL",
        f"{MAPD}/phmsa_predecessor_map.json", None)
json.dump({"eia": e, "phmsa": p}, open("/tmp/pred_candidates.json", "w"), indent=1)
print("\nwrote /tmp/pred_candidates.json")
