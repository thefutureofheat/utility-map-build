"""
Download HIFLD Electric and Gas service territory layers to local GeoJSON files.
Handles ArcGIS pagination automatically — will fetch all features regardless of
how many pages the server requires.

Usage:
    pip install requests
    python download_layers.py

Output:
    electric_territories.geojson
    gas_territories.geojson
"""

import json
import time
import sys

try:
    import requests
except ImportError:
    print("Installing requests...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "requests"])
    import requests

LAYERS = [
    {
        "name": "Electric Territories",
        "url": "https://services3.arcgis.com/OYP7N6mAJJCyH6hd/arcgis/rest/services/Electric_Retail_Service_Territories_HIFLD/FeatureServer/0",
        "fields": "NAME,STATE,TYPE",
        "output": "electric_territories.geojson",
    },
    {
        "name": "Gas Territories",
        "url": "https://www.arcgis.com/sharing/rest/content/items/4f2d2e011dc54e1a9b6158c320216d6e/featureService",
        # Fallback URL also tried below
        "fields": "NAME,STATE,TYPE",
        "output": "gas_territories.geojson",
    },
]

# ArcGIS FeatureServer URLs to try for gas territories (in order)
GAS_URLS = [
    "https://services3.arcgis.com/OYP7N6mAJJCyH6hd/arcgis/rest/services/Natural_Gas_Service_Territories_HIFLD/FeatureServer/0",
    "https://maps.nccs.nasa.gov/mapping/rest/services/hifld_open/energy/FeatureServer/29",
]

ELEC_URLS = [
    "https://services3.arcgis.com/OYP7N6mAJJCyH6hd/arcgis/rest/services/Electric_Retail_Service_Territories_HIFLD/FeatureServer/0",
    "https://maps.nccs.nasa.gov/mapping/rest/services/hifld_open/energy/FeatureServer/26",
]


def find_working_url(urls, label):
    """Try each URL and return the first that responds."""
    for url in urls:
        try:
            print(f"  Trying {url} ...")
            r = requests.get(
                f"{url}/query",
                params={"where": "1=1", "returnCountOnly": "true", "f": "json"},
                timeout=20,
            )
            data = r.json()
            if "count" in data:
                print(f"  ✓ Found {data['count']} features")
                return url, data["count"]
        except Exception as e:
            print(f"  ✗ Failed: {e}")
    raise RuntimeError(f"Could not reach any URL for {label}")


def get_max_record_count(base_url):
    """Query the service info to find the server's max record count."""
    try:
        r = requests.get(f"{base_url}?f=json", timeout=20)
        info = r.json()
        return info.get("maxRecordCount", 1000)
    except Exception:
        return 1000


def download_layer(base_url, fields, output_file, label, total):
    """Paginate through all features and write a GeoJSON FeatureCollection."""
    page_size = min(get_max_record_count(base_url), 1000)
    print(f"  Page size: {page_size}")

    all_features = []
    offset = 0

    while True:
        params = {
            "where": "1=1",
            "outFields": fields,
            "outSR": "4326",
            "f": "geojson",
            "resultOffset": offset,
            "resultRecordCount": page_size,
            "orderByFields": "OBJECTID",
        }

        for attempt in range(3):
            try:
                r = requests.get(f"{base_url}/query", params=params, timeout=60)
                data = r.json()
                break
            except Exception as e:
                if attempt == 2:
                    raise
                print(f"  Retry {attempt+1}/3 after error: {e}")
                time.sleep(3)

        features = data.get("features", [])
        if not features:
            break

        all_features.extend(features)
        offset += len(features)

        pct = int(offset / total * 100) if total else 0
        print(f"  Downloaded {offset}/{total} features ({pct}%)", end="\r")

        # Some servers signal "no more pages" via exceededTransferLimit
        if not data.get("exceededTransferLimit", False) and len(features) < page_size:
            break

    print(f"\n  Done — {len(all_features)} features total")

    geojson = {
        "type": "FeatureCollection",
        "features": all_features,
    }

    with open(output_file, "w") as f:
        json.dump(geojson, f)

    size_mb = len(json.dumps(geojson)) / 1_000_000
    print(f"  Saved to {output_file} ({size_mb:.1f} MB)")
    return output_file


def main():
    print("=" * 50)
    print("HIFLD Energy Territory Downloader")
    print("=" * 50)

    jobs = [
        ("Electric Territories", ELEC_URLS, "NAME,STATE,TYPE", "electric_territories.geojson"),
        ("Gas Territories",      GAS_URLS,  "NAME,STATE,TYPE", "gas_territories.geojson"),
    ]

    for label, urls, fields, outfile in jobs:
        print(f"\n[{label}]")
        try:
            url, total = find_working_url(urls, label)
            download_layer(url, fields, outfile, label, total)
        except Exception as e:
            print(f"  ERROR: {e}")
            print(f"  Skipping {label}")

    print("\n✓ Complete. Place the .geojson files next to map-starter.html")


if __name__ == "__main__":
    main()
