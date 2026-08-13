#!/usr/bin/env python3
"""Add the two energy-burden denominators to the map's affordability.json.

affordability.json is keyed state -> year -> [min_wage, per_capita_income] and is fetched
directly by the map. This appends two more slots, so the array becomes

    [min_wage, per_capita_income, smi_60pct, fpl_3person, fpl_4person]

Appending rather than restructuring keeps it backward compatible: the map reads aff[0] and
aff[1] by index, so existing charts are untouched whether or not the new slots are present.

fpl_3person is stored per state even though the guideline is national, so the map reads both
denominators the same way. Alaska and Hawaii are null: the ASPE table build_fpl_panel.py
reads covers the 48 contiguous states and DC only, and their separate higher guidelines are
published in the per-year Federal Register notices. Left null rather than approximated from a
multiplier — the SMI burden still renders for them, which is the state-specific denominator
and the better one anyway.

Run build_smi_panel.py and build_fpl_panel.py first.
"""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SMI  = os.path.join(HERE, "..", "data", "smi_panel.csv")
FPL  = os.path.join(HERE, "..", "data", "fpl_panel.csv")
GD   = ("/Users/kieramurray/Library/CloudStorage/GoogleDrive-kiera@thefutureofheat.com/"
        "Shared drives/Intern & Fellow Projects/Kiera")
AFF  = os.path.join(GD, "analysis/maps/eia_phmsa_timeseries_map/utility-map/docs/affordability.json")

NO_FPL = {"AK", "HI"}      # not in the ASPE contiguous-states table


def main():
    smi = pd.read_csv(SMI)
    fpl_tbl = pd.read_csv(FPL).set_index("year")
    fpl3 = fpl_tbl["fpl_3person"].to_dict()
    fpl4 = fpl_tbl["fpl_4person"].to_dict()
    aff = json.load(open(AFF))

    smi_by = {(r.state, str(r.year)): int(r.smi_60pct) for r in smi.itertuples(index=False)}

    n_smi = n_fpl = n_year = 0
    for st, years in aff.items():
        for yr, vals in years.items():
            # trim any previous run's slots so re-running is idempotent
            del vals[2:]
            n_year += 1
            s = smi_by.get((st, yr))
            f3 = None if st in NO_FPL else fpl3.get(int(yr))
            f4 = None if st in NO_FPL else fpl4.get(int(yr))
            vals.append(s)
            vals.append(f3)
            vals.append(f4)
            n_smi += s is not None
            n_fpl += f3 is not None

    json.dump(aff, open(AFF, "w"), separators=(",", ":"))
    print(f"wrote {AFF}")
    print(f"  {n_year:,} state-years; 60% SMI on {n_smi:,}, FPL on {n_fpl:,}")
    print(f"  states with no FPL by design: {sorted(NO_FPL)}")
    mi = aff["MI"]
    for y in ("2005", "2015", "2024"):
        print(f"  MI {y}: min_wage={mi[y][0]}  pci={mi[y][1]}  "
              f"smi60={mi[y][2]}  fpl3={mi[y][3]}  fpl4={mi[y][4]}")
    print(f"  HI 2024: {aff['HI']['2024']}   (FPL null as expected)")


main()
