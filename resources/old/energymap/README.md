# Energy Map — Project README

## Overview
Interactive US energy infrastructure web map built with Leaflet.js. Combines utility service territories, county-level heating fuel data, NOAA climate normals, design temperatures, and gas utility financials into a single map application.

**Primary file:** `outputs/maps/energy-map_0218_3.html` (48 KB)
**Location:** this folder. It was originally developed outside this repo on another
machine, so scripts here may still expect a different layout — see `../README.md`.

## Directory Structure

```
energymap/
├── data/
│   ├── sources/        ← raw/downloaded input data + sources.json
│   ├── cache/          ← API response caches (regenerable)
│   ├── base/           ← stable boundary/reference geographies
│   └── processed/      ← pipeline outputs
├── scripts/            ← numbered pipeline scripts (run from scripts/)
├── outputs/
│   └── maps/           ← HTML map files
└── appendix/           ← technical documentation
```

---

## Data Pipeline (run in order from the `scripts/` directory)

```
Census API + NOAA + EnergyPlus + data/sources/gasfinancials.xlsx
    ↓
scripts/1_fetch_heating_fuel.py       → data/cache/heating_fuel.json
    ↓
scripts/2_join_utilities.py           → data/processed/counties_with_utilities.geojson
    ↓
scripts/3_fetch_climate_normals.py    → data/processed/climate_stations.geojson
    ↓
scripts/4_join_climate.py             → data/processed/counties_with_utilities_v2.geojson
    ↓
scripts/5_join_gas_financials.py      → data/processed/gas_territories_v2.geojson
```

---

## Python Scripts

Run all scripts from the `scripts/` directory (`cd scripts` first).

| Script | Purpose | Output |
|--------|---------|--------|
| `1_fetch_heating_fuel.py` | Census ACS B25040 — 10 heating fuel % by county FIPS | `data/cache/heating_fuel.json` |
| `2_join_utilities.py` | Spatial join electric + gas territories to counties; compute coverage %; merge ACS fuel data | `data/processed/counties_with_utilities.geojson` |
| `3_fetch_climate_normals.py` | Download NOAA 1991–2020 normals (HDD/CDD) + EnergyPlus design temps; KDTree match | `data/processed/climate_stations.geojson` |
| `4_join_climate.py` | Krige 4 climate fields (HDD, CDD, design heat/cool) to all counties; override if station <25 mi | `data/processed/counties_with_utilities_v2.geojson` |
| `5_join_gas_financials.py` | Join `data/sources/gasfinancials.xlsx` to gas territory polygons via 3-tier name+state matching | `data/processed/gas_territories_v2.geojson` |

**Script 5 matching logic (3-tier, all state-constrained):**
1. `MANUAL_GEO_TO_EXCEL` dict — hardcoded overrides for ~40 known mismatches
2. Direct normalized match — lowercase, strip legal suffixes, remove punctuation
3. Fuzzy match — `difflib.get_close_matches(cutoff=0.72)` within same state only
→ 197/238 Excel companies matched. Join key: `(normalized_name, STATE)` tuples throughout.

---

## GeoJSON Files

**Base** (`data/base/`):

| File | Size | Key Fields |
|------|------|-----------|
| `counties.geojson` | 3.5 MB | NAME, STATE_NAME, GEOID |
| `electric_territories.geojson` | 230 MB | NAME, STATE |
| `gas_territories.geojson` | 33 MB | NAME, STATE, TYPE |

**Processed** (`data/processed/`):

| File | Size | Key Fields Added |
|------|------|-----------------|
| `counties_with_utilities.geojson` | 4.8 MB | electric_utilities, gas_utilities, pct_electricity, pct_utility_gas, pct_any_gas, pct_fuel_oil, pct_wood, pct_solar, total_housing_units |
| `counties_with_utilities_v2.geojson` | 5.4 MB | + hdd_30yr, cdd_30yr, design_temp_heat, design_temp_cool, nearest_station, station_dist_mi, station_warning |
| `gas_territories_v2.geojson` | 34 MB | + fin_company, fin_parent, fin_utility_key, fin_revenue_000, fin_customers, fin_sales_mcf, fin_avg_rev_per_cust, fin_avg_price_mcf, fin_res_price_mcf, fin_com_price_mcf, fin_ind_price_mcf, fin_power_price_mcf |
| `climate_stations.geojson` | 4.8 MB | STATION_ID, NAME, HDD65, CDD65, DESIGN_HEAT_99, DESIGN_COOL_1 |

---

## HTML Map (outputs/maps/energy-map_0218_3.html)

**Layers (sidebar toggles):**

| Layer | Color | Default | Notes |
|-------|-------|---------|-------|
| Counties / Heat Map | Green `#10b981` | ON | Choropleth: 8 heating fuel % fields or 4 climate metrics |
| Electric Territories | Blue `#3b82f6` | OFF | Flat polygon layer, 230 MB |
| Gas Territories | Amber `#f59e0b` | OFF | Choropleth: 9 financial metrics; click shows info panel |
| Weather Stations | Cyan `#22d3ee` | OFF | NOAA points with HDD/CDD/design temps |

**Choropleth system:**
- `choroplethColor(val, maxVal, accentHex, invert)` — RGB interpolation
- 95th-percentile max for outlier resistance
- County choropleth: `FUELS` config array (12 fields), `buildChoroplethLayer()`, `refreshChoropleth()`
- Gas choropleth: `GAS_FIN_FIELDS` config array (9 fields), `buildGasChoroplethLayer()`, `refreshGasChoropleth()`

**Key JS globals:**
```javascript
map                  // Leaflet map, center 38.5N -96W zoom 5, CartoDB dark tiles
leafletLayers        // { counties, elec, gas, stations } -> Leaflet layer objects
countiesData         // Raw counties GeoJSON for choropleth rebuilds
gasData              // Raw gas territories GeoJSON for choropleth rebuilds
currentField         // Active county choropleth field
currentGasField      // Active gas choropleth field
choroplethLayer      // Active county choropleth Leaflet layer
gasChoroplethLayer   // Active gas choropleth Leaflet layer
```

**Info panel functions:**
- `showCountyInfo(props)` — fuel %'s, climate data, utility lists
- `showGasInfo(props)` — identity (EIA name, parent, utility key) + financials section
- `showElecInfo(props)` — state + type only
- `showStationInfo(props)` — HDD/CDD/design temps

---

## Source Data

Full provenance for all datasets is documented in `data/sources/sources.json`.

**`data/sources/`** (raw input files):
- `gasfinancials.xlsx` (24 KB) — 238 gas companies x 13 columns (Company, Ultimate Parent, Utility Key, State, Revenue, Customers, Sales, avg prices by sector)
- `ResStock2025_AMY2018_1_baseline.parquet` (444 MB) — NREL building stock data (not yet integrated)

**`data/cache/`** (API response caches — safe to delete and regenerate):
- `heating_fuel.json` (793 KB) — ACS heating fuel % by 5-digit FIPS
- `noaa_normals_cache.json` (1.7 MB) — Cached NOAA station data

---

## Known Issues / Notes

- `normalize()` in script 5 has a regex quirk: `r'\bcorp\.?'` strips only the prefix `corp` from `corporation`, leaving `oration` (e.g., `'Avista Corporation'` -> `'avista oration'`). The `MANUAL_GEO_TO_EXCEL` overrides compensate for this consistently on both sides of the match.
- Script 5 join is fully state-constrained — multi-state companies (Avista WA/OR/ID, MidAmerican IA/IL/NE/SD) get state-specific financials only for their respective territories.
- `electric_territories.geojson` is 230 MB — loads slowly in browser.
- `ResStock2025_AMY2018_1_baseline.parquet` is 444 MB and not yet integrated into the map.
