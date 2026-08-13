# eia_phmsa_timeseries_map — the map build

Builds the [interactive gas utility map](https://thefutureofheat.github.io/utility-map/):
EIA Form 176 and PHMSA gas distribution data, by utility and year, on a clickable territory
map with trend charts and a per-state data download.

Source data lives in `../../../resources/`, one folder per provider — see
[`resources/README.md`](../../../resources/README.md). **This folder is where sources get
combined.** No merging happens in the data folders; all of it happens here.

## The pipeline

Scripts run in numbered order. The prefix is `sNN_` rather than `NN_` because four of them
are imported as modules by others, and `import 01_foo` is a Python syntax error.

| # | script | reads | writes |
|---|---|---|---|
| 01 | `s01_merge_phmsa_geojson.py` | territory + county geojson, PHMSA 2024 | `gas_territories_with_location.geojson`, `gas_territories_phmsa_2024.geojson` |
| 02 | `s02_build_eia176_geojson_merged.py` | that, + EIA 176 | `eia176_geojson_merged.geojson` |
| 03 | `s03_build_eia176_phmsa_for_mapping.py` | both of the above | `eia176_phmsa_for_mapping.geojson` |
| 04 | `s04_build_tiles.py` | that | `utilities.pmtiles` → **upload to R2 by hand** |
| 05 | `s05_build_poly_map.py` | that, + `name_map.json` | `poly_map.json` |
| 06 | `s06_build_phmsa_timeseries.py` | PHMSA annual reports, all 29 files | `phmsa_all_years.csv` |
| 07 | `s07_build_phmsa_timeseries_json.py` | that, + `phmsa_predecessor_map.json` | `phmsa_timeseries.json` |
| 08 | `s08_build_eia_timeseries_json.py` | EIA labelled panel, + `predecessor_map.json` | `eia_timeseries.json` |
| 09 | `s09_build_affordability.py` | the three income panels | `affordability.json` |
| 10 | `s10_build_state_download.py` | PHMSA raw + EIA panel + geojson | `utility_data_<ST>.csv` |
| 11 | `s11_deploy.py` | all of the above | copies into `utility-map/docs/` |
| 12 | `s12_verify_deploy.py` | the live site | confirms it matches `origin/main` |

Steps 01–05 are the geometry chain and 06–08 the timeseries chain; they are independent of
each other until the map loads. **You rarely run all twelve.** A data refresh usually means
one chain plus 11 and 12. Only a change to the territory geojson forces 04, and therefore a
280 MB re-upload.

A thirteenth step lives in `resources/citygate_annual/scripts/s01_build_citygate_table.py`:
it rewrites the `CITYGATE_PRICE` table inline in `eia_phmsa_map.html`. It sits with its
source data because it has a single input and no merge.

## Editing the map itself

`eia_phmsa_map.html` is the source of truth. Edit it, then `python3 s11_deploy.py --write`
copies it to `utility-map/docs/index.html`. **Never edit `docs/` directly** — it is
overwritten.

`s11_deploy.py` verifies its MANIFEST against the map's actual `fetch()` calls and fails
rather than shipping a partial set. Add a `fetch()` without a MANIFEST entry and the deploy
stops.

Then commit and push from `utility-map/`, and run `python3 s12_verify_deploy.py`. Exit 0
means the live site serves exactly what `origin/main` holds. **Do not use the GitHub Pages
builds API to check** — it reports success against the previous commit and does not record
Actions-based deploys at all.

## Verifying a change

The local preview cannot exercise the panel: the R2 bucket holding the tileset only allows
`https://thefutureofheat.github.io` as a CORS origin, so from localhost no polygons render
and there is nothing to click. So:

1. Parse-check the JS locally. There is no `node` on this machine; `jsc`
   (`/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc`) has
   `checkSyntax(path)` — note it takes a **path**, not source.
2. Deploy, then verify on the live URL.

For data changes the strongest check is a **byte-identical rebuild**: snapshot the artifact,
re-run its builder, and diff. Every reorganisation in this project was verified that way.

## Hand-maintained inputs

These are curated by a person, not generated. They encode research and must not be
regenerated casually:

| file | what it decides |
|---|---|
| `name_map.json` | which territory polygon belongs to which utility |
| `predecessor_map.json` | EIA respondent lineage through mergers |
| `phmsa_predecessor_map.json` | PHMSA operator lineage, with the evidence in each `note` |
| `id_map.json` | EIA id ↔ PHMSA operator-state pairing |
| `fuzzy_matches_review.csv` | reviewed fuzzy name matches |
| `fuzzy_rejections_ledger.csv` | permanently rejected pairs — append only |

`s05_build_poly_map.py` refuses to write if a run would drop or change an entry it cannot
account for, because that is how curated links get silently lost.

## coverage_tools/

Diagnostics, not pipeline. Run them when you suspect a data problem; they are what found
most of the ones documented in the code. `coverage_tools/old/` holds one-off investigations
that read `/tmp` scratch files or folders that no longer exist.

## Documentation

- [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md) — every column of the state download, published
  alongside it at `/DATA_DICTIONARY.md`
- `../old/` — superseded maps, kept for reference
