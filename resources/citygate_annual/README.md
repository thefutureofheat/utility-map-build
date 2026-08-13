# citygate_annual — EIA annual citygate price

The price a utility pays for gas at the **citygate**, before it distributes it. Statewide,
annual, dollars per Mcf. The map subtracts it from the residential price to approximate the
distribution margin, and shows it as "Supply price (citygate)".

**Source:** EIA Natural Gas Navigator, "Natural Gas Citygate Price" —
<https://www.eia.gov/dnav/ng/ng_pri_sum_dcu_nus_a.htm>. Series `N3050US3`, annual, by state.
This is a different EIA product from Form 176; it is not part of `../eia176/`.

## Layout

```
raw/       the workbook exactly as EIA published it
scripts/   s01_build_citygate_table.py
```

There is no `processed/`. The one derived artifact is a table embedded directly in the
map's HTML, so it lives with the map rather than here.

### raw/

`NG_PRI_SUM_A_EPG0_PG1_DMCF_A.xls` — sheet `Data 1`, header on row 2, one column per state
plus a US total. Covers 1984–2025 by state (the US total goes back to 1973). Hawaii has no
citygate series, so 50 entries cover the 49 remaining states plus DC.

### scripts/

`s01_build_citygate_table.py` rewrites the `CITYGATE_PRICE` literal **in place** inside
`analysis/maps/eia_phmsa_timeseries_map/eia_phmsa_map.html`.

```
python3 scripts/s01_build_citygate_table.py --check   # report what would change
python3 scripts/s01_build_citygate_table.py           # rewrite it
```

Re-running it is safe: a second run leaves the file byte-identical. It refuses to write if
it meets a state name it cannot map to a postal abbreviation, which is not hypothetical —
the workbook writes "the District of Columbia" while every other entry is bare, and without
the guard DC would have silently vanished from the panel.

Embedded rather than fetched because the table is ~50 KB, changes once a year, and embedding
means it cannot go stale relative to the page it is on. Regenerating by script replaces a
hand-paste step, which is how the previous table came to carry a comment describing a build
method that no longer matched its contents.

## Why annual, and not monthly volume-weighted

The map previously used a figure computed here from EIA's **monthly** citygate price and
monthly volume, volume-weighted into an annual number. That approach is retired to
`../old/citygate_monthly/`.

Using EIA's published annual figure removes an assumption about how the monthly price and
volume series line up — and they line up less well than expected. Across the 1,400
state-years the map can select, the two differ by a median of 2.1%, but by more than 10% in
128 of them, reaching 69% for Oklahoma in 2021 ($11.39 against $19.27) around the February
price spike. The published annual number is EIA's own and needs no reconciling by us.

The switch also drops a spurious 2026 column that came from averaging a partial year of
monthly data.

## Refreshing

EIA updates the annual series once a year. Replace the workbook in `raw/`, run the script,
then deploy the map (`python3 s11_deploy.py --write` from the map build folder, then
`s12_verify_deploy.py`). Nothing else consumes this folder.
