# smi-panel — state median income and federal poverty guidelines

Two household-level income thresholds, used as energy-burden denominators. Despite the
folder name it holds **two** datasets: 60% of state median income (SMI), and the federal
poverty guidelines (FPL).

**Sources:**

| dataset | provider | source |
|---|---|---|
| state median household income | US Census Bureau | Table H-08, current dollars |
| federal poverty guidelines | HHS ASPE | prior-year poverty guidelines page |

## Layout

```
raw/         the Census workbook and a cached copy of the ASPE page
processed/   the two built panels
scripts/     numbered in run order
old/         the retired merge step
```

### raw/

| file | what it is |
|---|---|
| `h08_raw.xlsx` | Census Table H-08. The parser depends on its exact shape: header on row 7, states from row 10, row 9 being the US total |
| `aspe_prior_guidelines.html` | cached copy of the ASPE guidelines page, so the build does not depend on that page staying up or unchanged |

### processed/

`smi_panel.csv` — `state, year, median_household_income, standard_error, smi_60pct`.
60% of state median income is the threshold used in federal energy-assistance rules.

`fpl_panel.csv` — `year, first_person, each_additional, increment_derived, fpl_3person,
fpl_4person`. Four people is the canonical reference household; three is nearer the US mean,
so both are carried.

**The ASPE table covers the 48 contiguous states and DC only.** Alaska and Hawaii have
separate, higher guidelines published in per-year Federal Register notices, and are
deliberately left null downstream rather than approximated from a multiplier.

### scripts/

```
python3 scripts/s01_build_smi_panel.py     # h08_raw.xlsx     -> processed/smi_panel.csv
python3 scripts/s02_build_fpl_panel.py     # ASPE page/cache  -> processed/fpl_panel.csv
```

## Who consumes this

`analysis/maps/eia_phmsa_timeseries_map/s09_build_affordability.py` reads both panels and
supplies slots 2 to 4 of `affordability.json`. Nothing else reads this folder.

## old/

`merge_into_affordability.py` is retired. It appended slots 2 to 4 by editing the **deployed**
`utility-map/docs/affordability.json` in place, through a hardcoded absolute Google Drive
path — bypassing `s11_deploy.py` and its MANIFEST check, and leaving the map's copy of the file
authored in place rather than built. Worse, whatever produced slots 0 and 1 existed nowhere
in the tree, so half of a deployed file had no reproducible build at all.

`s09_build_affordability.py` replaces it and rebuilds the whole file from the three panels. Its
output was verified byte-identical to the deployed copy, so the reconstruction is exact.
