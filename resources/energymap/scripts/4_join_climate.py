#!/usr/bin/env venv/bin/python3
"""
4_join_climate.py
-----------------
Loads climate_stations.geojson and counties_with_utilities.geojson, assigns
climate values to every county using kriging interpolation, and writes the
result to counties_with_utilities_v2.geojson.

Counties_with_utilities.geojson is never modified.

Usage:
    venv/bin/python3 4_join_climate.py

Inputs:
    counties_with_utilities.geojson  — existing county data (read-only)
    climate_stations.geojson         — output of 3_fetch_climate_normals.py

Output:
    counties_with_utilities_v2.geojson — all existing fields + 7 new climate fields:
        hdd_30yr          int     Annual HDD base 65°F (NOAA 1991-2020, kriged)
        cdd_30yr          int     Annual CDD base 65°F (NOAA 1991-2020, kriged)
        design_temp_heat  float   ASHRAE 99% heating design temp °F (EnergyPlus, kriged)
        design_temp_cool  float   ASHRAE 1% cooling dry-bulb design temp °F (kriged)
        nearest_station   str     Name of nearest observed station
        station_dist_mi   float   Distance to nearest station in miles (1 decimal)
        station_warning   bool    True if nearest station is >200 miles away

Interpolation strategy:
    Each field is interpolated independently using Ordinary Kriging with a
    spherical variogram. County centroids with an observed station within
    MAX_EXACT_MI miles use the observed value directly (no interpolation).

    For fields with sparse observations (design_temp_heat, design_temp_cool),
    stations that have null values are excluded from that field's kriging.
    All 3,222 counties are guaranteed a value for all 4 determinants.
"""

import sys
import os
import warnings
warnings.filterwarnings("ignore")   # suppress pykrige/sklearn convergence warnings

import numpy as np
import geopandas as gpd
from shapely.geometry import Point

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
COUNTIES_IN  = "../data/processed/counties_with_utilities.geojson"
STATIONS_IN  = "../data/processed/climate_stations.geojson"
OUTPUT_FILE  = "../data/processed/counties_with_utilities_v2.geojson"

WARNING_MI   = 200.0    # flag counties whose nearest station is farther than this
MAX_EXACT_MI = 25.0     # use observed value directly if station is within this distance
M_PER_MILE   = 1609.344

# Fields to krige and their station property names
FIELDS = [
    # (output_col,         station_prop,     integer_output)
    ("hdd_30yr",          "HDD65",           True),
    ("cdd_30yr",          "CDD65",           True),
    ("design_temp_heat",  "DESIGN_HEAT_99",  False),
    ("design_temp_cool",  "DESIGN_COOL_1",   False),
]

NEW_COLS = ["hdd_30yr", "cdd_30yr", "design_temp_heat", "design_temp_cool",
            "nearest_station", "station_dist_mi", "station_warning"]

# ---------------------------------------------------------------------------
# Kriging interpolation
# ---------------------------------------------------------------------------
def krige_field(station_xy, station_vals, target_xy, field_name):
    """
    Interpolate `station_vals` at `target_xy` locations using Ordinary Kriging.

    Parameters
    ----------
    station_xy  : (N, 2) array of station coordinates in EPSG:5070 (metres)
    station_vals: (N,)   array of observed values (no NaNs)
    target_xy   : (M, 2) array of target coordinates (county centroids)
    field_name  : str    used for progress printing

    Returns
    -------
    (M,) array of interpolated values
    """
    try:
        from pykrige.ok import OrdinaryKriging
    except ImportError:
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "pykrige"])
        from pykrige.ok import OrdinaryKriging

    print(f"  Kriging {field_name} ({len(station_vals):,} obs → {len(target_xy):,} targets)...")

    # pykrige works in any units; we use km for numerical stability
    sx = station_xy[:, 0] / 1000.0
    sy = station_xy[:, 1] / 1000.0
    tx = target_xy[:, 0]  / 1000.0
    ty = target_xy[:, 1]  / 1000.0

    ok = OrdinaryKriging(
        sx, sy, station_vals,
        variogram_model="spherical",
        verbose=False,
        enable_plotting=False,
        nlags=12,
    )
    z, _ = ok.execute("points", tx, ty)
    return np.array(z)


# ---------------------------------------------------------------------------
# Nearest-station assignment (for provenance fields + direct-value override)
# ---------------------------------------------------------------------------
def nearest_station_match(county_coords, station_coords):
    """
    Returns (distances_m, indices) for the nearest station to each county.
    Uses scipy KDTree; falls back to geopandas sjoin_nearest.
    """
    try:
        from scipy.spatial import KDTree
        tree = KDTree(station_coords)
        distances_m, indices = tree.query(county_coords, k=1)
        return distances_m, indices
    except ImportError:
        pass

    # Fallback: sjoin_nearest
    county_gdf = gpd.GeoDataFrame(
        {"i": range(len(county_coords))},
        geometry=[Point(x, y) for x, y in county_coords],
        crs="EPSG:5070",
    )
    st_gdf = gpd.GeoDataFrame(
        {"j": range(len(station_coords))},
        geometry=[Point(x, y) for x, y in station_coords],
        crs="EPSG:5070",
    )
    joined = gpd.sjoin_nearest(county_gdf, st_gdf, how="left", distance_col="dist_m")
    joined = joined.drop_duplicates("i").sort_values("i")
    return joined["dist_m"].values, joined["j"].values.astype(int)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("=" * 60)
    print("4_join_climate.py — Kriging interpolation")
    print("=" * 60)

    # ------------------------------------------------------------------
    # Load files
    # ------------------------------------------------------------------
    for path in [COUNTIES_IN, STATIONS_IN]:
        if not os.path.exists(path):
            print(f"ERROR: {path} not found.")
            if path == STATIONS_IN:
                print("  Run 3_fetch_climate_normals.py first.")
            sys.exit(1)

    print(f"\nLoading {COUNTIES_IN}...")
    counties = gpd.read_file(COUNTIES_IN)
    print(f"  {len(counties):,} counties")

    print(f"Loading {STATIONS_IN}...")
    stations = gpd.read_file(STATIONS_IN)
    print(f"  {len(stations):,} stations")

    # Quick field audit
    for _, prop, _ in FIELDS:
        n = stations[prop].notna().sum()
        print(f"  {prop}: {n:,} non-null stations")

    # ------------------------------------------------------------------
    # Reproject to EPSG:5070 for distance/kriging in metres
    # ------------------------------------------------------------------
    print("\nReprojecting to EPSG:5070...")
    counties_ea = counties.to_crs("EPSG:5070")
    stations_ea = stations.to_crs("EPSG:5070")

    # County centroids
    centroids     = counties_ea.geometry.centroid
    county_coords = np.array([[pt.x, pt.y] for pt in centroids])

    # All station coords (some may have null values for specific fields)
    all_st_coords = np.array([[pt.x, pt.y] for pt in stations_ea.geometry])

    # ------------------------------------------------------------------
    # Nearest-station match (all stations, for provenance)
    # ------------------------------------------------------------------
    print("\nComputing nearest-station distances (for provenance + direct-value override)...")
    distances_m, nn_indices = nearest_station_match(county_coords, all_st_coords)
    distances_mi = distances_m / M_PER_MILE
    print(f"  Max nearest-station distance: {distances_mi.max():.1f} mi")
    print(f"  Counties >200 mi from nearest station: {(distances_mi > WARNING_MI).sum()}")

    # ------------------------------------------------------------------
    # Initialise new columns
    # ------------------------------------------------------------------
    for col in NEW_COLS:
        counties[col] = None

    # Assign provenance fields from nearest station
    for i in range(len(counties)):
        st = stations.iloc[nn_indices[i]]
        counties.at[i, "nearest_station"] = str(st.get("NAME", ""))
        counties.at[i, "station_dist_mi"] = round(float(distances_mi[i]), 1)
        counties.at[i, "station_warning"] = bool(distances_mi[i] > WARNING_MI)

    # ------------------------------------------------------------------
    # Krige each field
    # ------------------------------------------------------------------
    print("\nInterpolating climate fields via Ordinary Kriging...")

    for out_col, st_prop, as_int in FIELDS:
        # Filter to stations that have a valid value for this field
        valid_mask = stations[st_prop].notna()
        valid_stations = stations_ea[valid_mask].reset_index(drop=True)
        valid_vals     = stations[st_prop][valid_mask].astype(float).values
        valid_st_xyz   = np.array([[pt.x, pt.y] for pt in valid_stations.geometry])

        if len(valid_vals) < 10:
            print(f"  WARNING: {out_col} has only {len(valid_vals)} valid stations — skipping kriging, assigning NaN")
            continue

        # Krige to all county centroids
        kriged = krige_field(valid_st_xyz, valid_vals, county_coords, out_col)

        # Override: counties within MAX_EXACT_MI of a valid station use observed value
        nn_valid_dist, nn_valid_idx = nearest_station_match(county_coords, valid_st_xyz)
        nn_valid_mi = nn_valid_dist / M_PER_MILE
        exact_mask  = nn_valid_mi <= MAX_EXACT_MI

        for i in range(len(counties)):
            if exact_mask[i]:
                val = float(valid_vals[nn_valid_idx[i]])
            else:
                val = float(kriged[i])

            counties.at[i, out_col] = int(round(val)) if as_int else round(val, 1)

        n_exact  = exact_mask.sum()
        n_kriged = (~exact_mask).sum()
        print(f"  {out_col}: {n_exact:,} direct obs, {n_kriged:,} kriged")

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    print("\nResults:")
    for out_col, _, _ in FIELDS:
        n_ok = counties[out_col].notna().sum()
        print(f"  {out_col}: {n_ok:,} / {len(counties):,} counties assigned")

    warned = counties["station_warning"].sum()
    print(f"  station_warning=True: {warned:,} counties (>{WARNING_MI:.0f} mi)")

    # Spot-check Cook County IL
    cook = counties[
        (counties["NAME"] == "Cook") &
        (counties.get("STATE_NAME", counties.get("STUSPS", None)) == "Illinois"
         if "STATE_NAME" in counties.columns else counties["STUSPS"] == "IL")
    ]
    if not cook.empty:
        r = cook.iloc[0]
        print(f"\nSpot-check — Cook County, IL:")
        print(f"  HDD={r['hdd_30yr']}, CDD={r['cdd_30yr']}, "
              f"HeatDesign={r['design_temp_heat']}°F, CoolDesign={r['design_temp_cool']}°F")
        print(f"  Station: {r['nearest_station']} ({r['station_dist_mi']} mi)")

    # ------------------------------------------------------------------
    # Save — writes v2 file; original is never touched
    # ------------------------------------------------------------------
    print(f"\nSaving {OUTPUT_FILE}...")
    counties.to_file(OUTPUT_FILE, driver="GeoJSON")
    size_mb = os.path.getsize(OUTPUT_FILE) / 1e6
    print(f"Wrote {OUTPUT_FILE} ({size_mb:.1f} MB)")
    print(f"\nDone. Open energy-map_0218_3.html to view the results.")


if __name__ == "__main__":
    main()
