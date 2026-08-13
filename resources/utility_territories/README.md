# utility_territories — gas utility service territory polygons

The geometry the map draws. One polygon per gas utility service territory, plus county
boundaries used to work out which state a territory sits in.

**Sources**, both vintage 2023:

| layer | provider | dataset | url |
|---|---|---|---|
| `gas_territories.geojson` | EIA | Natural Gas Utility Service Territories (EIA-861) | <https://www.eia.gov/maps/layer_info-m.php> |
| `counties.geojson` | US Census Bureau | TIGER/Line county boundaries | <https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html> |

## Layout

```
raw/   exactly what EIA and Census published, unmodified
```

That is the whole folder, deliberately. **Every derivation of these polygons is a
cross-source merge**, so all of it happens in the map build rather than here:

| product | built by | why it is not here |
|---|---|---|
| `gas_territories_with_location.geojson` | `s01_merge_phmsa_geojson.py` (map build) | joins territories to county boundaries to derive a state |
| `gas_territories_phmsa_2024.geojson` | same script, step 2 | joins territory geometry to PHMSA operator attributes by state and fuzzy name match |
| `eia176_phmsa_for_mapping.geojson` | `s03_build_eia176_phmsa_for_mapping.py` | adds the full PHMSA column set; this is what the vector tileset is built from |

All three land in `analysis/maps/eia_phmsa_timeseries_map/`.

## A caution about `NAME` and ownership

The territory layer carries its own `NAME` and `TYPE` fields, and **neither is reliable for
identity**. `TYPE` labels Peoples Gas Light of Chicago "MUNICIPAL" when it is investor
owned; nationally it agrees with PHMSA on municipal counts but is short 32 investor-owned,
145 private and 25 cooperative, so it mislabels non-municipals as municipal. The map reads
ownership from PHMSA's `OPERATOR_TYPE` instead, which asks the operator directly.

`NAME` is a display label, not a key. Matching territories to utilities is done by fuzzy
name match plus manual review, and the reviewed decisions live in the map build as
`fuzzy_matches_review.csv`, `fuzzy_rejections_ledger.csv` and `name_map.json`. Do not
re-derive matches from `NAME` alone.

## Refreshing

EIA republishes the territory layer occasionally, without a fixed schedule. Replacing
`raw/gas_territories.geojson` means re-running the whole geometry chain in the map build and
**rebuilding and re-uploading the 280 MB vector tileset**, so it is not a routine update —
see `analysis/maps/eia_phmsa_timeseries_map/README.md` before starting.

## Who consumes this

| consumer | reads |
|---|---|
| `s01_merge_phmsa_geojson.py` (map build) | both layers |
| `energymap/scripts/2_join_utilities.py` | both layers |
| `energymap/scripts/5_join_gas_financials.py` | `gas_territories.geojson` |

The energymap project is a separate analysis that shares these two layers; it holds its own
230 MB `electric_territories.geojson`, which nothing in the map build uses.
