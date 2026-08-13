#!/usr/bin/env python3
"""Reviewable predecessor shortlist, ranked by CONTINUITY rather than name similarity.

Name matching is unreliable for successions (Ameren Illinois vs Illinois Power share
nothing; "Illinois Gas Co" scores 100 against NICOR's operator and is wrong). What
actually confirmed every case found so far is continuity: a predecessor whose series
ends the year before the successor's begins, at a comparable magnitude.

For each mapped entity starting after 1998, this finds same-state entities ending
just before, and scores:
  gap        years between predecessor's last and successor's first (0 = abuts)
  ratio      predecessor's last value / successor's first value (1.0 = continuous)
  sum_ratio  same, but summing all candidates that end in the same year (mergers)

Tiers: STRONG (abuts, single candidate continuous), SUM (abuts, only the combined
total is continuous — a merger), WEAK (abuts but magnitude does not line up).

Writes pred_shortlist.csv next to this script.
"""
import json, os, re, sys
from collections import defaultdict
from rapidfuzz import fuzz
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")

STOP = re.compile(r"\b(CITY|CITIES|TOWN|VILLAGE|BOROUGH|OF|THE|AND|INC|LLC|LP|CO|CORP|"
                  r"COMPANY|GAS|NATURAL|NAT|UTILITY|UTILITIES|UTIL|SYSTEM|SYSTEMS|SYS|"
                  r"DEPT|DEPARTMENT|MUNICIPAL|MUN|BOARD|BD|DIST|DISTRICT|SERVICE|"
                  r"SERVICES|SVC|ENERGY|DIV|DIVISION|PUBLIC|PUB|WORKS|AUTHORITY|AUTH|"
                  r"POWER|WATER|COUNTY|COUNTIES|ASSOCIATION|ASSN|COOPERATIVE|COOP)\b")


def core(s):
    s = re.sub(r"[^A-Z0-9 ]", " ", str(s).upper())
    return " ".join(w for w in STOP.sub(" ", s).split())


def place_ok(a, b):
    sa, sb = set(a.split()), set(b.split())
    return bool(sa and sb) and (sa == sb or sa <= sb or sb <= sa)



def concern(succ_name, pred_name, ns, ratio):
    """Flag rows that need a human look even when continuity is good. Small utilities
    can match on magnitude by coincidence, so an unrelated name is the real warning."""
    flags = []
    if not place_ok(core(succ_name), core(pred_name)) and ns < 50:
        flags.append("names unrelated")
    if ratio and not (0.9 <= ratio <= 1.1):
        flags.append("magnitude off")
    return "; ".join(flags)


def reach():
    """Entities the map can display, so a mapping actually improves coverage."""
    gj = json.load(open(os.path.join(MAPD, "intermediate/eia176_phmsa_for_mapping.geojson")))
    pmap = json.load(open(os.path.join(MAPD, "final/poly_map.json")))
    idmap = json.load(open(os.path.join(MAPD, "inputs/id_map.json")))
    rev = {v: k for k, v in idmap.items()}
    e, p = set(), set()
    for f in gj["features"]:
        pr = f["properties"]
        st = pr.get("geo_LOCATION") or pr.get("STATE")
        ov = pmap.get(f"{pr.get('geo_NAME')}|{st}")
        o, s = pr.get("phmsa_OPERATOR_ID"), pr.get("phmsa_STOP")
        if o is not None and s:
            p.add(f"{int(o)}_{s}")
        if ov:
            if ov.get("e"): e.add(ov["e"])
            if ov.get("p"): p.add(ov["p"])
            continue
        if pr.get("ID"):
            e.add(pr["ID"])
        elif o is not None and s and rev.get(f"{int(o)}_{s}"):
            e.add(rev[f"{int(o)}_{s}"])
    return e, p


def already_mapped(fn):
    fp = os.path.join(MAPD, fn)
    if not os.path.exists(fp):
        return set()
    pm = json.load(open(fp))
    done = set()
    for k, v in pm.items():
        if k.startswith("_") or not isinstance(v, dict):
            continue
        done.add(k)
        for s in v.get("predecessors", []):
            done.add(s["id"] if isinstance(s, dict) else s)
    return done


def run(path, label, metric, mapped_fn, reachable):
    d = json.load(open(path))
    done = already_mapped(mapped_fn)
    info = {}
    for k, v in d.items():
        ys = sorted(int(y) for y in v.get("data", {}))
        if not ys:
            continue
        info[k] = dict(name=v.get("name") or "", state=v.get("state"),
                       first=ys[0], last=ys[-1], years=set(ys), data=v["data"])
    by_state = defaultdict(list)
    for k, i in info.items():
        by_state[i["state"]].append(k)

    def val(k, y):
        return info[k]["data"].get(str(y), {}).get(metric) or 0

    rows = []
    for k, i in info.items():
        if i["first"] <= 1998 or k in done or k not in reachable:
            continue
        first_val = val(k, i["first"])
        cands = []
        for k2 in by_state[i["state"]]:
            if k2 == k or k2 in done:
                continue
            j = info[k2]
            gap = i["first"] - j["last"] - 1
            if j["last"] >= i["first"] or gap > 2:
                continue
            gained = len([y for y in j["years"] if y not in i["years"]])
            if not gained:
                continue
            cands.append((k2, j, gap, gained))
        if not cands:
            continue
        # group candidates ending in the same year — a merger shows up as a group
        best_end = max(c[1]["last"] for c in cands)
        group = [c for c in cands if c[1]["last"] == best_end]
        # A merger member must actually contribute. Without this, a real predecessor
        # gets grouped with tiny unrelated operators that happen to end the same year,
        # and the "sum" is really just the one big one.
        group = [c for c in group
                 if first_val and val(c[0], c[1]["last"]) / first_val >= 0.05]
        gsum = sum(val(c[0], c[1]["last"]) for c in group)
        sum_ratio = (gsum / first_val) if first_val else 0
        for k2, j, gap, gained in cands:
            r = (val(k2, j["last"]) / first_val) if first_val else 0
            ns = fuzz.token_set_ratio(i["name"].upper(), j["name"].upper())
            if gap == 0 and 0.85 <= r <= 1.18:
                tier = "STRONG"
            elif gap == 0 and len(group) > 1 and 0.85 <= sum_ratio <= 1.18 and k2 in [g[0] for g in group]:
                tier = "SUM"
            else:
                tier = "WEAK"
            rows.append(dict(dataset=label, succ=k, succ_name=i["name"], state=i["state"],
                             succ_first=i["first"], pred=k2, pred_name=j["name"],
                             pred_span=f"{j['first']}-{j['last']}", gap=gap,
                             ratio=round(r, 2), group_n=len(group),
                             sum_ratio=round(sum_ratio, 2), years_gained=gained,
                             name_score=round(ns), place_ok=place_ok(core(i["name"]), core(j["name"])),
                             impact=round(gained * max(first_val, 1)), tier=tier,
                             concern=concern(i["name"], j["name"], ns, r)))
    return rows


if __name__ == "__main__":
    re_e, re_p = reach()
    rows = run(os.path.join(MAPD, "final/phmsa_timeseries.json"), "PHMSA", "MMILES_TOTAL",
               "phmsa_predecessor_map.json", re_p)
    rows += run(os.path.join(MAPD, "final/eia_timeseries.json"), "EIA", "Residential Sales [VL]",
                "predecessor_map.json", re_e)
    df = pd.DataFrame(rows)
    order = {"STRONG": 0, "SUM": 1, "WEAK": 2}
    df["t"] = df.tier.map(order)
    df = df.sort_values(["t", "impact"], ascending=[True, False]).drop(columns="t")
    df.to_csv(os.path.join(HERE, "pred_shortlist.csv"), index=False)
    print(df.tier.value_counts().to_string())
    print(f"\nwrote {os.path.join(HERE, 'pred_shortlist.csv')}  ({len(df)} rows)")
    for tier in ("STRONG", "SUM"):
        sub = df[df.tier == tier]
        print(f"\n===== {tier} ({len(sub)}) =====")
        for r in sub.itertuples(index=False):
            print(f"  {r.dataset:5} {r.succ:12} {r.succ_name[:30]:32} {r.state} from {r.succ_first} "
                  f"<- {r.pred:12} {r.pred_name[:30]:32} {r.pred_span:10} "
                  f"ratio {r.ratio:5.2f} +{r.years_gained:2}y  ns {r.name_score:3}")
