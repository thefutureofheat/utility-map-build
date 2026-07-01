#!/usr/bin/env python3
"""
6_resstock_county_summary.py
-----------------------------
Aggregates ResStock 2025 baseline data to the county level and writes
a JSON file keyed by 5-digit county FIPS code.

Each county record contains weighted-average values for every field
defined in SUMMARY_FIELDS below. To add more variables, just append
entries to SUMMARY_FIELDS — no other changes needed.

Aggregation method: weighted mean using `weight` column (each row
represents a different number of actual US housing units).

Inputs:
    data/sources/ResStock2025_AMY2018_1_baseline.parquet

Output:
    data/processed/resstock_county_summary.json
        {
          "05001": {
            "avg_sqft": 1842.3,
            "avg_heating_load_kbtu": 28400.1,
            ...
            "n_samples": 412,
            "total_units_represented": 18234
          },
          ...
        }

Usage (run from scripts/ directory):
    python3 6_resstock_county_summary.py
"""

import json
import os
import sys
import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PARQUET_IN   = "../data/sources/ResStock2025_AMY2018_1_baseline.parquet"
COUNTIES_GEO = "../data/processed/counties_with_utilities_v2.geojson"
JSON_OUT     = "../data/processed/resstock_county_summary.json"

# ---------------------------------------------------------------------------
# SUMMARY FIELDS
# Add any ResStock column here to include it in the county summary.
# Format: (resstock_column_name, output_key_name)
# ---------------------------------------------------------------------------
SUMMARY_FIELDS = [
    # Building size
    ("in.sqft..ft2",                                    "avg_sqft"),

    # Heating & cooling loads (energy actually delivered to conditioned space)
    ("out.load.heating.energy_delivered..kbtu",         "avg_heating_load_kbtu"),
    ("out.load.cooling.energy_delivered..kbtu",         "avg_cooling_load_kbtu"),

    # HVAC system capacity (equipment sizing)
    ("out.capacity.heating..btu_per_hr",                "avg_heating_capacity_btuh"),
    ("out.capacity.cooling..btu_per_hr",                "avg_cooling_capacity_btuh"),

    # Total energy consumption by fuel (kWh equivalent)
    ("out.natural_gas.total.energy_consumption..kwh",           "avg_natural_gas_kwh"),
    ("out.electricity.total.energy_consumption..kwh",           "avg_electricity_kwh"),
    ("out.propane.total.energy_consumption..kwh",               "avg_propane_kwh"),
    ("out.fuel_oil.total.energy_consumption..kwh",              "avg_fuel_oil_kwh"),

    # Space heating by fuel (main + HP backup; electricity also includes fans/pumps)
    # Note: these are per-home averages across ALL homes (inc. those with 0 for that fuel)
    ("out.electricity.heating.energy_consumption..kwh",         "avg_elec_space_heat_kwh"),
    ("out.electricity.heating_hp_bkup.energy_consumption..kwh", "avg_elec_hp_bkup_kwh"),
    ("out.electricity.heating_fans_pumps.energy_consumption..kwh","avg_elec_heat_fans_pumps_kwh"),
    ("out.natural_gas.heating.energy_consumption..kwh",         "avg_gas_space_heat_kwh"),
    ("out.natural_gas.heating_hp_bkup.energy_consumption..kwh", "avg_gas_hp_bkup_kwh"),
    ("out.propane.heating.energy_consumption..kwh",             "avg_propane_space_heat_kwh"),
    ("out.propane.heating_hp_bkup.energy_consumption..kwh",     "avg_propane_hp_bkup_kwh"),
    ("out.fuel_oil.heating.energy_consumption..kwh",            "avg_fuel_oil_space_heat_kwh"),
    ("out.fuel_oil.heating_hp_bkup.energy_consumption..kwh",    "avg_fuel_oil_hp_bkup_kwh"),

    # Water heating by fuel
    ("out.electricity.hot_water.energy_consumption..kwh",       "avg_elec_water_heat_kwh"),
    ("out.electricity.hot_water_solar_th.energy_consumption..kwh","avg_elec_solar_water_heat_kwh"),
    ("out.natural_gas.hot_water.energy_consumption..kwh",       "avg_gas_water_heat_kwh"),
    ("out.propane.hot_water.energy_consumption..kwh",           "avg_propane_water_heat_kwh"),
    ("out.fuel_oil.hot_water.energy_consumption..kwh",          "avg_fuel_oil_water_heat_kwh"),

    # ── Add more fields below this line ─────────────────────────────────────
    # ("out.utility_bills.total_bill..usd",                     "avg_total_bill_usd"),
    # ("out.emissions.total.lrmer_mid_case_15..co2e_kg",        "avg_emissions_co2e_kg"),
    # ("out.energy_burden..percentage",                         "avg_energy_burden_pct"),
    # ("out.electricity.cooling.energy_consumption..kwh",       "avg_elec_cooling_kwh"),
]

# ---------------------------------------------------------------------------
# Build FIPS crosswalk: (state_abbrev, county_name_lower) → 5-digit FIPS
# ResStock uses internal county IDs, not standard FIPS.
# We derive FIPS by matching in.state + in.county_name to our GeoJSON.
# ---------------------------------------------------------------------------
STATE_ABBREVS = {
    "Alabama":"AL","Alaska":"AK","Arizona":"AZ","Arkansas":"AR","California":"CA",
    "Colorado":"CO","Connecticut":"CT","Delaware":"DE","Florida":"FL","Georgia":"GA",
    "Hawaii":"HI","Idaho":"ID","Illinois":"IL","Indiana":"IN","Iowa":"IA","Kansas":"KS",
    "Kentucky":"KY","Louisiana":"LA","Maine":"ME","Maryland":"MD","Massachusetts":"MA",
    "Michigan":"MI","Minnesota":"MN","Mississippi":"MS","Missouri":"MO","Montana":"MT",
    "Nebraska":"NE","Nevada":"NV","New Hampshire":"NH","New Jersey":"NJ","New Mexico":"NM",
    "New York":"NY","North Carolina":"NC","North Dakota":"ND","Ohio":"OH","Oklahoma":"OK",
    "Oregon":"OR","Pennsylvania":"PA","Rhode Island":"RI","South Carolina":"SC",
    "South Dakota":"SD","Tennessee":"TN","Texas":"TX","Utah":"UT","Vermont":"VT",
    "Virginia":"VA","Washington":"WA","West Virginia":"WV","Wisconsin":"WI","Wyoming":"WY",
    "District of Columbia":"DC",
}

print(f"Building FIPS crosswalk from {COUNTIES_GEO}...")
with open(COUNTIES_GEO) as f:
    gj = json.load(f)

fips_lookup = {}   # (state_abbrev, county_name_lower) -> 5-digit FIPS
for feat in gj["features"]:
    p = feat["properties"]
    state_full  = p.get("STATE_NAME", "")
    state_abbr  = STATE_ABBREVS.get(state_full, "")
    county_name = p.get("NAME", "").strip().lower()
    geoid       = str(p.get("GEOID", "")).zfill(5)
    if state_abbr and county_name and geoid:
        fips_lookup[(state_abbr, county_name)] = geoid

print(f"  {len(fips_lookup):,} counties in crosswalk")

# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------
print(f"Loading {PARQUET_IN}...")
cols_needed = (
    ["in.county", "in.county_name", "in.state", "weight", "completed_status"]
    + [src for src, _ in SUMMARY_FIELDS]
)

df = pd.read_parquet(PARQUET_IN, columns=cols_needed)
print(f"  Loaded {len(df):,} rows, {len(df.columns)} columns")

# ---------------------------------------------------------------------------
# Filter
# ---------------------------------------------------------------------------
before = len(df)
df = df[df["completed_status"] == "Success"]
print(f"  Kept {len(df):,} rows with completed_status=Success ({before - len(df):,} dropped)")

# ---------------------------------------------------------------------------
# Map to standard FIPS via (state, county_name)
# in.county_name is like "Cook County" — strip " County" suffix to get base name
# ---------------------------------------------------------------------------
def to_fips(row):
    state = str(row["in.state"]).strip()
    name  = str(row["in.county_name"]).strip().lower()
    # Try exact match first, then strip common suffixes
    fips = fips_lookup.get((state, name))
    if fips is None:
        base = name.replace(" county", "").replace(" parish", "").replace(" borough", "").strip()
        fips = fips_lookup.get((state, base + " county")) \
            or fips_lookup.get((state, base + " parish")) \
            or fips_lookup.get((state, base))
    return fips

print("Mapping rows to standard FIPS...")
df["fips"] = df.apply(to_fips, axis=1)

n_matched   = df["fips"].notna().sum()
n_unmatched = df["fips"].isna().sum()
print(f"  Matched: {n_matched:,} rows  |  Unmatched: {n_unmatched:,} rows")
if n_unmatched > 0:
    unmatched_counties = df[df["fips"].isna()][["in.state","in.county_name"]].drop_duplicates()
    print(f"  Unmatched counties ({len(unmatched_counties)}):")
    for _, r in unmatched_counties.head(20).iterrows():
        print(f"    {r['in.state']}: {r['in.county_name']}")

df = df[df["fips"].notna()].copy()

# ---------------------------------------------------------------------------
# Weighted-mean aggregation by county
# ---------------------------------------------------------------------------
print("Aggregating by county (weighted mean)...")

def weighted_mean(values, weights):
    """Return weighted mean, or NaN if no valid data."""
    mask = values.notna() & weights.notna() & (weights > 0)
    if mask.sum() == 0:
        return float("nan")
    v = values[mask].values.astype(float)
    w = weights[mask].values.astype(float)
    return float(np.average(v, weights=w))

results = {}
grouped = df.groupby("fips")
total_counties = grouped.ngroups

for i, (fips, group) in enumerate(grouped, 1):
    if i % 500 == 0 or i == total_counties:
        print(f"  {i:,}/{total_counties:,} counties...", end="\r")

    record = {
        "n_samples": int(len(group)),
        "total_units_represented": int(group["weight"].sum()),
    }

    for src_col, out_key in SUMMARY_FIELDS:
        if src_col not in group.columns:
            record[out_key] = None
            continue
        wm = weighted_mean(group[src_col], group["weight"])
        record[out_key] = None if np.isnan(wm) else round(wm, 2)

    results[fips] = record

print(f"\n  Aggregated {len(results):,} counties")

# ---------------------------------------------------------------------------
# Write output
# ---------------------------------------------------------------------------
print(f"Writing {JSON_OUT}...")
with open(JSON_OUT, "w") as f:
    json.dump(results, f)

size_kb = os.path.getsize(JSON_OUT) / 1024
print(f"  Done — {size_kb:.0f} KB")

# ---------------------------------------------------------------------------
# Spot-check: Cook County, IL = FIPS 17031
# ---------------------------------------------------------------------------
cook = results.get("17031")
if cook:
    print("\nSpot-check — Cook County, IL (FIPS 17031):")
    print(f"  Samples: {cook['n_samples']:,}  |  Units represented: {cook['total_units_represented']:,}")
    for _, out_key in SUMMARY_FIELDS:
        val = cook.get(out_key)
        print(f"  {out_key}: {val}")
else:
    print("\nWARNING: Cook County (17031) not found in output.")

print("\nDone. Output:", JSON_OUT)
print("Next: merge resstock_county_summary.json into the map pipeline.")
