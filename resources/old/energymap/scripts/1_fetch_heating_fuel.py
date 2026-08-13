"""
Pull ACS 5-year estimates for house heating fuel (Table B25040) for all US counties
and save as a standalone heating_fuel.json file keyed by 5-digit FIPS code.

Run this ONCE (or whenever you want to refresh the ACS data).
join_utilities.py will automatically read heating_fuel.json and merge it in.

Output: heating_fuel.json

Usage:
    python3 fetch_heating_fuel.py YOUR_CENSUS_API_KEY
    python3 fetch_heating_fuel.py NO_KEY   # works without a key, subject to rate limits

Get a free API key at: https://api.census.gov/data/key_signup.html
"""

import sys
import json

try:
    import requests
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "requests"])
    import requests

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────

if len(sys.argv) < 2:
    print("Usage: python3 fetch_heating_fuel.py YOUR_CENSUS_API_KEY")
    print("       python3 fetch_heating_fuel.py NO_KEY")
    sys.exit(1)

API_KEY  = sys.argv[1] if sys.argv[1] != "NO_KEY" else None
ACS_YEAR = 2022   # 2022 5-year ACS; change to 2023 once your key activates

VARIABLES = [f"B25040_{str(i).zfill(3)}E" for i in range(1, 11)]

# ─────────────────────────────────────────────
# FETCH FROM CENSUS API
# ─────────────────────────────────────────────

print(f"Fetching ACS {ACS_YEAR} 5-year B25040 for all counties...")

url    = f"https://api.census.gov/data/{ACS_YEAR}/acs/acs5"
params = {
    "get": ",".join(["NAME"] + VARIABLES),
    "for": "county:*",
    "in":  "state:*",
}
if API_KEY:
    params["key"] = API_KEY

r = requests.get(url, params=params, timeout=60)
print(f"  HTTP status: {r.status_code}")

if r.status_code != 200 or not r.text.strip():
    print(f"Error: {r.status_code} — {r.text[:300]}")
    sys.exit(1)

if r.text.strip().startswith("<"):
    print("Error: API returned HTML instead of JSON. Check your API key.")
    print(r.text[:300])
    sys.exit(1)

data    = r.json()
headers = data[0]
rows    = data[1:]
print(f"  Received {len(rows):,} county records")

# ─────────────────────────────────────────────
# PARSE INTO DICT KEYED BY FIPS
# ─────────────────────────────────────────────

heating = {}

for row in rows:
    record = dict(zip(headers, row))
    fips   = record["state"] + record["county"]
    total  = int(record["B25040_001E"] or 0)
    if total <= 0:
        continue

    def pct(var):
        val = int(record.get(var) or 0)
        return round(val / total * 100, 1) if total > 0 else 0.0

    heating[fips] = {
        "total_housing_units": total,
        "pct_electricity":     pct("B25040_004E"),
        "pct_utility_gas":     pct("B25040_002E"),
        "pct_bottled_gas":     pct("B25040_003E"),
        "pct_any_gas":         round(pct("B25040_002E") + pct("B25040_003E"), 1),
        "pct_fuel_oil":        pct("B25040_005E"),
        "pct_coal":            pct("B25040_006E"),
        "pct_wood":            pct("B25040_007E"),
        "pct_solar":           pct("B25040_008E"),
        "pct_other_fuel":      pct("B25040_009E"),
        "pct_no_fuel":         pct("B25040_010E"),
    }

print(f"  Parsed {len(heating):,} counties with valid data")

# ─────────────────────────────────────────────
# SAVE
# ─────────────────────────────────────────────

with open("../data/cache/heating_fuel.json", "w") as f:
    json.dump(heating, f)

print(f"Saved ../data/cache/heating_fuel.json ({len(heating):,} counties)")
print("Now run: python3 2_join_utilities.py")
