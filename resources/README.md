# resources — source data for the gas utility map

Every dataset behind the [interactive gas utility map](https://thefutureofheat.github.io/utility-map/).
One folder per data source, named for the data it holds, each with its own README covering
provenance, refresh procedure and gotchas.

## The convention

```
<source>/
  raw/         exactly what the provider published, unmodified
  processed/   derived from raw/ by this folder's own scripts
  scripts/     numbered in run order
  old/         superseded work, kept for reference
  README.md
```

**One rule matters more than the layout: no folder here merges across sources.** A folder
takes its own raw data and processes it into its own derived form, and stops. Everything
that combines two sources — territory geometry with PHMSA attributes, EIA with PHMSA, three
income panels into one lookup — happens in the **map build**, not here. That keeps each
folder independently refreshable and makes the joins reviewable in one place.

Some folders have no `processed/` and some have no `raw/`. Both are deliberate and explained
in the folder's README.

## The sources

| folder | provider | what it is | the map uses it for |
|---|---|---|---|
| [`eia176/`](eia176/) | EIA | Form 176 annual gas supply and disposition, all filers, all years | sales volumes, revenues and customer counts; the state download |
| [`phmsa_gd_annual/`](phmsa_gd_annual/) | PHMSA | Form F 7100.1-1 gas distribution annual reports, 1970–2025 | miles of main and services by material and vintage, leaks, excavation damage |
| [`utility_territories/`](utility_territories/) | EIA / Census | gas utility service territory polygons and county boundaries | the shapes on the map |
| [`citygate_annual/`](citygate_annual/) | EIA | annual citygate price by state | supply price, and delivery price by subtraction |
| [`minwage-income-panel/`](minwage-income-panel/) | FRED / BEA | state minimum wage and per-capita income | two energy-burden denominators |
| [`smi-panel/`](smi-panel/) | Census / HHS | 60% state median income, federal poverty guidelines | two more energy-burden denominators |

## How it fits together

```
resources/                          map build                        deployed
──────────                          ─────────                        ────────
eia176/processed ─────────────────> s08_build_eia_timeseries_json ──────> eia_timeseries.json
                 └───────────────-> s10_build_state_download ───────────> utility_data_<ST>.csv
                                       ^
phmsa_gd_annual/raw ──────────────> s06_build_phmsa_timeseries
                                       └─> phmsa_all_years.csv
                                              └─> s07_build_phmsa_timeseries_json ─> phmsa_timeseries.json

utility_territories/raw ──┐
phmsa_gd_annual/raw (2024)┴───────> s01_merge_phmsa_geojson
                                       └─> gas_territories_phmsa_2024.geojson
                                              ├─> s02_build_eia176_geojson_merged ─> eia176_geojson_merged.geojson
                                              └─> s03_build_eia176_phmsa_for_mapping
                                                     └─> eia176_phmsa_for_mapping.geojson
                                                            ├─> s04_build_tiles ──> utilities.pmtiles  (R2, not the repo)
                                                            └─> s05_build_poly_map ─> poly_map.json

citygate_annual/raw ──────────────> s01_build_citygate_table ────────> CITYGATE_PRICE, inline in index.html

minwage-income-panel/processed ─┐
smi-panel/processed ────────────┴─> s09_build_affordability ───────────> affordability.json
```

The map build lives in `../analysis/maps/eia_phmsa_timeseries_map/`. `s11_deploy.py` copies the
deployed column into `utility-map/docs/`, checking its MANIFEST against the map's actual
`fetch()` calls and refusing to ship a partial set. `s12_verify_deploy.py` then confirms the live
site serves exactly what `origin/main` holds.

The 280 MB vector tileset is the exception: it is served from Cloudflare R2, not the repo,
and is uploaded by hand after `s04_build_tiles.py`.

## Refreshing

Each folder's README has the detail. In dependency order:

1. Replace files in the relevant `raw/`, run that folder's `scripts/`.
2. Run the map build scripts that depend on it (see the diagram).
3. `python3 s11_deploy.py --write`, commit and push from `utility-map/`.
4. `python3 s12_verify_deploy.py` — exit 0 means the live site matches.

Only `utility_territories/` forces a tileset rebuild and re-upload; everything else is a
data-file deploy.

## Exceptions, recorded rather than hidden

Three places break the convention for concrete reasons. Each folder's README explains its
own; collected here so the pattern's limits are visible:

- **`phmsa_gd_annual/` has no `processed/`.** Consolidating 29 annual files into
  `phmsa_all_years.csv` is single-source processing and belongs here by the convention, but
  it lives in the map build because two other build scripts *import* that module for its
  deduplication logic and loaders.
- **`citygate_annual/` has no `processed/`.** Its one derived artifact is a table embedded
  directly in the map's HTML, regenerated in place by script.
- **`minwage-income-panel/` has no `raw/`.** It fetches FRED and BEA live, so there is no
  downloaded file to keep — and it is only reproducible while those APIs and your keys work.

## Loose files

- `incident_master.rds` — PHMSA significant-incident records, the source behind the map's
  `incidents.json`. **Its build step is missing.** Nothing in the tree turns this `.rds` into
  the deployed JSON; the only reference is an exploratory line in
  `../analysis/maps/merging eia phmsa geojson/merging_utilities.R` that reads it and filters
  to a single year, which is not what produced the deployed file. So `incidents.json` is a
  file the map fetches on every load with no reproducible build. `affordability.json` had the
  same problem and now has `s09_build_affordability.py`; this one still needs the equivalent.
- `HOSTING_LARGE_MAPS.md` — how to host a map whose tiles are too large for git, using
  GitHub Pages plus Cloudflare R2. This is the pattern the utility map's tileset uses, so it
  is the document to read before touching tile hosting.

## old/

Superseded work, kept for reference. Nothing in the map build reads any of it. See
[`old/README.md`](old/README.md) — it covers the retired energymap and Heating Fuel Mapping
projects, the volume-weighted monthly citygate computation, and why each was retired.
