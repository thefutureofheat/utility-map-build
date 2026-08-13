# State-Year Minimum Wage & Income Panel

A state-year panel (50 states + DC, 1990–present) combining effective minimum
wage and per-capita personal income.

## Files

- `code/build_income_minwage_panel.R` — builds the panel end-to-end
- `data/income_minwage_panel.csv` — output panel

## Columns

| Column | Description |
|---|---|
| `state` | Two-letter state abbreviation (50 states + DC) |
| `year` | Calendar year |
| `min_wage_effective` | Effective minimum wage in dollars/hour: the greater of the state rate and the federal floor |
| `min_wage_source` | `"state"` if the state rate binds, `"federal_floor"` if the federal minimum binds (including all years for states with no state minimum wage law) |
| `income_per_capita` | Per-capita personal income, nominal dollars |

## Sources

### Minimum wage — FRED (Federal Reserve Bank of St. Louis)

- API: [FRED API](https://fred.stlouisfed.org/docs/api/fred/), via the `fredr` R package
- Series pattern: `STTMINWG{ST}` per state (e.g. `STTMINWGCA` for California, `STTMINWGDC` for DC), and `STTMINWGFG` for the federal minimum wage floor
- States without their own FRED series (no state minimum wage law, or no series coverage) use the federal floor for every year
- Requires env var `FRED_API_KEY`

### Income — BEA (U.S. Bureau of Economic Analysis)

- API: [BEA Regional API](https://apps.bea.gov/api/signup/), Regional dataset
- Table: `SAINC1` (State Annual Personal Income Summary), LineCode 3 (per-capita personal income)
- Single source for the full 1990–present range
- Requires env var `BEA_API_KEY`

## Methodology note

`income_per_capita` is BEA per-capita personal income — a **mean**, individual-level
measure that includes non-wage income (dividends, rent, transfer payments, etc.).
It is **not** median household income.

A median-household-income series (e.g. Census ACS `B19013_001E`) exists only from
2005 onward. Splicing it to a second pre-2005 source (BEA per-capita income, with
or without a household-size adjustment) was evaluated but dropped: it required
combining a per-capita and a household-level measure, backcasting via a limited
Decennial Census (1990 household size data is not available through the Census
API), and stitching two data sources at an arbitrary splice point. The single-source
BEA series was chosen instead for simplicity and full historical coverage, at the
cost of measuring mean per-capita income rather than median household income.

## Coverage

- Years: 1990 through the most recent year common to both sources (reported by
  the script's console summary at build time; currently through 2025)
- Geography: 50 states + DC. Territories (Guam, Puerto Rico, U.S. Virgin Islands)
  are excluded.

## Running

```bash
export FRED_API_KEY=...
export BEA_API_KEY=...
Rscript code/build_income_minwage_panel.R
```
