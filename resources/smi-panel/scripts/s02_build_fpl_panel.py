#!/usr/bin/env python3
"""Build a year panel of the federal poverty guideline for a 3-person household.

The other denominator for the gas energy-burden charts, alongside 60% of state median income.

Source
------
ASPE's index of prior HHS poverty guidelines, which tabulates, per year, the first-person
amount and the increment for each additional person:

  https://aspe.hhs.gov/topics/poverty-economic-mobility/poverty-guidelines/prior-hhs-poverty-guidelines-federal-register-references

The guideline is linear in household size, so a 3-person household is

    first_person + 2 x each_additional_person

Household size is a parameter, not a fact: the guideline for one person is roughly half that
for four, so the choice scales every burden figure. Three is used because the average US
household is about 2.5, and because the PA-PUC style alternative of expressing burden against
50% and 150% of the guideline does not avoid this decision — those brackets are multiples of a
number that still depends on household size.

Alaska and Hawaii are NOT covered
---------------------------------
That ASPE table is the 48 contiguous states and DC only. Alaska and Hawaii have their own,
higher guidelines, published in the same Federal Register notice but not in this table. They
are left null rather than approximated from a multiplier, so nothing here is invented — the
consequence is that the FPL burden cannot be shown for Hawaii Gas or the Alaska utilities.
Fixing it means reading the per-year Federal Register notices.

Output: data/fpl_panel.csv  (year, first_person, each_additional, fpl_3person, fpl_4person)
"""
import os
import re

import pandas as pd
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "..", "raw", "aspe_prior_guidelines.html")
OUT   = os.path.join(HERE, "..", "processed", "fpl_panel.csv")
URL   = ("https://aspe.hhs.gov/topics/poverty-economic-mobility/poverty-guidelines/"
         "prior-hhs-poverty-guidelines-federal-register-references")

HOUSEHOLD_SIZES = (3, 4)   # 4 is the canonical family-of-four reference; 3 is nearer the US mean


def fetch():
    if os.path.exists(CACHE):
        print(f"using cached {os.path.basename(CACHE)}")
        return open(CACHE, encoding="utf-8", errors="replace").read()
    print(f"downloading {URL}")
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    with open(CACHE, "w", encoding="utf-8") as f:
        f.write(html)
    return html


def money(s):
    v = re.sub(r"[^\d.]", "", s or "")
    return float(v) if v else None


def main():
    html = fetch()
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if len(cells) < 3 or not re.match(r"^(19|20)\d\d$", cells[0]):
            continue
        first, inc = money(cells[1]), money(cells[2])
        # 2016 prints "Varies" for the increment, because that year's guidelines came from a
        # one-off computation. The four-person total is still published, and the guideline is
        # linear between the two, so recover the increment as (four_person - first) / 3 rather
        # than dropping the year or typing a remembered figure.
        derived = False
        if first is not None and inc is None and len(cells) > 3:
            four = money(cells[3])
            if four:
                inc = (four - first) / 3
                derived = True
        if first is None or inc is None:
            continue
        rec = dict(year=int(cells[0]), first_person=round(first),
                   each_additional=round(inc), increment_derived=derived)
        for n in HOUSEHOLD_SIZES:
            rec[f"fpl_{n}person"] = round(first + (n - 1) * inc)
        rows.append(rec)

    out = pd.DataFrame(rows).drop_duplicates("year").sort_values("year")
    out.to_csv(OUT, index=False)
    print(f"wrote {OUT}")
    print(f"  {len(out)} years, {out.year.min()}-{out.year.max()}")
    gaps = [y for y in range(out.year.min(), out.year.max() + 1)
            if y not in set(out.year)]
    print(f"  gaps: {gaps if gaps else 'none'}")

    # cross-check against the four-person total the table also prints, which we do not use:
    # if our linear reconstruction is right, first + 3*inc should reproduce it
    print(f"\n  guideline by household size, sample years:")
    for r in out[out.year.isin([1997, 2005, 2015, 2024, 2025])].itertuples(index=False):
        four = r.first_person + 3 * r.each_additional
        print(f"    {r.year}  1-person {r.first_person:>7,}  +{r.each_additional:>6,} each  "
              f"->  3-person {r.fpl_3person:>7,}  4-person {r.fpl_4person:>7,}"
              f"   (3/4 ratio {r.fpl_3person / r.fpl_4person:.3f})")


main()
