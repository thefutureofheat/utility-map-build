#!/usr/bin/env python3
"""Rebuild utilities.pmtiles, giving every polygon a stable feature id.

Why this exists
---------------
MapLibre's feature-state (the hover and pinned outlines) needs a feature id, and ids come
from `promoteId`, which lifts a property into the id slot. The tileset promoted "ID", the
EIA filer id — so every territory matched to a filer got an id and every territory linked
later through poly_map.json got none. Those polygons could not be outlined at all, which
is what the separate `utilities-highlight` layer was working around: it re-implemented the
outline with setFilter because feature-state was unavailable.

Baking an id for every feature removes the need for that layer.

The ids are PREFIXED so a data-derived id can never be confused with one we invented:

    eia:17671662TX      the polygon is matched to an EIA filer
    geo:WARNER ROBINS GAS SYSTEM|GA    no filer in the tiles; identity is the territory

Grouping is deliberately unchanged. Several polygons can share one EIA id (Atmos Texas has
two), and they highlighted together before because they shared a promoted id; they still
do. The geo: form keys on territory and state, exactly what setHighlight's filter matched
on, so those polygons behave the same way they did through the workaround.

Tippecanoe flags
----------------
Taken verbatim from the existing tileset's own `generator_options` metadata rather than
guessed, so a rebuild cannot silently change generalisation or zoom range. Read them back
any time with:  pmtiles show utilities.pmtiles

Usage:  python3 s04_build_tiles.py [--keep-temp]
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC  = os.path.join(HERE, "..", "intermediate", "eia176_phmsa_for_mapping.geojson")
TMP  = os.path.join(HERE, "..", "intermediate", "_tiles_input.geojson")
OUT  = os.path.join(HERE, "..", "intermediate", "utilities.pmtiles")

# verbatim from the shipped tileset's generator_options
TIPPE = ["tippecanoe", f"--output={OUT}", "--force", "--layer=utilities",
         "--minimum-zoom=2", "--maximum-zoom=12",
         "--coalesce-densest-as-needed", "--extend-zooms-if-still-dropping",
         "--no-tile-size-limit", "--quiet"]


def fid(props):
    """Stable id for one feature: eia: when a filer is baked in, geo: otherwise."""
    if props.get("ID"):
        return f"eia:{props['ID']}"
    name = props.get("geo_NAME")
    if not name:
        return None                     # nothing stable to key on; leave it id-less
    state = props.get("geo_LOCATION") or props.get("STATE") or props.get("phmsa_STOP") or ""
    return f"geo:{name}|{state}"


def main():
    print(f"Reading {os.path.basename(SRC)} ...")
    gj = json.load(open(SRC))
    feats = gj["features"]
    n_eia = n_geo = n_none = 0
    for f in feats:
        p = f.setdefault("properties", {})
        v = fid(p)
        if v is None:
            n_none += 1
            continue
        p["FID"] = v
        if v.startswith("eia:"):
            n_eia += 1
        else:
            n_geo += 1
    uniq = len({f["properties"].get("FID") for f in feats if f["properties"].get("FID")})
    print(f"  {len(feats):,} features: {n_eia:,} eia: ids, {n_geo:,} geo: ids, "
          f"{n_none:,} left without one")
    print(f"  {uniq:,} distinct ids (fewer than the feature count is expected — polygons "
          f"sharing a utility share an id, as they did before)")

    with open(TMP, "w") as fh:
        json.dump(gj, fh)
    print(f"  wrote {os.path.basename(TMP)} ({os.path.getsize(TMP)/1e6:.0f} MB)")

    print("\nRunning tippecanoe (flags copied from the shipped tileset) ...")
    r = subprocess.run(TIPPE + [TMP])
    if r.returncode != 0:
        sys.exit(f"tippecanoe failed with {r.returncode}")
    print(f"\nWrote {OUT} ({os.path.getsize(OUT)/1e6:.0f} MB)")
    if "--keep-temp" not in sys.argv:
        os.remove(TMP)

    print("\nThe map must be served the NEW tileset for this to take effect: upload\n"
          f"  {OUT}\n"
          "to the R2 bucket behind TILES_BASE, replacing utilities.pmtiles.")


# Guarded so fid() can be imported. s10_build_state_download.py needs the FID baked here, and
# recomputing it there would let the download's FID drift from the tileset's.
if __name__ == "__main__":
    main()
