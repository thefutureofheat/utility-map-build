"""
Spatial join: for each county, find overlapping electric and gas utility territories,
compute what fraction of the county each utility covers, filter by a minimum threshold,
and list utilities as "Name (XX%)" ordered largest to smallest.

Output: counties_with_utilities.geojson

Usage:
    pip3 install geopandas shapely
    python3 join_utilities.py

Tunable parameter:
    MIN_COVERAGE_PCT — utilities covering less than this fraction of a county are excluded.
    Default is 1% (0.01). Raise it to be more restrictive.
"""

import sys

try:
    import geopandas as gpd
    from shapely.validation import make_valid
except ImportError:
    print("Installing geopandas...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "geopandas", "shapely"])
    import geopandas as gpd
    from shapely.validation import make_valid

# ── Tunable ──────────────────────────────────
MIN_COVERAGE_PCT = 0.01   # 1% minimum — utilities covering less than this are excluded
# ─────────────────────────────────────────────

print("Loading files...")
counties = gpd.read_file("../../../utility_territories/raw/counties.geojson")
electric = gpd.read_file("../data/base/electric_territories.geojson")
gas      = gpd.read_file("../../../utility_territories/raw/gas_territories.geojson")

# Reproject to a equal-area CRS for accurate area calculations
# EPSG:5070 = Conus Albers, good for contiguous US
print("Reprojecting to Albers Equal Area for accurate area calculations...")
counties_ea = counties.to_crs("EPSG:5070")
electric_ea = electric.to_crs("EPSG:5070")
gas_ea      = gas.to_crs("EPSG:5070")

# Fix invalid geometries
print("Validating geometries...")
counties_ea["geometry"] = counties_ea["geometry"].apply(make_valid)
electric_ea["geometry"] = electric_ea["geometry"].apply(make_valid)
gas_ea["geometry"]      = gas_ea["geometry"].apply(make_valid)

print(f"  Counties: {len(counties_ea):,}")
print(f"  Electric: {len(electric_ea):,}")
print(f"  Gas:      {len(gas_ea):,}")

# Precompute county areas
counties_ea["_county_area"] = counties_ea.geometry.area


def compute_coverage(counties_gdf, utilities_gdf, label):
    """
    For each county, intersect with each overlapping utility polygon,
    compute what fraction of the county that utility covers,
    filter by MIN_COVERAGE_PCT, and return a list of
    "Utility Name (XX%)" strings ordered largest to smallest.
    Returns a list of strings (one per county).
    """
    print(f"\nProcessing {label}...")

    # Spatial join to find candidates (bounding-box pre-filter for speed)
    joined = gpd.sjoin(
        counties_gdf[["geometry", "_county_area"]].reset_index().rename(columns={"index": "county_idx"}),
        utilities_gdf[["geometry", "NAME"]].reset_index().rename(columns={"index": "util_idx"}),
        how="left",
        predicate="intersects"
    )

    results = [""] * len(counties_gdf)
    total   = joined["county_idx"].nunique()
    done    = 0

    for county_idx, group in joined.groupby("county_idx"):
        county_geom = counties_gdf.geometry.iloc[county_idx]
        county_area = counties_gdf["_county_area"].iloc[county_idx]
        done += 1

        if done % 500 == 0 or done == total:
            print(f"  {done:,}/{total:,} counties processed", end="\r")

        entries = []
        for _, row in group.iterrows():
            if isinstance(row.get("NAME"), float):  # NaN — no match
                continue
            util_idx  = int(row["util_idx"])
            util_geom = utilities_gdf.geometry.iloc[util_idx]
            util_name = utilities_gdf["NAME"].iloc[util_idx]

            try:
                intersection = county_geom.intersection(util_geom)
                overlap_area = intersection.area
            except Exception:
                continue

            if county_area > 0:
                fraction = overlap_area / county_area
            else:
                fraction = 0

            if fraction >= MIN_COVERAGE_PCT:
                entries.append((util_name, fraction))

        # Sort largest coverage first
        entries.sort(key=lambda x: x[1], reverse=True)

        # Format as "Name (XX%)" — 1 decimal, show "<1%" if rounds to 0
        parts = []
        for util_name_f, frac in entries:
            pct = frac * 100
            pct_str = "<1%" if pct < 1 else f"{round(pct):.0f}%"
            parts.append(f"{util_name_f} ({pct_str})")
        formatted = " | ".join(parts)
        results[county_idx] = formatted

    print(f"\n  Done.")
    return results


electric_results = compute_coverage(counties_ea, electric_ea, "Electric")
gas_results      = compute_coverage(counties_ea, gas_ea,      "Gas")

# Attach results to the original (WGS84) counties GeoDataFrame
counties["electric_utilities"] = electric_results
counties["gas_utilities"]      = gas_results

# Summary stats
elec_matched = sum(1 for v in electric_results if v)
gas_matched  = sum(1 for v in gas_results if v)
print(f"\nSummary:")
print(f"  Counties with ≥1 electric utility (>{MIN_COVERAGE_PCT*100:.0f}% coverage): {elec_matched:,} / {len(counties):,}")
print(f"  Counties with ≥1 gas utility      (>{MIN_COVERAGE_PCT*100:.0f}% coverage): {gas_matched:,} / {len(counties):,}")

# Sample output
print(f"\nSample (first 5 counties with matches):")
sample = counties[counties["electric_utilities"] != ""].head(5)
for _, row in sample.iterrows():
    print(f"\n  {row['NAME']}, {row.get('STATE_NAME','')}")
    print(f"    Electric: {row['electric_utilities'][:100]}{'…' if len(row['electric_utilities']) > 100 else ''}")
    print(f"    Gas:      {row['gas_utilities'][:100] or '(none)'}{'…' if len(row['gas_utilities']) > 100 else ''}")

# ─────────────────────────────────────────────
# MERGE HEATING FUEL DATA
# ─────────────────────────────────────────────

HEATING_FILE = "../data/cache/heating_fuel.json"

import os
import json as _json

if not os.path.exists(HEATING_FILE):
    print(f"\nWARNING: {HEATING_FILE} not found — skipping heating fuel data.")
    print("Run fetch_heating_fuel.py first to generate it.")
else:
    print(f"\nMerging heating fuel data from {HEATING_FILE}...")
    with open(HEATING_FILE) as f:
        heating = _json.load(f)

    # Determine FIPS field
    fips_field = None
    for candidate in ["GEOID", "FIPS", "geoid", "fips"]:
        if candidate in counties.columns:
            fips_field = candidate
            break
    if fips_field is None and "STATEFP" in counties.columns and "COUNTYFP" in counties.columns:
        counties["GEOID"] = counties["STATEFP"] + counties["COUNTYFP"]
        fips_field = "GEOID"

    if fips_field is None:
        print("  ERROR: Could not find FIPS/GEOID field. Skipping heating fuel merge.")
    else:
        FUEL_FIELDS = [
            "total_housing_units", "pct_electricity", "pct_utility_gas",
            "pct_bottled_gas", "pct_any_gas", "pct_fuel_oil",
            "pct_wood", "pct_solar", "pct_other_fuel", "pct_no_fuel",
        ]
        for field in FUEL_FIELDS:
            counties[field] = None

        matched = 0
        for idx, row in counties.iterrows():
            fips = str(row[fips_field]).zfill(5)
            if fips in heating:
                for field in FUEL_FIELDS:
                    counties.at[idx, field] = heating[fips].get(field)
                matched += 1

        print(f"  Matched {matched:,} / {len(counties):,} counties to ACS heating fuel data")

# ─────────────────────────────────────────────
# SAVE
# ─────────────────────────────────────────────

print("\nSaving ../data/processed/counties_with_utilities.geojson...")
counties.to_file("../data/processed/counties_with_utilities.geojson", driver="GeoJSON")
print("Done!")
