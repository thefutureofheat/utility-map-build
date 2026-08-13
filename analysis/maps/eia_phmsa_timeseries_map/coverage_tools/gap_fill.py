#!/usr/bin/env python3
"""Find interior PHMSA gaps and the filing that covers each one, matched by SIZE.

gaps.py looks for a similarly-named entity holding the missing years. That misses the
cases that matter most: Atmos Mid-Tex's 2003 gap is filled by operator 31978 "TXU GAS
COMPANY", which shares no name tokens with "ATMOS ENERGY CORPORATION - MID-TEX" at all.
An operator ID change at a sale or reorganisation usually comes WITH a name change, so
name similarity is the wrong signal.

Size is the right one. A utility's mains and services barely move year to year, so the
filing that belongs in a gap is the one whose figures interpolate between the years
either side. Mid-Tex 2003 wanted ~26.5k miles and ~1.40M services, and 31978 filed
26,435 and 1,384,291.

Each candidate must:
  - be in the same state, and hold EVERY year of the gap
  - land within `TOL` of the interpolation on mileage AND services
  - not be a COMBINED_REPORT year (those repeat a whole system into each state)

Size alone is not enough, for two reasons. Small systems are all about the same size, so
a 30-mile gap matches every 30-mile municipal in the state by coincidence — hence MIN_MI.
And a candidate that files in the SAME years as the target is a separate live utility, not
the same one under another ID: Cotulla Texas files all 29 years, so it cannot also be
Kountze's missing 2004. A real ID change leaves the two series DISJOINT, which is what
Atmos/TXU and Hawaii Gas/The Gas Co both look like.

Candidates already attached to a polygon are reported but flagged, since adopting one
would take data off a utility that is itself on the map.

Writes gap_fill.csv next to this script.
"""
import json, os, re
import pandas as pd
from rapidfuzz import fuzz

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")

METRICS = ["MMILES_TOTAL", "NUM_SRVCS_TOTAL"]
TOL      = 0.20     # per-metric relative tolerance against the interpolation
MIN_MI   = 100      # below this, size is coincidence: every small municipal is ~30 miles,
                    # so Kountze Texas "matches" Cotulla Texas at 38 miles apiece


def load():
    ph = json.load(open(os.path.join(MAPD, "final/phmsa_timeseries.json")))
    gj = json.load(open(os.path.join(MAPD, "intermediate/eia176_phmsa_for_mapping.geojson")))
    pmap = json.load(open(os.path.join(MAPD, "final/poly_map.json")))
    mapped, with_geom = set(), set()
    for f in gj["features"]:
        p = f["properties"]
        o, s = p.get("phmsa_OPERATOR_ID"), p.get("phmsa_STOP")
        st = p.get("geo_LOCATION") or p.get("STATE")
        pk = f"{int(o)}_{s}" if o is not None and s else None
        ov = (pmap.get(f"{p.get('geo_NAME')}|{st}|{pk}") if pk else None) \
             or pmap.get(f"{p.get('geo_NAME')}|{st}")
        if ov and ov.get("p"):
            pk = ov["p"]
        if pk:
            mapped.add(pk)
            if f.get("geometry") is not None:
                with_geom.add(pk)
    return ph, mapped, with_geom


def val(entry, yr, m):
    return (entry["data"].get(str(yr)) or {}).get(m)


def backfilled_years(entry):
    out = set()
    for b in entry.get("_backfill", []):
        out |= set(range(b["from"], b["to"] + 1))
    return out


def interior_gaps(entry):
    """Missing years strictly inside the reported span, grouped into runs."""
    ys = sorted(int(y) for y in entry["data"])
    if len(ys) < 2:
        return []
    missing = [y for y in range(ys[0], ys[-1] + 1) if str(y) not in entry["data"]]
    runs, cur = [], []
    for y in missing:
        if cur and y == cur[-1] + 1:
            cur.append(y)
        else:
            if cur:
                runs.append(cur)
            cur = [y]
    if cur:
        runs.append(cur)
    return runs


def main():
    ph, mapped, with_geom = load()
    by_state = {}
    for k, v in ph.items():
        by_state.setdefault(v.get("state"), []).append(k)

    rows = []
    for key, entry in ph.items():
        if key not in with_geom:
            continue                      # only gaps a map reader can actually see
        runs = interior_gaps(entry)
        if not runs:
            continue
        ys = sorted(int(y) for y in entry["data"])
        for run in runs:
            before = max([y for y in ys if y < run[0]], default=None)
            after  = min([y for y in ys if y > run[-1]], default=None)
            if before is None or after is None:
                continue
            # linear interpolation across the gap, per metric
            tgt = {}
            for m in METRICS:
                a, b = val(entry, before, m), val(entry, after, m)
                if a and b and a > 0 and b > 0:
                    tgt[m] = {y: a + (b - a) * (y - before) / (after - before) for y in run}
            if "MMILES_TOTAL" not in tgt or max(tgt["MMILES_TOTAL"].values()) < MIN_MI:
                continue

            for cand in by_state.get(entry.get("state"), []):
                if cand == key:
                    continue
                ce = ph[cand]
                cbf = backfilled_years(ce)
                if any(str(y) not in ce["data"] or y in cbf for y in run):
                    continue              # must hold every gap year, on its own
                if any((ce["data"][str(y)] or {}).get("COMBINED_REPORT") for y in run):
                    continue
                own = {int(y) for y in entry["data"]} - backfilled_years(entry)
                overlap = own & {int(y) for y in ce["data"]}
                if overlap:
                    continue          # files alongside the target: a different utility
                errs, ok = {}, True
                for m in tgt:
                    e = []
                    for y in run:
                        cv = val(ce, y, m)
                        if not cv or cv <= 0:
                            ok = False
                            break
                        e.append(abs(cv - tgt[m][y]) / tgt[m][y])
                    if not ok:
                        break
                    errs[m] = sum(e) / len(e)
                if not ok or not errs or max(errs.values()) > TOL:
                    continue
                rows.append(dict(
                    key=key, name=entry.get("name", ""), state=entry.get("state"),
                    gap="-".join(str(y) for y in (run if len(run) == 1 else [run[0], run[-1]])),
                    n_years=len(run), before=before, after=after,
                    want_mi=round(sum(tgt["MMILES_TOTAL"].values()) / len(run)),
                    cand=cand, cand_name=ce.get("name", ""),
                    cand_mi=round(sum(val(ce, y, "MMILES_TOTAL") for y in run) / len(run)),
                    err=round(sum(errs.values()) / len(errs), 4),
                    cand_years=f"{min(int(y) for y in ce['data'])}-{max(int(y) for y in ce['data'])}",
                    cand_n_years=len(ce["data"]),
                    cand_is_mapped=cand in mapped,
                    cand_has_geom=cand in with_geom,
                    name_score=round(fuzz.token_set_ratio(
                        (entry.get("name") or "").upper(), (ce.get("name") or "").upper())),
                ))

    df = pd.DataFrame(rows)
    if df.empty:
        print("no gap/candidate pairs found")
        return
    df = df.sort_values(["err", "want_mi"], ascending=[True, False])
    df.to_csv(os.path.join(HERE, "gap_fill.csv"), index=False)

    free = df[~df.cand_has_geom]
    print(f"gaps on mapped polygons with a size-matched candidate: "
          f"{df.groupby(['key','gap']).ngroups}")
    print(f"  candidate is NOT itself on the map (safe to adopt): "
          f"{free.groupby(['key','gap']).ngroups}\n")

    print("=" * 100)
    print("SAFE — candidate holds no territory of its own")
    print("=" * 100)
    for (k, gap), g in free.groupby(["key", "gap"], sort=False):
        r = g.iloc[0]
        print(f"\n  {k:11} {r['name'][:44]:46} ({r.state})  gap {gap}")
        print(f"      wants ~{r.want_mi:,} mi  (between {r.before} and {r.after})")
        for c in g.itertuples(index=False):
            print(f"      -> {c.cand:11} {c.cand_name[:40]:42} {c.cand_mi:>8,} mi  "
                  f"err {c.err:.3f}  files {c.cand_years} ({c.cand_n_years}y)  ns {c.name_score}")

    taken = df[df.cand_has_geom]
    if not taken.empty:
        print("\n" + "=" * 100)
        print("CONFLICT — candidate is on the map itself; adopting it would double-count")
        print("=" * 100)
        for (k, gap), g in taken.groupby(["key", "gap"], sort=False):
            r = g.iloc[0]
            print(f"  {k:11} {r['name'][:36]:38} gap {gap:9} -> "
                  + ", ".join(f"{c.cand} {c.cand_name[:24]} (err {c.err:.3f})"
                              for c in g.itertuples(index=False)))
    print(f"\nwrote {os.path.join(HERE, 'gap_fill.csv')}")


main()
