#!/usr/bin/env python3
"""Build poly_map.json from name_map.json — RUN THIS WHENEVER name_map.json CHANGES.

poly_map.json is what the map fetches at runtime to decide a polygon's identity.
Key   "<geo_NAME>|<state>"   — a territory polygon already present in the tileset
Value {"e": eia_id, "p": phmsa_key}

Only polygons that name_map.json actually overrides are written, so this file can
only add links or correct specific reviewed ones — it can never silently repoint a
polygon we did not look at. Everything else keeps resolving from the ids baked
into the vector tiles.

Ambiguity guard: a few territory names host genuinely different utilities
(NATIONAL GRID|NY covers Brooklyn Union, Niagara Mohawk and KeySpan LI). An
override whose key matches more than one distinct polygon identity is refused
rather than collapsed.

MANUAL_LINKS / SUPPRESS below outrank name_map. They exist because name_map's
territory_match entries are automatic place-token guesses, and for a handful of
polygons that guess is wrong in a way only research settles. Running this script
used to silently overwrite them; the drift check at the bottom now makes any
unexplained change to poly_map.json a hard failure instead.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.join(HERE, "..")   # the folder root; data sits in its subfolders

# Researched successions that beat name_map's place-token guess. Each replaces a
# territory_match entry that pointed at the pre-merger operator, or at a same-named
# operator in the wrong state.
MANUAL_LINKS = {
    # Fairbanks Natural Gas was absorbed by Interior Gas Utility; name_map still
    # points at Fairbanks' own retired operator id (99128_AK).
    "FAIRBANKS NATURAL GAS|AK":     {"p": "39257_AK", "e": "17695268AK"},
    # Orwell's Ohio system: name_map matches the PA division's sibling record.
    "ORWELL NATURAL GAS|OH":        {"p": "13635_OH", "e": "17695242OH"},
    # United Cities Gas' Kansas system became Atmos Kansas.
    "UNITED CITIES GAS COMPANY|KS": {"p": "6720_KS",  "e": "17641129KS"},
}

# Polygons that must NOT be given an identity, with the reason. Granting one makes
# overrideVisibilityFilter re-admit a geo_nomatch polygon, so it paints.
SUPPRESS = {
    # 99.4% coincident with COLORADO NATURAL GAS and holds data only for 1997-2000,
    # so at the current map year its near-white no-data fill washed CNG out at 0.72
    # opacity. Not CNG's predecessor: the two overlap 1998-2000 and CNG is under half
    # its size in 2001, so the three years are dropped rather than misattributed.
    "CITIZENS UTIL CO|CO": "coincident with COLORADO NATURAL GAS; data ends 2000",
}

tiled = json.load(open(os.path.join(HERE, "..", "intermediate", "eia176_phmsa_for_mapping.geojson")))
nm = json.load(open(os.path.join(HERE, "..", "inputs", "name_map.json")))


def pkey(p):
    oid = p.get("phmsa_OPERATOR_ID")
    stop = p.get("geo_phmsa_STOP") or p.get("geo_LOCATION") or p.get("STATE")
    return f"{int(oid)}_{stop}" if oid is not None else None


poly = {}
for f in tiled["features"]:
    p = f["properties"]
    st = p.get("geo_LOCATION") or p.get("STATE")
    poly.setdefault(f"{p.get('geo_NAME')}|{st}", []).append((p.get("ID"), pkey(p)))

ambiguous = {k for k, v in poly.items() if len(set(v)) > 1}

out, applied, refused, missing = {}, [], [], []
for e in nm["entries"]:
    if not e.get("territory"):
        continue
    key = f"{e['territory']}|{e['state']}"
    if key not in poly:
        missing.append(key); continue
    if key in ambiguous:
        # Several polygons share this territory name (EAST OHIO GAS CO/DOMINION covers
        # both Dominion East Ohio and Ohio Gas Co). An entry that names its phmsa_key
        # can still be applied, under a longer key the map tries first.
        want = e.get("phmsa_key")
        cands = [t for t in set(poly[key]) if want and t[1] == want]
        if len(cands) != 1:
            refused.append(key); continue
        baked_eia, baked_ph = cands[0]
        key = f"{key}|{want}"
        out[key] = {"p": want}
        if e.get("eia_id"):
            out[key]["e"] = e["eia_id"]
        applied.append((key, baked_eia, e.get("eia_id")))
        continue
    baked_eia, baked_ph = list(set(poly[key]))[0]
    rec = {}
    if e.get("eia_id"):
        rec["e"] = e["eia_id"]
    ph = e.get("phmsa_key") or baked_ph
    if ph:
        rec["p"] = ph
    if not rec:
        missing.append(key); continue
    out[key] = rec
    applied.append((key, baked_eia, e.get("eia_id")))

OUT_PATH = os.path.join(HERE, "..", "final", "poly_map.json")

# Manual layer last, so it wins over whatever name_map produced above.
suppressed = [k for k in SUPPRESS if k in out]
for k in suppressed:
    del out[k]
overrode = {k: out.get(k) for k in MANUAL_LINKS if k in out and out[k] != MANUAL_LINKS[k]}
out.update(MANUAL_LINKS)

# Drift check: anything this run would remove or change that MANUAL_LINKS/SUPPRESS
# does not account for is a bug in the inputs, not an improvement. Refuse to write.
prev = {}
if os.path.exists(OUT_PATH):
    prev = json.load(open(OUT_PATH))
explained = set(MANUAL_LINKS) | set(SUPPRESS)
lost    = [k for k in prev if k not in out and k not in explained]
changed = [k for k in prev if k in out and prev[k] != out[k] and k not in explained]
if (lost or changed) and "--allow-drift" not in sys.argv:
    print(f"REFUSING TO WRITE {OUT_PATH}")
    print(f"  {len(lost)} entr(ies) would be LOST, {len(changed)} CHANGED, unexplained by")
    print( "  MANUAL_LINKS/SUPPRESS. Each may encode research that is not in name_map.json.")
    for k in (lost + changed)[:10]:
        print(f"    {k}: {prev[k]}  ->  {out.get(k, 'REMOVED')}")
    print("  Add them to MANUAL_LINKS, or re-run with --allow-drift if the loss is intended.")
    sys.exit(1)

with open(OUT_PATH, "w") as f:
    json.dump(out, f, indent=1, sort_keys=True)

print(f"manual links pinned       : {len(MANUAL_LINKS)}"
      + (f" (overrode name_map on {sorted(overrode)})" if overrode else ""))
print(f"suppressed polygons       : {len(suppressed)} {suppressed}")
added = [k for k in out if k not in prev]
if prev and added:
    print(f"  NEW since last run      : {len(added)} {added[:5]}")

new = [a for a in applied if not a[1]]
fixed = [a for a in applied if a[1] and a[1] != a[2]]
print(f"polygons in tileset       : {len(tiled['features'])}")
print(f"ambiguous territory names : {len(ambiguous)} (overrides refused on these)")
print(f"overrides applied         : {len(applied)}")
print(f"  new EIA link            : {len(new)}")
print(f"  corrected a wrong link  : {len(fixed)} -> {[(a[1], a[2]) for a in fixed]}")
if refused:
    print(f"  REFUSED (ambiguous)     : {refused}")
if missing:
    print(f"  no such polygon         : {len(missing)} {missing[:5]}")
print(f"\nwrote {os.path.join(HERE, "..", "final", "poly_map.json")}")
print("Remember to copy poly_map.json into the deployment repo's docs/ and push.")
