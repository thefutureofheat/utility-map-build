# coverage_tools

Analysis and maintenance scripts for the utility map. Kept here rather than in a
temp directory because `/tmp` gets cleaned and these were lost twice.

Run them from anywhere; paths are resolved relative to this file.

## Maintenance — run these when data changes

| script | when to run |
|---|---|
| `s05_build_poly_map.py` | **whenever `name_map.json` changes.** Regenerates `poly_map.json`, the runtime table the map uses to resolve a polygon's EIA id and PHMSA key. Then copy `poly_map.json` into the deployment repo's `docs/` and push. |

The other generators live one level up: `s06_build_phmsa_timeseries.py`,
`s07_build_phmsa_timeseries_json.py`, `s08_build_eia_timeseries_json.py`.
Predecessor backfill is driven by `predecessor_map.json` (EIA) and
`phmsa_predecessor_map.json`; edit those, then re-run the matching
`build_*_timeseries_json.py`.

## Audit

| script | what it answers |
|---|---|
| `coverage.py` | Share of raw EIA sales volume and PHMSA main mileage that reaches the map, per year. Writes `eia_coverage.csv` / `phmsa_coverage.csv`. Takes a few minutes — it re-reads every raw PHMSA workbook. |
| `cov_phmsa.py` | PHMSA-only version of the above; faster when only the PHMSA side changed. |
| `gaps.py` | Classifies interior year gaps into "another entity has those years" (fixable by a predecessor/alias entry) vs "missing from the source" (not fixable). |
| `pred_candidates.py` | Ranks predecessor candidates: mapped utilities whose series starts late, paired with same-state entities whose series ends just before. Writes `/tmp/pred_candidates.json`. Rank on name confidence, not years-gained. |
| `verify_filters.py` | Evaluates the map's real MapLibre filter expressions against all 1,286 polygons' actual tile properties. Use after touching layer filters or `poly_map.json` to confirm what became visible and that nothing was lost. |

## Debugging the deployed map

| script | what it does |
|---|---|
| `mvt.py` | Decodes a Mapbox Vector Tile and prints a feature's properties. Use with `pmtiles tile <url> z x y > t.mvt` to see what is *actually* baked into the live tileset — this is how the `geo_nomatch` filter bug was found. |
| `rangeserver.py` | `python3 rangeserver.py <port> <dir>` — static server that honours HTTP Range. Python's `http.server` does not, and PMTiles is entirely range requests, so it fails silently without this. |
| `../s11_deploy.py` | Publishes the map: copies every deployed file into `utility-map/docs/`. Verifies MANIFEST against what `index.html` actually fetches, so adding a `fetch()` without adding the file fails the deploy — that drift left the predecessor maps stale through eight merge changes. `--write` to copy, `--commit` to commit. Does not handle `utilities.pmtiles`, which is served from R2 and uploaded separately after `s04_build_tiles.py`. |

## Two traps worth remembering

**Place-token guard.** `rapidfuzz.token_set_ratio` returns 100 whenever one name's
tokens are a subset of the other's, so "ILLINOIS GAS CO" scores a perfect 100
against "NORTHERN ILLINOIS GAS CO" (NICOR) — that is how NICOR got joined to the
wrong utility. Never accept a name match on score alone: strip generic utility
words and require the remaining place tokens to nest. `gaps.py` and
`pred_candidates.py` both implement this; reuse it.

**Never backfill between sibling divisions.** Spire Missouri East's values are not
West's, and Atmos Mid-Tex is not Atmos Louisiana. The predecessor backfill copies
a single predecessor's record — it does not sum — so mapping a division as a
predecessor of its sibling fabricates data.
