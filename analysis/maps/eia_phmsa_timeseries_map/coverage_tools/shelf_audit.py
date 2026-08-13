#!/usr/bin/env python3
"""Find "shelves" — level shifts that PERSIST — and say whether a merge caused them.

spike_audit.py finds a year that disagrees with both neighbours. A shelf is the opposite
shape: the series steps to a new level and stays, so every year agrees with its immediate
neighbour and nothing local looks wrong. Comparing a window either side is what surfaces
it: Ameren Illinois reads ~700k customers to 2004, then ~170k for five years, then ~745k.

The useful question is not "is there a shelf" but "did we cause it". A real acquisition
produces one too — Black Hills Nebraska genuinely doubled in 2016 when it bought
SourceGas. The discriminator is whether the step lands exactly on the edge of a
predecessor backfill window, because that is a boundary in OUR construction, not in the
utility's history. So each shelf is labelled:

  MERGE EDGE   the step is at a backfill window boundary — the merge is the likely cause
  COMBINED     the higher side is COMBINED_REPORT years — a multi-state predecessor's
               whole-system figure summed into one state
  SOURCE       no merge boundary nearby; the step is in the filings themselves

Windows are compared on the MEDIAN, so a single bad year cannot create a false shelf, and
customers/services are preferred over volume because volume swings with the weather.

Writes shelf_audit.csv next to this script.
"""
import json, os
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")

W        = 3      # years compared either side of the candidate step
RATIO    = 1.6    # median ratio across the step to count as a shelf
MIN_LEVEL = {"MMILES_TOTAL": 100, "NUM_SRVCS_TOTAL": 2000,
             "Residential Sales [CT]": 2000, "Total Supply [VL]": 1_000_000}

SERIES = [("phmsa_timeseries.json", ["MMILES_TOTAL", "NUM_SRVCS_TOTAL"]),
          ("eia_timeseries.json",   ["Residential Sales [CT]", "Total Supply [VL]"])]


def med(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)


def edges(entry):
    """Years where a backfill window starts or ends — boundaries we created."""
    out = set()
    for b in entry.get("_backfill", []):
        out |= {b["from"], b["from"] - 1, b["to"], b["to"] + 1}
    return out


def is_distribution(entry, src):
    """A pipeline or storage field has no customers, only throughput.

    Total Supply for those swings by design, so a level change means nothing about a
    merge. Jefferson Island Storage, Bridgeline, Kinetica and Ozark Gas Transmission were
    five of the fourteen merge-edge hits and none of them is a distribution utility.
    """
    f = "NUM_SRVCS_TOTAL" if src == "PHMSA" else "Residential Sales [CT]"
    return any((r.get(f) or 0) > 0 for r in entry["data"].values())


def load_visible():
    """Keys attached to a polygon — the shelves a map reader can actually meet."""
    import json as _j
    gj = _j.load(open(os.path.join(MAPD, "intermediate/eia176_phmsa_for_mapping.geojson")))
    e, p = set(), set()
    for f in gj["features"]:
        if f.get("geometry") is None:
            continue
        pr = f["properties"]
        if pr.get("ID"):
            e.add(pr["ID"])
        o, st = pr.get("phmsa_OPERATOR_ID"), pr.get("phmsa_STOP")
        if o is not None and st:
            p.add(f"{int(o)}_{st}")
    return e, p


def main():
    vis_e, vis_p = load_visible()
    rows = []
    for fn, fields in SERIES:
        path = os.path.join(MAPD, fn)
        if not os.path.exists(path):
            continue
        ts = json.load(open(path))
        src = "PHMSA" if "phmsa" in fn else "EIA"
        for key, entry in ts.items():
            if not is_distribution(entry, src):
                continue
            data = entry["data"]
            ys = sorted(int(y) for y in data)
            if len(ys) < 2 * W:
                continue
            bedge = edges(entry)
            for f in fields:
                have = {y: data[str(y)].get(f) for y in ys if data[str(y)].get(f)}
                yy = sorted(have)
                if len(yy) < 2 * W:
                    continue
                for i in range(W, len(yy) - W + 1):
                    step = yy[i]
                    wb, wa = yy[i - W:i], yy[i:i + W]
                    # Years missing (or zero, which is dropped above) are skipped when
                    # building yy, so a window can silently straddle a gap and compare
                    # non-adjacent levels. Northeast Mississippi scored 1.74 that way: its
                    # 2001-2003 read zero, so the window after 2000 reached into 2004+.
                    if wb[-1] - wb[0] > W or wa[-1] - wa[0] > W:
                        continue
                    if wa[0] - wb[-1] > 1:
                        continue
                    before = [have[y] for y in wb]
                    after  = [have[y] for y in wa]
                    mb, ma = med(before), med(after)
                    if not mb or not ma:
                        continue
                    if max(mb, ma) < MIN_LEVEL.get(f, 0):
                        continue
                    r = ma / mb
                    if 1 / RATIO < r < RATIO:
                        continue
                    # both sides must be internally steady, or it is a spike not a shelf
                    def steady(v):
                        m = med(v)
                        return m and max(abs(x - m) / m for x in v) < 0.35
                    if not (steady(before) and steady(after)):
                        continue
                    hi_years = after if ma > mb else before
                    hi_idx = yy[i:i + W] if ma > mb else yy[i - W:i]
                    combined = all(data[str(y)].get("COMBINED_REPORT") for y in hi_idx)
                    cause = ("COMBINED" if combined else
                             "MERGE EDGE" if step in bedge or step - 1 in bedge else "SOURCE")
                    rows.append(dict(
                        source=src, key=key, name=entry.get("name", ""),
                        state=entry.get("state"), field=f, step_year=step,
                        before=round(mb), after=round(ma), ratio=round(r, 2),
                        cause=cause,
                        backfill=";".join(f"{b['name'][:22]}:{b['from']}-{b['to']}"
                                          for b in entry.get("_backfill", [])),
                        summed=bool(entry.get("_summed")),
                        on_map=(key in (vis_p if src == "PHMSA" else vis_e)),
                    ))
    df = pd.DataFrame(rows)
    if df.empty:
        print("no shelves found")
        return
    # one row per key/field/step; keep the strongest
    df["sev"] = df.ratio.apply(lambda r: max(r, 1 / r) if r else 999.0)
    df = df.sort_values("sev", ascending=False).drop_duplicates(["key", "field", "step_year"])
    df.to_csv(os.path.join(HERE, "shelf_audit.csv"), index=False)

    print(f"shelves found: {len(df)}\n")
    for cause in ("MERGE EDGE", "COMBINED", "SOURCE"):
        sub = df[df.cause == cause]
        print(f"{cause:12} {len(sub):4}   ({sub.key.nunique()} operator-states, "
              f"{int(sub.on_map.sum())} on the map)")
    print()
    for cause in ("MERGE EDGE", "COMBINED"):
        sub = df[df.cause == cause].sort_values("sev", ascending=False)
        print("=" * 96)
        print(f"{cause} — likely caused by our own merge, worth fixing")
        print("=" * 96)
        for r in sub.head(22).itertuples(index=False):
            print(f"  {r.source:5} {r.key:12} {r.name[:30]:32} ({r.state})  {r.field[:22]:24}")
            print(f"        step at {r.step_year}: {r.before:>13,} -> {r.after:>13,}  "
                  f"x{r.ratio}{'  summed' if r.summed else ''}")
            if r.backfill:
                print(f"        backfill: {r.backfill[:88]}")
        print()
    print(f"wrote {os.path.join(HERE, 'shelf_audit.csv')}")


main()
