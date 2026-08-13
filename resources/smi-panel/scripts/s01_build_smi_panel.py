#!/usr/bin/env python3
"""Build a state-year panel of median household income and the 60% SMI threshold.

Feeds the gas energy-burden charts: burden = average annual gas bill / income threshold.

Source
------
Census table H-8, "Median Household Income by State: 1984 to 2024", from the Current
Population Survey ASEC. Downloaded directly — no API key, unlike the ACS endpoint, and it
reaches back to 1984 rather than 2005.

  https://www2.census.gov/programs-surveys/cps/tables/time-series/historical-income-households/h08.xlsx

Two blocks sit in that sheet: current dollars from row 7, and 2024-adjusted dollars from row
62. We take CURRENT dollars, because the gas bill it will be divided into is also nominal —
deflating one side only would distort the ratio.

Noise, deliberately not smoothed
--------------------------------
State-level CPS medians carry real sampling error, which is why Census prints a standard
error beside every figure. Census suggests multi-year averages for state comparisons. We keep
single years anyway, to match how the rest of the map presents data — as reported, not
smoothed. The standard error is carried through to the output so the noise is documented
rather than hidden.

60% of state median income is the LIHEAP eligibility threshold, which is why it is the
denominator the energy-burden literature uses.

Output: data/smi_panel.csv  (state, year, median_household_income, standard_error, smi_60pct)
"""
import os
import re
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RAW  = os.path.join(HERE, "..", "raw", "h08_raw.xlsx")
OUT  = os.path.join(HERE, "..", "processed", "smi_panel.csv")

# 50 states + DC; the table also carries a United States row, which we drop
ABBR = {
 "Alabama":"AL","Alaska":"AK","Arizona":"AZ","Arkansas":"AR","California":"CA","Colorado":"CO",
 "Connecticut":"CT","Delaware":"DE","District of Columbia":"DC","Florida":"FL","Georgia":"GA",
 "Hawaii":"HI","Idaho":"ID","Illinois":"IL","Indiana":"IN","Iowa":"IA","Kansas":"KS",
 "Kentucky":"KY","Louisiana":"LA","Maine":"ME","Maryland":"MD","Massachusetts":"MA",
 "Michigan":"MI","Minnesota":"MN","Mississippi":"MS","Missouri":"MO","Montana":"MT",
 "Nebraska":"NE","Nevada":"NV","New Hampshire":"NH","New Jersey":"NJ","New Mexico":"NM",
 "New York":"NY","North Carolina":"NC","North Dakota":"ND","Ohio":"OH","Oklahoma":"OK",
 "Oregon":"OR","Pennsylvania":"PA","Rhode Island":"RI","South Carolina":"SC",
 "South Dakota":"SD","Tennessee":"TN","Texas":"TX","Utah":"UT","Vermont":"VT",
 "Virginia":"VA","Washington":"WA","West Virginia":"WV","Wisconsin":"WI","Wyoming":"WY",
}

HEADER_ROW = 7      # the "State | 2024 | | 2023 | ..." row of the current-dollars block
FIRST_STATE = 10    # Alabama; row 9 is the United States total
LAST_STATE  = 60    # inclusive; row 61 starts the 2024-dollars block


def main():
    d = pd.read_excel(RAW, header=None)

    # Year labels sit on the header row, every other column: median, then standard error.
    # Two traps. Some carry a footnote marker — "2020 (41)" — so a plain int() parse silently
    # drops them, which cost 1987, 1992-95, 1999, 2000, 2004, 2009, 2010, 2013 and 2020 on the
    # first run. And CPS redesign years appear TWICE, e.g. "2013 (39)" and "2013 (38)", where
    # Census publishes both the old and redesigned estimate. The table runs newest-first, and
    # we keep the leftmost of a duplicated pair, which is the estimate consistent with the more
    # recent years beside it. Verified against the CPS footnote definitions rather than
    # inferred, at census.gov/topics/income-poverty/income/guidance/cps-historic-footnotes.html:
    #
    #   38  the sample that received income questions CONSISTENT WITH 2013, ~68,000 addresses
    #   39  the sample that received the REDESIGNED income questions, ~30,000 addresses
    #   40  updated data processing system, "should be used to make comparisons to 2018 and
    #       subsequent years"
    #
    # The leftmost column is 39 for 2013 and 40 for 2017, so keeping it takes the redesigned
    # and new-processing estimates — the ones comparable with the later years the series runs
    # to. Note 2013 rests on a ~30,000-address subsample against ~68,000 elsewhere, so its
    # standard error is larger by construction and that year is genuinely wobblier.
    years, dupes = {}, []
    for col in range(1, d.shape[1]):
        v = d.iloc[HEADER_ROW, col]
        if pd.isna(v):
            continue
        m = re.match(r"\s*(\d{4})", str(v))
        if not m:
            continue
        yr = int(m.group(1))
        if yr in years.values():
            dupes.append(yr)
            continue                      # keep the leftmost
        years[col] = yr
    got = sorted(years.values())
    print(f"years found: {got[0]}-{got[-1]} ({len(got)})")
    gaps = [y for y in range(got[0], got[-1] + 1) if y not in got]
    print(f"  gaps within range: {gaps if gaps else 'none'}")
    if dupes:
        print(f"  duplicated (CPS redesign, kept leftmost): {sorted(set(dupes))}")

    rows = []
    for r in range(FIRST_STATE, LAST_STATE + 1):
        name = str(d.iloc[r, 0]).strip()
        # footnote markers ride along on some names, e.g. "Alaska (5)"
        clean = name.split("(")[0].strip()
        st = ABBR.get(clean)
        if not st:
            if clean and clean.lower() != "nan":
                print(f"  skipped row {r}: {name!r}")
            continue
        for col, yr in years.items():
            med = pd.to_numeric(d.iloc[r, col], errors="coerce")
            se  = pd.to_numeric(d.iloc[r, col + 1], errors="coerce") if col + 1 < d.shape[1] else None
            if pd.isna(med):
                continue
            rows.append(dict(state=st, year=yr, median_household_income=round(float(med)),
                             standard_error=None if pd.isna(se) else round(float(se)),
                             smi_60pct=round(float(med) * 0.60)))

    out = pd.DataFrame(rows).sort_values(["state", "year"])
    out.to_csv(OUT, index=False)
    print(f"wrote {OUT}")
    print(f"  {len(out):,} rows, {out.state.nunique()} states, "
          f"{out.year.min()}-{out.year.max()}")
    miss = 51 - out.state.nunique()
    if miss:
        print(f"  WARNING: {miss} of the 50 states + DC are missing")
    ex = out[(out.state == "MI") & (out.year.isin([2005, 2015, 2024]))]
    print("\n  Michigan sample:")
    for r in ex.itertuples(index=False):
        print(f"    {r.year}  median {r.median_household_income:>7,}  "
              f"(SE {r.standard_error})  60% SMI {r.smi_60pct:>7,}")


main()
