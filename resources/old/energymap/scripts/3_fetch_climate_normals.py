#!/usr/bin/env venv/bin/python3
"""
3_fetch_climate_normals.py
--------------------------
Downloads NOAA Climate Normals 1991-2020 (HDD/CDD base 65°F) and
EnergyPlus ASHRAE-compatible design temperatures (99% heating / 1% cooling),
merges them by spatial proximity, and writes climate_stations.geojson.

Usage:
    venv/bin/python3 3_fetch_climate_normals.py

Outputs:
    climate_stations.geojson  — Point layer, WGS84, one feature per NOAA station
    energyplus_design_temps.json  — Cache of parsed EnergyPlus .stat files (skip
                                    re-download on subsequent runs)

Data sources:
    NOAA Climate Normals 1991-2020 (no API key required) — single tar.gz, ~54 MB:
        https://www.ncei.noaa.gov/data/normals-annualseasonal/1991-2020/archive/
          us-climate-normals_1991-2020_v1.0.1_annualseasonal_multivariate_by-station_c20230404.tar.gz
        Each station is one CSV inside the archive with 1150+ columns including
        STATION, NAME, LATITUDE, LONGITUDE, ANN-HTDD-NORMAL, ANN-CLDD-NORMAL.

    EnergyPlus weather files (free, ASHRAE 169 design conditions):
        https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/index.html
        State dirs named like AK_Alaska/, IL_Illinois/, etc.
        Each zip contains a .stat file with ASHRAE design conditions.
"""

import sys
import os
import json
import re
import io
import zipfile
import time

import requests
import numpy as np
from scipy.spatial import KDTree
import geopandas as gpd
from shapely.geometry import Point

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
NOAA_ARCHIVE_URL = (
    "https://www.ncei.noaa.gov/data/normals-annualseasonal/1991-2020/archive/"
    "us-climate-normals_1991-2020_v1.0.1_annualseasonal_multivariate_by-station_c20230404.tar.gz"
)
NOAA_CACHE = "../data/cache/noaa_normals_cache.json"   # station metadata + HDD/CDD, keyed by station ID

EP_BASE    = "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America"
EP_CACHE    = "../data/cache/energyplus_design_temps.json"

DESIGN_MATCH_KM  = 50.0   # max distance (km) to link an EnergyPlus station to a NOAA station
REQUEST_DELAY    = 0.25   # seconds between EnergyPlus HTTP requests

HEADERS = {"User-Agent": "energy-map-project/1.0 (research)"}

# ---------------------------------------------------------------------------
# Helper: download text with retries
# ---------------------------------------------------------------------------
def fetch_text(url, retries=3, timeout=60):
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            r.raise_for_status()
            if r.headers.get("Content-Type", "").startswith("text/html") and url.endswith(".txt"):
                raise ValueError(f"Got HTML instead of text for {url}")
            return r.text
        except Exception as e:
            if attempt == retries - 1:
                raise
            print(f"  Retry {attempt+1}/{retries} for {url}: {e}")
            time.sleep(2)

def fetch_bytes(url, retries=3, timeout=60):
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            r.raise_for_status()
            return r.content
        except Exception as e:
            if attempt == retries - 1:
                raise
            print(f"  Retry {attempt+1}/{retries} for {url}: {e}")
            time.sleep(2)

# ---------------------------------------------------------------------------
# STEP 1: Download NOAA normals tar.gz and extract HDD/CDD per station
# ---------------------------------------------------------------------------
def load_noaa_normals():
    """
    Downloads the NOAA 1991-2020 annual/seasonal normals tar.gz (~54 MB),
    streams through each per-station CSV, and extracts:
        STATION, NAME, LATITUDE, LONGITUDE, ANN-HTDD-NORMAL, ANN-CLDD-NORMAL

    Returns dict: {station_id: {name, state, lat, lon, hdd, cdd}}

    Results are cached to NOAA_CACHE after first download so subsequent
    runs skip the 54 MB download.

    Archive format:
        One CSV per station, named like: USW00094728.csv
        Each CSV has a single data row (plus header) with 1150+ columns.
        Columns of interest: STATION, NAME, LATITUDE, LONGITUDE,
                             ANN-HTDD-NORMAL, ANN-CLDD-NORMAL
        Missing values are represented as empty string or blank.
        NAME field format: "CHICAGO OHARE INTERNATIONAL AP, IL US"
            — state is the 2-char code before " US" at the end.
    """
    import tarfile
    import csv

    if os.path.exists(NOAA_CACHE):
        print(f"Loading NOAA normals from cache ({NOAA_CACHE})...")
        with open(NOAA_CACHE) as f:
            cached = json.load(f)
        print(f"  {len(cached):,} stations loaded from cache")
        return cached

    print(f"Downloading NOAA normals archive (~54 MB)...")
    print(f"  {NOAA_ARCHIVE_URL}")
    r = requests.get(NOAA_ARCHIVE_URL, headers=HEADERS, stream=True, timeout=300)
    r.raise_for_status()

    # Stream into memory — 54 MB is manageable
    content = b""
    downloaded = 0
    for chunk in r.iter_content(chunk_size=1024 * 256):
        content += chunk
        downloaded += len(chunk)
        if downloaded % (5 * 1024 * 1024) < 1024 * 256:
            print(f"  Downloaded {downloaded / 1e6:.0f} MB...")

    print(f"  Download complete ({len(content) / 1e6:.1f} MB). Parsing stations...")

    stations = {}
    parsed = 0
    skipped = 0

    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.name.endswith(".csv"):
                continue
            try:
                f = tar.extractfile(member)
                if f is None:
                    continue
                reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))
                for row in reader:
                    sid  = row.get("STATION", "").strip()
                    name = row.get("NAME", "").strip()
                    lat_s = row.get("LATITUDE", "").strip()
                    lon_s = row.get("LONGITUDE", "").strip()
                    hdd_s = row.get("ANN-HTDD-NORMAL", "").strip()
                    cdd_s = row.get("ANN-CLDD-NORMAL", "").strip()

                    if not sid or not lat_s or not lon_s:
                        skipped += 1
                        continue

                    lat = float(lat_s)
                    lon = float(lon_s)

                    # Extract state from NAME: "CITY, ST US" → "ST"
                    state = ""
                    name_match = re.search(r',\s*([A-Z]{2})\s+US\s*$', name)
                    if name_match:
                        state = name_match.group(1)
                    # Trim the ", ST US" suffix from display name
                    display_name = re.sub(r',\s*[A-Z]{2}\s+US\s*$', '', name).strip()

                    def parse_dd(s):
                        """Parse degree-day value; return int or None."""
                        try:
                            v = float(s)
                            return int(round(v)) if v >= 0 else None
                        except (ValueError, TypeError):
                            return None

                    stations[sid] = {
                        "name":  display_name or name,
                        "state": state,
                        "lat":   lat,
                        "lon":   lon,
                        "hdd":   parse_dd(hdd_s),
                        "cdd":   parse_dd(cdd_s),
                    }
                    parsed += 1
                    break  # each CSV has exactly one data row

            except Exception:
                skipped += 1

    print(f"  Parsed {parsed:,} stations ({skipped} skipped)")
    hdd_ok = sum(1 for s in stations.values() if s["hdd"] is not None)
    cdd_ok = sum(1 for s in stations.values() if s["cdd"] is not None)
    print(f"  With HDD: {hdd_ok:,}  |  With CDD: {cdd_ok:,}")

    with open(NOAA_CACHE, "w") as f:
        json.dump(stations, f)
    print(f"  Cached to {NOAA_CACHE}")

    return stations

# ---------------------------------------------------------------------------
# STEP 3: EnergyPlus design temperatures
# ---------------------------------------------------------------------------
def parse_stat_file(stat_text):
    """
    Extract ASHRAE 99% heating dry-bulb and 1% cooling dry-bulb design
    temperatures from a climate.onebuilding.org .stat file.

    The .stat format uses tab-separated design condition tables:

      Heating row (col order: label, coldest_month, HDB_99.6%, HDB_99%, avg_range):
        \\t  Heating  \\t 1\\t-16.1\\t-14.6\\t  9.9

      Cooling row (col order: label, hottest_month, CDB_.4%, CDB_1%, CDB_2%, ...):
        \\t  Cooling  \\t 9\\t 34.1\\t 33.1\\t 32.1\\t...

    Values are in Celsius — convert to °F.
    Returns (heat_99_f, cool_1_f) or (None, None) if not found.
    """
    heat_f = None
    cool_f = None

    for line in stat_text.splitlines():
        stripped = line.strip()

        # Heating row: tab-delimited, "Heating" in first field
        if stripped.startswith("Heating") and "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
            # parts[0]="Heating", parts[1]=month, parts[2]=HDB99.6%, parts[3]=HDB99%
            if len(parts) >= 4:
                try:
                    heat_c = float(parts[3])   # HDB 99% column
                    heat_f = round(heat_c * 9 / 5 + 32, 1)
                except (ValueError, IndexError):
                    pass

        # Cooling row: "Cooling" in first field
        elif stripped.startswith("Cooling") and "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
            # parts[0]="Cooling", parts[1]=month, parts[2]=CDB.4%, parts[3]=CDB1%
            if len(parts) >= 4:
                try:
                    cool_c = float(parts[3])   # CDB 1% column
                    cool_f = round(cool_c * 9 / 5 + 32, 1)
                except (ValueError, IndexError):
                    pass

    return heat_f, cool_f

def parse_stat_latlon(stat_text):
    """
    Extract lat/lon from .stat file header. Returns (lat, lon) or (None, None).

    The format is: {N 38° 52.98'} {W 90° 3.00'}
    Encoded in the file as: {N 38? 52.98'} {W 90? 3.00'}  (degree sign may be garbled)
    """
    # Match patterns like {N 38° 52.98'} {W 90° 3.00'} where ° may be any non-digit
    coord_match = re.search(
        r'\{([NS])\s+(\d+)[^\d]+(\d+\.?\d*)[\'`]?\}.*?\{([EW])\s+(\d+)[^\d]+(\d+\.?\d*)',
        stat_text
    )
    if coord_match:
        try:
            lat_hem = coord_match.group(1)
            lat_deg = float(coord_match.group(2))
            lat_min = float(coord_match.group(3))
            lon_hem = coord_match.group(4)
            lon_deg = float(coord_match.group(5))
            lon_min = float(coord_match.group(6))

            lat = lat_deg + lat_min / 60.0
            lon = lon_deg + lon_min / 60.0
            if lat_hem == 'S': lat = -lat
            if lon_hem == 'W': lon = -lon
            return round(lat, 4), round(lon, 4)
        except (ValueError, TypeError):
            pass

    # Fallback: decimal degrees  e.g. "Latitude:  41.9800"
    lat_m = re.search(r'Latitude[:\s]+([-\d.]+)\s*([NS])?', stat_text, re.IGNORECASE)
    lon_m = re.search(r'Longitude[:\s]+([-\d.]+)\s*([EW])?', stat_text, re.IGNORECASE)
    if lat_m and lon_m:
        try:
            lat = float(lat_m.group(1))
            lon = float(lon_m.group(1))
            if lat_m.group(2) and lat_m.group(2).upper() == 'S': lat = -lat
            if lon_m.group(2) and lon_m.group(2).upper() == 'W': lon = -lon
            return round(lat, 4), round(lon, 4)
        except (ValueError, TypeError):
            pass

    return None, None

def fetch_energyplus_design_temps():
    """
    Scrape EnergyPlus weather file index for all US states, download each
    .zip file, extract the .stat file, parse design temperatures.

    Returns list of dicts:
        [{lat, lon, design_heat_99, design_cool_1, ep_name}, ...]

    Results are cached to energyplus_design_temps.json.
    """
    if os.path.exists(EP_CACHE):
        print(f"Loading EnergyPlus design temps from cache ({EP_CACHE})...")
        with open(EP_CACHE) as f:
            cached = json.load(f)
        print(f"  {len(cached):,} stations loaded from cache")
        return cached

    print("Fetching EnergyPlus state index...")
    index_html = fetch_text(EP_BASE + "/index.html")

    # hrefs look like "AK_Alaska/index.html" — strip /index.html to get dir name
    raw_hrefs = re.findall(r'href="([A-Z]{2}_[^"]+)"', index_html)
    state_dirs = sorted(set(
        h.replace("/index.html", "").rstrip("/")
        for h in raw_hrefs
        if re.match(r'[A-Z]{2}_', h)
    ))
    print(f"  Found {len(state_dirs)} state directories")

    all_design_temps = []
    total_zips = 0
    total_parsed = 0
    total_failed = 0

    for state_dir in state_dirs:
        state_code = state_dir.split("_")[0]          # "AK_Alaska" → "AK"
        state_url = f"{EP_BASE}/{state_dir}/"         # trailing slash = directory listing
        try:
            state_html = fetch_text(state_url, timeout=30)
        except Exception as e:
            print(f"  Skipping {state_dir}: {e}")
            continue

        # Find all .zip file links
        all_zips = re.findall(r'href="([^"]+\.zip)"', state_html, re.IGNORECASE)
        if not all_zips:
            continue

        # For each unique location (station ID), keep only the best vintage:
        # prefer TMYx.2009-2023 > TMYx.2007-2021 > TMYx.2004-2018 > TMYx (bare) > TMY3
        def vintage_rank(name):
            if "TMYx.2009-2023" in name: return 5
            if "TMYx.2007-2021" in name: return 4
            if "TMYx.2004-2018" in name: return 3
            if "TMYx"           in name: return 2
            if "TMY3"           in name: return 1
            return 0

        # Group by station ID (chars before first _TMY)
        from collections import defaultdict
        by_station = defaultdict(list)
        for z in all_zips:
            key = re.sub(r'_TMY.*', '', z)
            by_station[key].append(z)

        zip_links = [
            max(zips, key=vintage_rank)
            for zips in by_station.values()
        ]

        print(f"  {state_code}: {len(zip_links)} locations ({len(all_zips)} total zips)")
        total_zips += len(zip_links)

        for zip_name in zip_links:
            zip_url = f"{state_url}{zip_name}"
            try:
                time.sleep(REQUEST_DELAY)
                zip_bytes = fetch_bytes(zip_url, timeout=30)
                with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
                    # Find the .stat file inside the zip
                    stat_names = [n for n in zf.namelist() if n.endswith('.stat')]
                    if not stat_names:
                        continue
                    stat_text = zf.read(stat_names[0]).decode('utf-8', errors='replace')

                heat_f, cool_f = parse_stat_file(stat_text)
                lat, lon = parse_stat_latlon(stat_text)

                if lat is None or lon is None:
                    total_failed += 1
                    continue

                all_design_temps.append({
                    "lat":            lat,
                    "lon":            lon,
                    "design_heat_99": heat_f,
                    "design_cool_1":  cool_f,
                    "ep_name":        zip_name,
                })
                total_parsed += 1

            except Exception as e:
                total_failed += 1
                # Uncomment for verbose debugging:
                # print(f"    Failed {zip_name}: {e}")

        print(f"    {state_code} done — running total: {total_parsed} parsed, {total_failed} failed")

    print(f"\nEnergyPlus totals: {total_zips} zips, {total_parsed} parsed, {total_failed} failed")

    # Cache results
    with open(EP_CACHE, "w") as f:
        json.dump(all_design_temps, f, indent=2)
    print(f"Cached to {EP_CACHE}")

    return all_design_temps

# ---------------------------------------------------------------------------
# STEP 4: Spatially match EnergyPlus → NOAA stations
# ---------------------------------------------------------------------------
def match_energyplus_to_noaa(ep_list, stations):
    """
    For each EnergyPlus station, find the nearest NOAA station within
    DESIGN_MATCH_KM km (using EPSG:5070 projected coordinates).
    Attaches design_heat_99 and design_cool_1 to the matched NOAA station.

    Modifies `stations` dict in place.
    Returns count of matches made.
    """
    if not ep_list:
        print("No EnergyPlus data to match.")
        return 0

    print(f"\nMatching {len(ep_list)} EnergyPlus stations → NOAA stations...")

    # Build GeoDataFrames in WGS84, then reproject to EPSG:5070
    ep_gdf = gpd.GeoDataFrame(
        ep_list,
        geometry=[Point(d["lon"], d["lat"]) for d in ep_list],
        crs="EPSG:4326"
    ).to_crs("EPSG:5070")

    valid_sids = [sid for sid, s in stations.items()
                  if s.get("lat") is not None and s.get("lon") is not None]
    noaa_points = [Point(stations[sid]["lon"], stations[sid]["lat"]) for sid in valid_sids]
    noaa_gdf = gpd.GeoDataFrame(
        {"sid": valid_sids},
        geometry=noaa_points,
        crs="EPSG:4326"
    ).to_crs("EPSG:5070")

    noaa_coords = np.array([[p.x, p.y] for p in noaa_gdf.geometry])
    tree = KDTree(noaa_coords)

    ep_coords = np.array([[p.x, p.y] for p in ep_gdf.geometry])
    distances_m, indices = tree.query(ep_coords, k=1)

    threshold_m = DESIGN_MATCH_KM * 1000
    matched = 0

    for ep_i, (dist_m, noaa_i) in enumerate(zip(distances_m, indices)):
        if dist_m > threshold_m:
            continue  # too far — no match
        sid = valid_sids[noaa_i]
        ep  = ep_list[ep_i]

        # Only overwrite if not already set (first match wins; closer match preferred
        # since we iterate in arbitrary order — acceptable for this resolution)
        if "design_heat_99" not in stations[sid] or stations[sid]["design_heat_99"] is None:
            stations[sid]["design_heat_99"] = ep["design_heat_99"]
        if "design_cool_1" not in stations[sid] or stations[sid]["design_cool_1"] is None:
            stations[sid]["design_cool_1"] = ep["design_cool_1"]
        matched += 1

    print(f"  Matched {matched} EnergyPlus stations to NOAA stations "
          f"(within {DESIGN_MATCH_KM:.0f} km)")
    return matched

# ---------------------------------------------------------------------------
# STEP 5: Build and write output GeoJSON
# ---------------------------------------------------------------------------
def build_geojson(stations):
    """
    Merge station metadata, HDD, CDD, and design temps into a GeoJSON
    FeatureCollection of Point features.
    stations dict values have keys: name, state, lat, lon, hdd, cdd,
    and optionally design_heat_99, design_cool_1 (added by match_energyplus_to_noaa).
    """
    features = []
    hdd_count  = 0
    cdd_count  = 0
    heat_count = 0
    cool_count = 0
    skipped    = 0

    for sid, info in stations.items():
        lat = info.get("lat")
        lon = info.get("lon")
        if lat is None or lon is None:
            skipped += 1
            continue

        hdd = info.get("hdd")
        cdd = info.get("cdd")
        dh  = info.get("design_heat_99")
        dc  = info.get("design_cool_1")

        if hdd is not None: hdd_count  += 1
        if cdd is not None: cdd_count  += 1
        if dh  is not None: heat_count += 1
        if dc  is not None: cool_count += 1

        # Determine source label
        source_parts = []
        if hdd is not None or cdd is not None:
            source_parts.append("NOAA Normals 1991–2020")
        if dh is not None or dc is not None:
            source_parts.append("EnergyPlus TMYx")
        source = " / ".join(source_parts) if source_parts else "NOAA Normals 1991–2020"

        feature = {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [lon, lat]
            },
            "properties": {
                "STATION_ID":      sid,
                "NAME":            info.get("name", ""),
                "STATE":           info.get("state", ""),
                "LAT":             lat,
                "LON":             lon,
                "HDD65":           hdd,
                "CDD65":           cdd,
                "DESIGN_HEAT_99":  dh,
                "DESIGN_COOL_1":   dc,
                "SOURCE":          source,
            }
        }
        features.append(feature)

    print(f"\nOutput summary:")
    print(f"  Total stations: {len(features):,}  ({skipped} skipped — no coordinates)")
    print(f"  With HDD:             {hdd_count:,}")
    print(f"  With CDD:             {cdd_count:,}")
    print(f"  With heat design temp:{heat_count:,}")
    print(f"  With cool design temp:{cool_count:,}")

    return {
        "type": "FeatureCollection",
        "features": features
    }

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("=" * 60)
    print("3_fetch_climate_normals.py")
    print("NOAA Climate Normals 1991-2020 + EnergyPlus Design Temps")
    print("=" * 60)

    # Step 1: Download NOAA normals tar.gz → station metadata + HDD/CDD
    # (cached to noaa_normals_cache.json after first run)
    stations = load_noaa_normals()

    # Step 2: EnergyPlus design temperatures (cached after first run)
    ep_list = fetch_energyplus_design_temps()

    # Step 3: Match EnergyPlus → NOAA stations, attach design temps
    match_energyplus_to_noaa(ep_list, stations)

    # Step 4: Build and write output
    geojson = build_geojson(stations)

    out_path = "../data/processed/climate_stations.geojson"
    with open(out_path, "w") as f:
        json.dump(geojson, f)

    print(f"\nWrote {out_path} ({os.path.getsize(out_path) / 1e6:.1f} MB)")
    print("\nSpot-check: Chicago O'Hare — expected HDD ~6,500, CDD ~830")
    ohare = next(
        (p for p in (f["properties"] for f in geojson["features"])
         if "OHARE" in p.get("NAME", "").upper() or "O HARE" in p.get("NAME", "").upper()),
        None
    )
    if ohare:
        print(f"  {ohare['NAME']}, {ohare['STATE']}")
        print(f"  HDD={ohare['HDD65']}, CDD={ohare['CDD65']}, "
              f"HeatDesign={ohare['DESIGN_HEAT_99']}, CoolDesign={ohare['DESIGN_COOL_1']}")
    else:
        print("  (not found — station may be named differently, check output)")

    print("\nDone. Run 4_join_climate.py next.")

if __name__ == "__main__":
    main()
