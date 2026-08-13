"""
s03_build_eia176_phmsa_for_mapping.py

Post-processes eia176_geojson_merged.geojson to produce
eia176_phmsa_for_mapping.geojson, which:

  1. Drops all features without geometry (EIA-only rows).
  2. Adds the full set of phmsa_* columns from
     gas_territories_phmsa_2024.geojson, joined on
     (phmsa_OPERATOR_NAME, phmsa_STOP).

The join is one-to-one at the operator level: all territory polygons for
a given PHMSA operator carry identical phmsa_* values (the operator's
aggregate totals), so we take the first matching row per operator key.

Run from any directory:
    python3 processed/s03_build_eia176_phmsa_for_mapping.py
"""

import os, json

HERE = os.path.dirname(os.path.abspath(__file__))

MERGED   = os.path.join(HERE, "..", "intermediate", "eia176_geojson_merged.geojson")
SOURCE   = os.path.join(HERE, "..", "intermediate", "gas_territories_phmsa_2024.geojson")
OUT = os.path.join(HERE, "..", "intermediate", "eia176_phmsa_for_mapping.geojson")

# ── 1. Load source PHMSA GeoJSON ──────────────────────────────────────────────
print("Loading gas_territories_phmsa_2024.geojson...")
with open(SOURCE) as f:
    src = json.load(f)

# Build lookup: (phmsa_OPERATOR_NAME, phmsa_STOP) → all phmsa_* properties
# Keep first occurrence per key (values are identical across duplicate territory rows).
phmsa_lookup = {}
phmsa_cols = set()
for feat in src["features"]:
    p = feat["properties"]
    name = p.get("phmsa_OPERATOR_NAME")
    stop = p.get("phmsa_STOP")
    if not name or not stop:
        continue
    key = (name, str(stop).strip())
    if key not in phmsa_lookup:
        phmsa_props = {k: v for k, v in p.items() if k.startswith("phmsa_")}
        phmsa_lookup[key] = phmsa_props
        phmsa_cols.update(phmsa_props.keys())

print(f"  {len(phmsa_lookup)} unique (phmsa_OPERATOR_NAME, phmsa_STOP) entries")
print(f"  {len(phmsa_cols)} phmsa_* columns available to join")

# ── 2. Load merged GeoJSON ────────────────────────────────────────────────────
print("Loading eia176_geojson_merged.geojson...")
with open(MERGED) as f:
    merged = json.load(f)

total = len(merged["features"])
no_geom = sum(1 for f in merged["features"] if not f["geometry"])
print(f"  {total} features total, {no_geom} without geometry (will be dropped)")

# ── 3. Build output features ──────────────────────────────────────────────────
out_features = []
joined = 0
unjoined = 0

for feat in merged["features"]:
    if not feat["geometry"]:
        continue  # drop geometry-less rows

    props = dict(feat["properties"])
    phmsa_name = props.get("phmsa_OPERATOR_NAME")
    phmsa_stop = props.get("geo_phmsa_STOP") or props.get("phmsa_STOP")

    # Look up full PHMSA data and merge, skipping keys already present
    extra = {}
    if phmsa_name and phmsa_stop:
        key = (phmsa_name, str(phmsa_stop).strip())
        row = phmsa_lookup.get(key, {})
        for k, v in row.items():
            if k not in props:  # don't overwrite existing phmsa_ cols
                extra[k] = v
        if row:
            joined += 1
        else:
            unjoined += 1
    else:
        unjoined += 1

    props.update(extra)
    out_features.append({
        "type": "Feature",
        "geometry": feat["geometry"],
        "properties": props,
    })

# ── 4. Write output ───────────────────────────────────────────────────────────
with open(OUT, "w") as f:
    json.dump({"type": "FeatureCollection", "features": out_features}, f)

print(f"\nSaved → {OUT}")
print(f"  Features written:          {len(out_features)}")
print(f"  With full PHMSA data:      {joined}")
print(f"  Without PHMSA data (geo/eia-only): {unjoined}")
