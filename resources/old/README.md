# old/

Superseded work, kept for reference. **Nothing in the map build reads anything in here.**

| folder | what it was | why it is here |
|---|---|---|
| `energymap/` | County-level heating fuel, NOAA climate normals, ResStock and gas-financials analysis, with its own numbered pipeline and outputs | Its two territory geojson layers were the only thing the map used; those now live in `../utility_territories/raw/`. The rest is a separate finished analysis |
| `Heating Fuel Mapping/` | Census-tract heating fuel leaflet maps for NY State and the US, in R | Never referenced by the map build at all |
| `citygate_monthly/` | Volume-weighted annual citygate price, computed from EIA's monthly price and volume series | The map reverted to EIA's published annual citygate price; see `../citygate_annual/` |

`Heating Fuel Mapping/` is **its own git repository** — its `.git` moved with it, so its
history is intact and it can still be worked on in place.

Two caveats if you ever revive `energymap/`:

- Its `venv/` will not work from this location; recreate it.
- Its `data/sources/sources.json` still describes `gas_territories.geojson` and
  `counties.geojson` as living in `data/base/`. They were moved to
  `../utility_territories/raw/`, and `scripts/2_join_utilities.py` and
  `scripts/5_join_gas_financials.py` were repointed there. `electric_territories.geojson`
  is still in `data/base/` where it always was.
