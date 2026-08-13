# minwage-income-panel — state minimum wage and per-capita income

Two of the denominators the map uses to express a household's gas bill as a burden: how many
hours at the state minimum wage pay the annual bill, and what share of per-capita income it
represents.

**Sources**, both fetched live from APIs rather than downloaded files:

| series | provider | dataset |
|---|---|---|
| state minimum wage | FRED (St. Louis Fed) | state minimum wage series |
| per-capita personal income | BEA | SAINC1, LineCode 3 |

## Layout

```
processed/   the built panel
scripts/     s01_build_income_minwage_panel.R
```

No `raw/`: both series come from APIs, so there is nothing downloaded to keep. The tradeoff
is that the panel is only reproducible while those APIs are up and your keys work.

### processed/

`income_minwage_panel.csv` — one row per (state, year), 1990 onward:
`state, year, min_wage_effective, min_wage_source, income_per_capita`.

`min_wage_effective` is the effective average for the year, so a state that raised its wage
mid-year carries a fractional cent — Nevada 2024 is 12.006, Michigan 2025 is 10.563. Do not
round it when consuming; the map does not.

`min_wage_source` records whether the binding wage was the state's own or the federal floor.

### scripts/

`s01_build_income_minwage_panel.R` — requires `FRED_API_KEY` and `BEA_API_KEY` in the
environment and refuses to run without them. Run it from this `scripts/` folder; it writes
to `../processed/`.

**Income measure caveat**, from the script's own header: BEA per-capita personal income is a
mean at the individual level, not a median at the household level. It runs higher than a
household-median measure, so burdens computed against it look correspondingly lower. The 60%
state-median-income figure in `../smi-panel/` is the household-level alternative, and is the
better denominator where both are available.

## Who consumes this

`analysis/maps/eia_phmsa_timeseries_map/s09_build_affordability.py` reads
`processed/income_minwage_panel.csv` and supplies slots 0 and 1 of `affordability.json`.
Nothing else reads this folder.
