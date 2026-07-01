"""
Spatial join: for each county, find all overlapping electric and gas utility territories.
Outputs counties_with_utilities.geojson with two new attributes:
  - electric_utilities: comma-separated list of electric utility names
  - gas_utilities:      comma-separated list of gas utility names

Usage:
    pip3 install geopandas shapely
    python3 join_utilities.py
"""

import json
import sys

try:
    import geopandas as gpd
except ImportError:
    print("Installing geopandas...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "geopandas", "shapely"])
    import geopandas as gpd

from shapely.validation import make_valid

print("Loading files...")
counties  = gpd.read_file("counties.geojson")
electric  = gpd.read_file("electric_territories.geojson")
gas       = gpd.read_file("gas_territories.geojson")

# Ensure all layers use the same CRS (WGS84)
counties  = counties.to_crs("EPSG:4326")
electric  = electric.to_crs("EPSG:4326")
gas       = gas.to_crs("EPSG:4326")

# Fix any invalid geometries
print("Validating geometries...")
counties["geometry"]  = counties["geometry"].apply(make_valid)
electric["geometry"]  = electric["geometry"].apply(make_valid)
gas["geometry"]       = gas["geometry"].apply(make_valid)

print(f"  Counties:  {len(counties):,}")
print(f"  Electric:  {len(electric):,}")
print(f"  Gas:       {len(gas):,}")

def find_overlapping(counties_gdf, utilities_gdf, name_field="NAME"):
    """
    For each county, return a list of utility names whose geometry
    intersects the county geometry.
    Returns a list of strings (one per county), comma-separated utility names.
    """
    # Spatial join: match any utility that intersects each county
    joined = gpd.sjoin(
        counties_gdf[["geometry"]].reset_index(),
        utilities_gdf[["geometry", name_field]].reset_index(drop=True),
        how="left",
        predicate="intersects"
    )

    # Group by county index and collect utility names
    grouped = (
        joined
        .dropna(subset=[name_field])
        .groupby("index")[name_field]
        .apply(lambda names: ", ".join(sorted(set(names.dropna()))))
    )

    # Reindex to match counties (counties with no match get empty string)
    result = grouped.reindex(counties_gdf.index, fill_value="")
    return result.tolist()

print("\nJoining electric utilities to counties...")
counties["electric_utilities"] = find_overlapping(counties, electric, "NAME")

print("Joining gas utilities to counties...")
counties["gas_utilities"] = find_overlapping(counties, gas, "NAME")

# Quick summary
elec_count = (counties["electric_utilities"] != "").sum()
gas_count  = (counties["gas_utilities"] != "").sum()
print(f"\nResults:")
print(f"  Counties with ≥1 electric utility: {elec_count:,} / {len(counties):,}")
print(f"  Counties with ≥1 gas utility:      {gas_count:,} / {len(counties):,}")

# Sample output
print("\nSample (first 3 counties):")
for _, row in counties[["NAME", "electric_utilities", "gas_utilities"]].head(3).iterrows():
    print(f"  {row['NAME']}")
    print(f"    Electric: {row['electric_utilities'][:80] or '(none)'}{'…' if len(row['electric_utilities']) > 80 else ''}")
    print(f"    Gas:      {row['gas_utilities'][:80] or '(none)'}{'…' if len(row['gas_utilities']) > 80 else ''}")

print("\nSaving counties_with_utilities.geojson...")
counties.to_file("counties_with_utilities.geojson", driver="GeoJSON")

size_mb = counties.to_json().__len__() / 1_000_000
print(f"Done! File size: ~{size_mb:.1f} MB")
print("counties_with_utilities.geojson is ready.")
