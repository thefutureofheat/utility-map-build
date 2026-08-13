# phmsa_gd_annual — PHMSA gas distribution annual reports

Every US gas distribution operator files **PHMSA Form F 7100.1-1**, "Annual Report for Gas
Distribution System", once per year per state, as required by 49 CFR Part 191. One filing
describes one operator's system in one state at year end: miles of main and number of
service lines by material and by decade of installation, leaks by cause, excavation
damages, and unaccounted-for gas.

**Source:** <https://www.phmsa.dot.gov/data-and-statistics/pipeline/gas-distribution-gas-gathering-gas-transmission-hazardous-liquids>
— "Gas Distribution Annual Data". Downloaded per era; PHMSA changed both the file format
and the column naming over time, which is why `raw/` has three directories rather than one.

## Layout

```
raw/       exactly what PHMSA published, three eras, unmodified
scripts/   standalone analyses that read raw/ and write figures to outputs/
outputs/   figures produced by those scripts
```

There is deliberately **no `processed/`** — see "Where the consolidation lives" below.

### raw/

| directory | years | format | notes |
|---|---|---|---|
| `annual_gas_distribution_1970_2003/` | 1970–2003 | `.xlsx`, header row 0 | short coded column names (`B1M_1`, `DINSTM_2`). `OPID`, not `OPERATOR_ID`. Column names carry trailing whitespace and `Integer` suffixes. Leak columns take a `1` suffix. The 1970–1989 file is one combined `.xls` |
| `annual_gas_distribution_2004_2009/` | 2004–2009 | `.xlsx`, header row 0 | same short codes as above, without the pre-2004 quirks |
| `annual_gas_distribution_2010_present/` | 2010–2025 | `.xlsx` and `.csv` | modern long names (`MMILES_STEEL_UNP_BARE`). Header is on **row 2**, not row 0. A `COMMODITY` column appears around 2016 |

Each directory also holds the **form field specification** for its era — the authority for
what any column means. The 2010-present directory has two, for form revisions 5-2021 and
6-2023; they agree on every field the map uses.

### scripts/

Not a numbered pipeline. These are standalone analyses, each reading `raw/` directly and
writing a figure to `outputs/`:

`plot_pipe_miles.py`, `plot_pipe_vintage.py`, `make_vintage_gif.py`,
`make_top20_vintage.py`, `make_regional_vintage.py`, `make_panel_corrected.py`,
`make_replacement_estimates.py`

Run any of them from anywhere; they resolve `../raw` and `../outputs` from their own
location.

## Where the consolidation lives

Turning 29 annual files into one long-format table is single-source processing, so by the
convention of these folders it would belong in a `processed/` directory here. It lives in
the map build instead — `analysis/maps/eia_phmsa_timeseries_map/build_phmsa_timeseries.py`,
writing `phmsa_all_years.csv` beside itself — because two other map-build scripts **import
that module**: `build_phmsa_timeseries_json.py` and `build_state_download.py` both need its
`dedup()` and its loaders with `collapse=False`. Moving it here would mean either
duplicating the loader logic or adding `sys.path` manipulation to the map build.

That is a pragmatic exception to the layout, recorded here so the next person does not have
to rediscover why the pattern breaks. **No merging with other sources happens in this
folder** — that part of the convention holds.

## Refreshing

PHMSA publishes the prior year around mid-year and **revises earlier years in place**. Drop
the new file into `raw/annual_gas_distribution_2010_present/`, then rebuild the map (see
`analysis/maps/eia_phmsa_timeseries_map/README.md`). Nothing here needs re-running.

## Who consumes this

| consumer | reads |
|---|---|
| `build_phmsa_timeseries.py` (map build) | all three `raw/` directories |
| `build_state_download.py` (map build) | same, via that module, pre-deduplication |
| `merge_phmsa_geojson.py` (map build) | the latest year only, for territory attributes |
| `coverage_tools/` | all three |
| `scripts/` here | all three, for figures |

## Gotchas

These have all caused real errors, and the map build carries guards for each.

- **One operator-year can have several filings** — an initial plus supplementals, sometimes
  a partial one. The largest is not always the most complete. Picking wrong put 4 miles of
  main against NorthWestern Montana's real 4,275.
- **`STOP` can name several states.** A combined filing like `CO KS NE WY` covers the whole
  multi-state system, and its figures are not attributable to any one state without an
  estimate. Some operators file both a state-specific *and* a combined report in the same
  year.
- **The same filing can appear twice.** PHMSA's 1997 file carries Kinder Morgan's combined
  report identically, twice.
- **A zero may not be a zero.** The form gives filers no way to record "not reported", so a
  literal `0` cannot be distinguished from a missing figure. Blanks are rare; zeros that
  cannot be literal are not.
- **Fields appear over time.** `OPERATOR_TYPE` (ownership) and reconditioned cast iron
  (`MMILES_RCI`) both begin in 2015. Excavation damage fields begin around 2010 and were
  renamed from `EXCAV_*` to `PARTD*` in 2024.
- **Operator ids are not stable across ownership changes** — and they change on a different
  schedule from EIA's respondent ids, so neither source agrees with the other about when a
  utility became a new company.
- **Some individual filings are simply wrong.** Kinder Morgan's 2002 combined filing reads
  28,470 miles against roughly 9,000 either side.
