#!/usr/bin/env python3
"""Build affordability.json, the map's state x year lookup of energy-burden denominators.

    affordability.json[state][year] = [min_wage, per_capita_income,
                                       smi_60pct, fpl_3person, fpl_4person]

The panel reads these by index to express a household's gas bill as hours at the state
minimum wage, as a share of per-capita income, and as a share of two poverty thresholds.

Inputs, all three already-processed panels from resources/:

    minwage-income-panel/processed/income_minwage_panel.csv   FRED state minimum wage,
                                                              BEA per-capita income
    smi-panel/processed/smi_panel.csv                         60% of state median income
    smi-panel/processed/fpl_panel.csv                         federal poverty guidelines

It merges three sources, so by the convention of resources/ it lives here in the map build
rather than in a data folder.

Why this script exists
----------------------
It did not, which was the problem. affordability.json was assembled in two steps: something
built slots 0 and 1 from the minimum-wage panel, and smi-panel/merge_into_affordability.py
appended slots 2 to 4 by editing the deployed docs/affordability.json in place, through a
hardcoded absolute Google Drive path. The first step existed nowhere in the tree — a
deployed file the map fetches, with no reproducible build. The second wrote straight into
the deploy repo, bypassing s11_deploy.py and its MANIFEST check.

This replaces both. It writes affordability.json beside the map source, s11_deploy.py copies it
into docs/ like every other data file, and the whole thing is reproducible from the panels.

Usage:
    python3 s09_build_affordability.py           # write affordability.json
    python3 s09_build_affordability.py --check    # compare against the deployed copy, write nothing
"""
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES  = os.path.normpath(os.path.join(HERE, "../../../../resources"))
MINWAGE = os.path.join(RES, "minwage-income-panel/processed/income_minwage_panel.csv")
SMI     = os.path.join(RES, "smi-panel/processed/smi_panel.csv")
FPL     = os.path.join(RES, "smi-panel/processed/fpl_panel.csv")
OUT     = os.path.join(HERE, "..", "final", "affordability.json")
DEPLOYED = os.path.join(HERE, "..", "utility-map/docs/affordability.json")

# The ASPE table the FPL panel is built from covers the 48 contiguous states and DC only.
# Alaska and Hawaii have separate, higher guidelines published in per-year Federal Register
# notices. Left null rather than approximated by a multiplier — the SMI burden still renders
# for them, and it is the state-specific denominator anyway.
NO_FPL = {"AK", "HI"}


def build():
    mw = pd.read_csv(MINWAGE)
    smi = pd.read_csv(SMI)
    fpl = pd.read_csv(FPL).set_index("year")

    smi_by = {(r.state, str(r.year)): int(r.smi_60pct) for r in smi.itertuples(index=False)}
    fpl3 = fpl["fpl_3person"].to_dict()
    fpl4 = fpl["fpl_4person"].to_dict()

    out = {}
    for r in mw.itertuples(index=False):
        st, yr = r.state, str(r.year)
        # Not rounded. A few state-years carry three decimals — Nevada 2024 is 12.006,
        # Michigan 2025 is 10.563 — because the rate changed mid-year and the panel holds
        # the effective average. Rounding to cents would silently alter them.
        wage = None if pd.isna(r.min_wage_effective) else float(r.min_wage_effective)
        inc  = None if pd.isna(r.income_per_capita) else float(r.income_per_capita)
        out.setdefault(st, {})[yr] = [
            wage,
            inc,
            smi_by.get((st, yr)),
            None if st in NO_FPL else fpl3.get(int(yr)),
            None if st in NO_FPL else fpl4.get(int(yr)),
        ]
    return {st: dict(sorted(yrs.items())) for st, yrs in sorted(out.items())}


def main():
    check = "--check" in sys.argv
    aff = build()

    n_year = sum(len(v) for v in aff.values())
    n_smi = sum(1 for v in aff.values() for s in v.values() if s[2] is not None)
    n_fpl = sum(1 for v in aff.values() for s in v.values() if s[3] is not None)
    years = sorted({int(y) for v in aff.values() for y in v})
    print(f"{len(aff)} states, {n_year:,} state-years, {years[0]}-{years[-1]}")
    print(f"  60% SMI on {n_smi:,}; FPL on {n_fpl:,} (null for {sorted(NO_FPL)})")

    if os.path.exists(DEPLOYED):
        old = json.load(open(DEPLOYED))
        same_keys = set(old) == set(aff)
        diffs = []
        for st in set(old) & set(aff):
            for yr in set(old[st]) & set(aff[st]):
                if old[st][yr] != aff[st][yr]:
                    diffs.append((st, yr, old[st][yr], aff[st][yr]))
        missing = sum(len(set(old.get(st, {})) ^ set(aff.get(st, {}))) for st in set(old) | set(aff))
        print(f"\nagainst the deployed copy: same states={same_keys}, "
              f"differing state-years={len(diffs)}, key-set differences={missing}")
        for d in diffs[:6]:
            print(f"    {d[0]} {d[1]}: deployed {d[2]} -> rebuilt {d[3]}")

    if check:
        print("\n--check: nothing written.")
        return
    with open(OUT, "w") as f:
        json.dump(aff, f, separators=(",", ":"))
    print(f"\nWrote {os.path.relpath(OUT)} ({os.path.getsize(OUT)/1024:.0f} KB)")
    print("Deploy with:  python3 s11_deploy.py --write")


if __name__ == "__main__":
    main()
