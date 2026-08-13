# eia176 — EIA Form 176 annual gas supply and disposition

Every US company that moves natural gas in a state files **EIA Form 176**, "Annual Report
of Natural and Supplemental Gas Supply and Disposition". This folder holds the bulk
download and the one labelled panel built from it.

Not only distribution utilities: the same form collects interstate pipelines, LNG and
vehicle-fuel marketers, and EIA's own "Adjustment Company" balancing entries, which exist
to make state totals reconcile. Deciding who counts as a utility happens downstream, in the
map build — not here.

**Source:** <https://www.eia.gov/naturalgas/ngqs/> — bulk CSV download, all years, all
states. Form instructions (OMB 1905-0175) define every line code and are worth reading
before trusting a column: <https://www.eia.gov/survey/#eia-176>

## Layout

```
raw/         exactly what EIA published, unmodified
processed/   the one derived file
scripts/     how raw becomes processed, numbered in run order
```

### raw/

| file | what it is |
|---|---|
| `all_data_176.csv` | the panel: one row per (respondent, year, line code, value type) |
| `all_company_176.csv` | respondent directory — id, name, state |
| `all_other_176.csv` | footnotes and free-text fields |
| `all_data_191.csv` | EIA Form 191, underground storage. Not used by the map |
| `line_crosswalk.csv` | line code → human-readable description. Hand-maintained here, not from EIA |
| `NG_PRI_SUM_A_EPG0_PG1_DMCF_A.xls` | annual citygate price series. Superseded by `../citygate_monthly/`, kept for reference |

### processed/

`all_data_176_labeled.csv` — `all_data_176.csv` with the line-code descriptions and
respondent names joined on. **This is a labelling step, not a merge**: no other data source
enters, and the row count is unchanged. Everything downstream reads this file rather than
the raw panel, because raw line codes are unreadable.

### scripts/

`1_build_labeled_panel.py` — reads `raw/`, writes `processed/all_data_176_labeled.csv`.
Run it after replacing the raw download:

```
python3 scripts/1_build_labeled_panel.py
```

## Refreshing

EIA republishes annually, usually with the prior year added around October, and **revises
earlier years in place**. Replace the four `raw/*_176*.csv` files with a fresh bulk
download, re-run the script above, then rebuild the map (see
`analysis/maps/eia_phmsa_timeseries_map/README.md`). Expect small changes in historical
years; that is EIA revising, not an error.

## Who consumes this

| consumer | reads |
|---|---|
| `build_eia_timeseries_json.py` (map build) | `processed/all_data_176_labeled.csv` |
| `build_state_download.py` (map build) | same |
| `build_eia176_geojson_merged.py` (map build) | same |
| `coverage_tools/coverage.py` | same |

All four take the **labelled panel**, filtered to `RKEY=1` (main utility totals; `RKEY>1`
are county sub-rows) and to a chosen set of line codes. None of them reads `raw/` directly.

## Gotchas

- **`[VL]` / `[CS]` / `[CT]`** are EIA's value types: volume in Mcf, cost in dollars, and
  count of consumers — where the count is the *average* over the year (month-end counts ÷
  12), not a year-end snapshot.
- **Sales and transportation are different columns and are not interchangeable.** A utility
  that only delivers gas a customer bought elsewhere reports under Transport, and transport
  revenue is a delivery fee: nationally the medians are $2.26/Mcf against $13.61 for sales.
- **A respondent id is not a company for all time.** EIA issues a new id when ownership
  changes, so one utility's history can span several ids. The map build resolves that with
  `predecessor_map.json`; this folder just holds what was filed.
