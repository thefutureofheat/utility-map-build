"""
s01_merge_phmsa_geojson.py

Two-step pipeline:
  1. Add a LOCATION column to gas_territories.geojson indicating the US state
     each polygon is geographically located in (derived by centroid-in-state
     spatial join against the counties layer).
  2. Merge the resulting GeoJSON with the PHMSA 2024 annual gas distribution
     CSV on (LOCATION == STOP, NAME ~ OPERATOR_NAME), using fuzzy name
     matching at 85% similarity for names that don't match exactly.

Outputs, all written beside this script in the map build folder:
  gas_territories_with_location.geojson   -- step 1 result
  gas_territories_phmsa_2024.geojson      -- step 2 result, consumed by s03_build_eia176_phmsa_for_mapping.py
  fuzzy_matches_review.csv                -- fuzzy matches flagged for review

Fuzzy matches are scored 0-100. Matches below FUZZY_REVIEW_THRESHOLD are written
to fuzzy_matches_review.csv so you can inspect and correct them manually.

Dependencies: shapely, pandas, rapidfuzz
  pip install shapely pandas rapidfuzz
"""

import json
import os
import pandas as pd
from shapely.geometry import shape
from shapely.ops import unary_union
from rapidfuzz import process, fuzz

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
RES  = os.path.normpath(os.path.join(HERE, "../../../../resources"))

# Inputs are raw source data; outputs land HERE, in the map build. This script performs a
# cross-source merge — territory geometry joined to PHMSA attributes by state and fuzzy name
# match — so by the convention of resources/ it does not belong in a data folder. It used to
# live in "merging eia phmsa geojson/" and write into resources/energymap/data/, with a REPO
# path that resolved to analysis/resources/... and therefore did not exist: the script could
# not run, and the merge products in energymap/data were stale leftovers from an older layout.
GAS_GEOJSON      = os.path.join(RES, "utility_territories/raw/gas_territories.geojson")
COUNTIES_GEOJSON = os.path.join(RES, "utility_territories/raw/counties.geojson")
PHMSA_CSV        = os.path.join(RES, "phmsa_gd_annual/raw/"
                                     "annual_gas_distribution_2010_present/GD AR 2024.csv")

OUT_LOCATION      = os.path.join(HERE, "..", "intermediate", "gas_territories_with_location.geojson")
OUT_MERGED        = os.path.join(HERE, "..", "intermediate", "gas_territories_phmsa_2024.geojson")
OUT_FUZZY_REVIEW  = os.path.join(HERE, "..", "inputs", "fuzzy_matches_review.csv")
FUZZY_REVIEW_CSV  = OUT_FUZZY_REVIEW  # same file — written first run, read on subsequent runs
# Permanent ledger of rejected pairs — never overwritten, only appended.
# Ensures rejections survive across reruns even if the pair drops out of the fuzzy log.
REJECTIONS_LEDGER = os.path.join(HERE, "..", "inputs", "fuzzy_rejections_ledger.csv")

FUZZY_THRESHOLD        = 75   # minimum similarity score (0-100) to accept a name match
FUZZY_REVIEW_THRESHOLD = 95   # matches below this score are flagged for manual review

# ---------------------------------------------------------------------------
# Step 1: Add LOCATION column
# ---------------------------------------------------------------------------
print("=== Step 1: Adding LOCATION column ===")

print("  Loading counties...")
with open(COUNTIES_GEOJSON) as f:
    counties_gj = json.load(f)

# Dissolve county polygons into state polygons
state_geoms = {}
for feat in counties_gj["features"]:
    st = feat["properties"]["STUSPS"]
    geom = shape(feat["geometry"])
    state_geoms.setdefault(st, []).append(geom)

print("  Building state shapes (dissolving counties)...")
state_shapes = {st: unary_union(geoms) for st, geoms in state_geoms.items()}
print(f"  {len(state_shapes)} states built")

print("  Loading gas territories...")
with open(GAS_GEOJSON) as f:
    gas_gj = json.load(f)
print(f"  {len(gas_gj['features'])} features")

print("  Assigning LOCATION by centroid...")
n_fallback = 0
for feat in gas_gj["features"]:
    geom = shape(feat["geometry"])
    centroid = geom.centroid
    found = None
    for st, state_geom in state_shapes.items():
        if state_geom.contains(centroid):
            found = st
            break
    if found is None:
        # Centroid is slightly offshore or on a border — use nearest state
        min_dist = float("inf")
        for st, state_geom in state_shapes.items():
            d = state_geom.distance(centroid)
            if d < min_dist:
                min_dist = d
                found = st
        n_fallback += 1
    feat["properties"]["LOCATION"] = found

print(f"  {n_fallback} features used distance fallback")

with open(OUT_LOCATION, "w") as f:
    json.dump(gas_gj, f)
print(f"  Saved: {OUT_LOCATION}")

# ---------------------------------------------------------------------------
# Step 2: Merge with PHMSA 2024 CSV
# ---------------------------------------------------------------------------
print("\n=== Step 2: Merging with PHMSA 2024 data ===")

print("  Loading PHMSA CSV...")
phmsa = pd.read_csv(PHMSA_CSV, encoding="latin-1")
print(f"  {len(phmsa)} rows before cleaning")

# Drop rows that are entirely empty (empty OPERATOR_NAME and STOP)
phmsa = phmsa[phmsa["OPERATOR_NAME"].notna() & (phmsa["OPERATOR_NAME"].str.strip() != "")]
phmsa = phmsa[phmsa["STOP"].notna() & (phmsa["STOP"].str.strip() != "")]
print(f"  {len(phmsa)} rows after dropping empty rows, {phmsa['STOP'].nunique()} states")

# Build lookup: (state, operator_name) -> list of phmsa rows
phmsa_by_state = {}
for _, row in phmsa.iterrows():
    st = row["STOP"]
    phmsa_by_state.setdefault(st, []).append(row)

def normalize(name):
    """Uppercase and strip for comparison."""
    return str(name).upper().strip() if pd.notna(name) else ""

# ---------------------------------------------------------------------------
# Manual matches: explicit (phmsa_name, phmsa_stop) → (geo_name, geo_location)
# overrides for corporate name changes and acquisitions that fuzzy matching
# cannot catch due to completely different names.
# ---------------------------------------------------------------------------
MANUAL_MATCHES = [
    # (phmsa_OPERATOR_NAME exact,  phmsa_STOP, geojson_NAME exact,                           geo_LOCATION)
    # User-confirmed
    ("NORTHERN ILLINOIS GAS CO",                                "IL", "NICOR GAS COMPANY",                                     "IL"),
    ("BOSTON GAS CO",                                           "MA", "NATIONAL GRID",                                         "MA"),
    # Enbridge acquisitions (Questar/Dominion/PSNC)
    ("ENBRIDGE GAS UTAH/ WYOMING/IDAHO",                        "UT", "QUESTAR GAS CO",                                        "UT"),
    ("ENBRIDGE GAS UTAH/ WYOMING/IDAHO",                        "UT", "QUESTAR GAS CO",                                        "WY"),
    ("ENBRIDGE GAS UTAH/ WYOMING/IDAHO",                        "UT", "QUESTAR GAS CO",                                        "ID"),
    ("ENBRIDGE GAS OHIO",                                       "OH", "EAST OHIO GAS CO/DOMINION",                             "OH"),
    ("ENBRIDGE GAS NORTH CAROLINA",                             "NC", "PUBLIC SERVICE CO. OF NORTH CAROLINA",                  "NC"),
    # Summit Utilities (acquired CenterPoint AR + OK gas ops 2022)
    ("SUMMIT UTILITIES INC.",                                   "AR", "CENTERPOINT ENERGY - ARKLA",                            "AR"),
    ("SUMMIT UTILITIES INC.",                                   "OK", "CENTERPOINT ENERGY",                                    "OK"),
    # UGI consolidation (Penn Natural Gas + Central Penn Gas → UGI Utilities 2018)
    ("UGI UTILITIES, INC",                                      "PA", "UGI PENN NATURAL GAS",                                  "PA"),
    ("UGI UTILITIES, INC",                                      "PA", "UGI CENTRAL PENN GAS",                                  "PA"),
    ("UGI UTILITIES, INC",                                      "PA", "UGI CENTRAL PENN GAS",                                  "MD"),
    # Spire acquisitions
    ("SPIRE ALABAMA INC.",                                      "AL", "ALABAMA GAS CORP",                                      "AL"),
    ("SPIRE GULF INC.",                                         "AL", "MOBILE GAS SVC CORP",                                   "AL"),
    ("SPIRE MISSOURI INC. WEST",                                "MO", "LACLEDE GAS CO",                                        "MO"),
    ("SPIRE MISSOURI INC. EAST",                                "MO", "LACLEDE GAS CO",                                        "MO"),
    # Dominion Energy South Carolina (acquired SCE&G 2019)
    ("DOMINION ENERGY SOUTH CAROLINA, INC.",                    "SC", "SOUTH CAROLINA ELECTRIC & GAS",                        "SC"),
    # National Grid NY (acquired Niagara Mohawk 2001; acquired KeySpan 2007)
    ("NIAGARA MOHAWK POWER CORP",                               "NY", "NATIONAL GRID",                                        "NY"),
    ("KEYSPAN ENERGY DELIVERY - LONG ISLAND",                   "NY", "NATIONAL GRID",                                        "NY"),
    ("KEYSPAN ENERGY DELIVERY - NY CITY",                       "NY", "NATIONAL GRID",                                        "NY"),
    # CPS Energy (San Antonio public utility, same entity)
    ("CPS ENERGY",                                              "TX", "SAN ANTONIO PUB SVC BOARD (CPS ENERGY)",               "TX"),
    # Eversource (acquired Columbia Gas of MA after 2018 Merrimack Valley incident)
    ("EVERSOURCE GAS OF MASSACHUSETTS",                         "MA", "COLUMBIA GAS OF MASSACHUSETTS",                        "MA"),
    # Alliant Energy / Interstate Power and Light
    ("ALLIANT ENERGY - INTERSTATE POWER AND LIGHT COMPANY",     "IA", "INTERSTATE PWR&LIGHT CO (ALLIANT ENERGY)",             "IA"),
    # Citizens Energy Group (rebranded from Citizens Gas & Coke Utility 2011)
    ("CITIZENS GAS & COKE UTILITY",                             "IN", "CITIZENS ENERGY GROUP",                                "IN"),
    # Narragansett Electric / Rhode Island Energy (same entity)
    ("THE NARRAGANSETT ELECTRIC COMPANY D/B/A RHODE ISLAND ENERGY", "RI", "NARRAGANSETT ELECTRIC CO (GAS DIVISION OF RI)",   "RI"),
    # Montana-Dakota Utilities (hyphen vs. dash formatting)
    ("MONTANA - DAKOTA UTILITIES CO",                           "ND", "MONTANA-DAKOTA UTILITIES",                             "ND"),
    ("MONTANA - DAKOTA UTILITIES CO",                           "MT", "MONTANA-DAKOTA UTILITIES",                             "MT"),
    ("MONTANA - DAKOTA UTILITIES CO",                           "SD", "MONTANA-DAKOTA UTILITIES",                             "SD"),
    ("MONTANA - DAKOTA UTILITIES CO",                           "ND", "MONTANA-DAKOTA UTILITIES",                             "WY"),
    # Colorado Springs (city utility)
    ("COLORADO SPRINGS, CITY OF",                               "CO", "COLORADO SPRINGS UTILITIES",                           "CO"),
    # Northern States Power - Wisconsin (Xcel Energy subsidiary)
    ("NORTHERN STATES POWER CO OF WISCONSIN",                   "WI", "NORTHERN STATES POWER COMPANY (XCEL ENERGY)",          "WI"),
    # Richmond VA (city utility)
    ("RICHMOND, CITY OF",                                       "VA", "RICHMOND PUB UTIL.",                                   "VA"),
    # Entergy Louisiana (Gulf States Louisiana merged into Entergy Louisiana 2015)
    ("ENTERGY LOUISIANA, LLC",                                  "LA", "ENTERGY - GULF STATES",                                "LA"),
    # Entergy New Orleans → same Gulf States polygon per user instruction
    ("ENTERGY NEW ORLEANS, LLC",                                "LA", "ENTERGY - GULF STATES",                                "LA"),
    # Northwest Alabama Gas District
    ("NORTHWEST ALABAMA GAS DISTRICT",                          "AL", "NW ALABAMA GAS DIST/FREEBIRD",                         "AL"),
    # Energy North / Liberty Utilities (EnergyNorth → Liberty Utilities)
    ("ENERGY NORTH NATURAL GAS INC",                            "NH", "LIBERTY UTILITIES (ENERGYNORTH)",                      "NH"),
    # SiEnergy (same company, stylization differs)
    ("SIENERGY, LP",                                            "TX", "SI ENERGY",                                            "TX"),
    # Navitas Utility (acquired Fort Cobb + other small OK systems)
    ("NAVITAS UTILITY COPORATION",                              "OK", "FORT COBB IRRIGATION FUEL",                            "OK"),
    # Buford Gas System, City of
    ("BUFORD GAS SYSTEM, CITY OF",                              "GA", "BUFORD, CITY OF",                                      "GA"),
]

# Build two lookups:
#   manual_for_geo[(geo_name_upper, geo_location)] = [(phmsa_name_upper, phmsa_stop), ...]
#   phmsa_by_name_stop[(phmsa_name_upper, phmsa_stop)] = phmsa_row (first match)
manual_for_geo = {}
for phmsa_name, phmsa_stop, geo_name, geo_loc in MANUAL_MATCHES:
    key = (normalize(geo_name), geo_loc)
    manual_for_geo.setdefault(key, []).append((normalize(phmsa_name), phmsa_stop))

phmsa_by_name_stop = {}
for _, row in phmsa.iterrows():
    key = (normalize(row["OPERATOR_NAME"]), row["STOP"])
    if key not in phmsa_by_name_stop:
        phmsa_by_name_stop[key] = row

print(f"  Manual matches defined: {len(MANUAL_MATCHES)} pairs covering {len(manual_for_geo)} GeoJSON targets")

# ---------------------------------------------------------------------------
# Load manual review decisions (if the review CSV exists and has a Reject column)
# Also loads from the permanent rejections ledger so rejections survive reruns.
# ---------------------------------------------------------------------------
rejected_pairs = set()   # (geo_name_upper, geo_location, phmsa_name_upper)
prior_decisions = {}     # same key -> "y" or "n" — used to pre-populate new review CSV

def _load_decisions_from_df(df, source_label):
    n_loaded = 0
    for _, row in df.iterrows():
        key = (
            normalize(row["geojson_NAME"]),
            str(row["geojson_LOCATION"]).strip(),
            normalize(row["phmsa_OPERATOR_NAME"]),
        )
        decision = str(row["Reject"]).strip().lower()
        if decision in ("y", "n"):
            prior_decisions[key] = decision
            if decision == "y":
                rejected_pairs.add(key)
            n_loaded += 1
    return n_loaded

# Load from permanent rejections ledger first (lowest priority — overridden by review CSV)
if os.path.exists(REJECTIONS_LEDGER):
    ledger_df = pd.read_csv(REJECTIONS_LEDGER)
    n = _load_decisions_from_df(ledger_df, "ledger")
    print(f"  Loaded {n} decisions from rejections ledger ({len(rejected_pairs)} rejected so far)")

# Load from review CSV (higher priority — overrides ledger)
if os.path.exists(FUZZY_REVIEW_CSV):
    review_df = pd.read_csv(FUZZY_REVIEW_CSV)
    if "Reject" in review_df.columns:
        n = _load_decisions_from_df(review_df, "review CSV")
        print(f"  Loaded {len(prior_decisions)} total decisions after review CSV ({len(rejected_pairs)} rejected)")
    else:
        print("  Review CSV found but has no 'Reject' column — ignoring")
else:
    print("  No review CSV found — all fuzzy matches will be accepted")

# ---------------------------------------------------------------------------
# Match each GeoJSON feature to ALL matching PHMSA rows (1-to-many)
# Each accepted match produces one output feature (same geometry, different PHMSA data).
# ---------------------------------------------------------------------------
exact_matches = 0
fuzzy_matches = 0
rejected_matches = 0
no_matches = 0
fuzzy_log = []

matched_phmsa_cols = list(phmsa.columns)

def make_feature(feat, matched_row, match_type):
    """Return a new feature dict with PHMSA columns attached."""
    import copy
    new_feat = copy.deepcopy(feat)
    new_feat["properties"]["match_type"] = match_type
    for col in matched_phmsa_cols:
        val = matched_row[col]
        new_feat["properties"][f"phmsa_{col}"] = None if pd.isna(val) else val
    return new_feat

def make_no_match_feature(feat):
    import copy
    new_feat = copy.deepcopy(feat)
    new_feat["properties"]["match_type"] = "no_match"
    for col in matched_phmsa_cols:
        new_feat["properties"][f"phmsa_{col}"] = None
    return new_feat

new_features = []
geojson_keys = set()  # (phmsa_operator_name_normalized, phmsa_stop) of all matched PHMSA rows

for feat in gas_gj["features"]:
    props = feat["properties"]
    geo_name  = normalize(props.get("NAME", ""))
    geo_state = props.get("LOCATION")

    candidates = phmsa_by_state.get(geo_state, [])
    if not candidates:
        no_matches += 1
        new_features.append(make_no_match_feature(feat))
        continue

    candidate_names = [normalize(r["OPERATOR_NAME"]) for r in candidates]
    accepted_rows = []  # list of (matched_row, match_type_str, score_or_None)

    # Manual matches: explicitly mapped (phmsa_name, phmsa_stop) → this geo feature
    manual_keys_used = set()
    for phmsa_name_norm, phmsa_stop in manual_for_geo.get((geo_name, geo_state), []):
        phmsa_row = phmsa_by_name_stop.get((phmsa_name_norm, phmsa_stop))
        if phmsa_row is not None:
            accepted_rows.append((phmsa_row, "manual", None))
            manual_keys_used.add((phmsa_name_norm, phmsa_stop))
            exact_matches += 1  # count alongside exact for summary purposes

    # Exact matches (may be more than one if names truly identical)
    for i, cname in enumerate(candidate_names):
        if cname == geo_name and (cname, geo_state) not in manual_keys_used:
            accepted_rows.append((candidates[i], "exact", None))
            exact_matches += 1

    # Fuzzy matches for everything not already exact-matched or manually matched
    exact_indices = {i for i, cname in enumerate(candidate_names) if cname == geo_name}
    already_matched_names = {r[0]["OPERATOR_NAME"].upper().strip() for r in accepted_rows}
    if not exact_indices:
        results = process.extract(
            geo_name,
            candidate_names,
            scorer=fuzz.token_set_ratio,
            score_cutoff=FUZZY_THRESHOLD,
        )
        for match_name, score, idx in results:
            phmsa_name_norm = normalize(candidates[idx]["OPERATOR_NAME"])
            reject_key = (geo_name, geo_state, phmsa_name_norm)
            if reject_key in rejected_pairs:
                rejected_matches += 1
                continue
            # Skip if already added via manual match
            if phmsa_name_norm in already_matched_names:
                continue
            accepted_rows.append((candidates[idx], f"fuzzy:{score:.0f}", score))
            fuzzy_matches += 1
            fuzzy_log.append({
                "geo_name": props.get("NAME"),
                "geo_state": geo_state,
                "phmsa_name": candidates[idx]["OPERATOR_NAME"],
                "score": round(score),
                "needs_review": score < FUZZY_REVIEW_THRESHOLD,
            })

    if accepted_rows:
        for matched_row, match_type, _ in accepted_rows:
            new_features.append(make_feature(feat, matched_row, match_type))
            geojson_keys.add((normalize(matched_row["OPERATOR_NAME"]), matched_row["STOP"]))
    else:
        no_matches += 1
        new_features.append(make_no_match_feature(feat))

gas_gj["features"] = new_features

phmsa_only_rows = []
for _, row in phmsa.iterrows():
    key = (normalize(row["OPERATOR_NAME"]), row["STOP"])
    if key not in geojson_keys:
        # Create a null-geometry feature for this PHMSA-only row
        props = {"NAME": None, "STATE": None, "TYPE": None, "LOCATION": None, "match_type": "phmsa_only"}
        for col in matched_phmsa_cols:
            val = row[col]
            props[f"phmsa_{col}"] = None if pd.isna(val) else val
        phmsa_only_rows.append({
            "type": "Feature",
            "properties": props,
            "geometry": None,
        })

gas_gj["features"].extend(phmsa_only_rows)

os.makedirs(os.path.dirname(OUT_MERGED), exist_ok=True)
with open(OUT_MERGED, "w") as f:
    json.dump(gas_gj, f)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
print(f"\n  Match results:")
print(f"    Exact matches:           {exact_matches}")
print(f"    Fuzzy matches accepted:  {fuzzy_matches}")
print(f"    Fuzzy matches rejected:  {rejected_matches}")
print(f"    No match (GeoJSON side): {no_matches - rejected_matches}")
print(f"    PHMSA-only rows added:    {len(phmsa_only_rows)}")
print(f"    Total output features:    {len(gas_gj['features'])}")

if fuzzy_log:
    review_rows = [m for m in fuzzy_log if m["needs_review"]]
    ok_rows     = [m for m in fuzzy_log if not m["needs_review"]]

    print(f"\n  Fuzzy matches — confident (score >= {FUZZY_REVIEW_THRESHOLD}):")
    for m in ok_rows:
        print(f"    [{m['score']}] \"{m['geo_name']}\" ({m['geo_state']}) <-> \"{m['phmsa_name']}\"")

    if review_rows:
        print(f"\n  Fuzzy matches — FLAGGED FOR REVIEW (score < {FUZZY_REVIEW_THRESHOLD}):")
        for m in review_rows:
            print(f"    [{m['score']}] \"{m['geo_name']}\" ({m['geo_state']}) <-> \"{m['phmsa_name']}\"")

        # Write review CSV, pre-populating Reject for pairs already decided in a prior run
        review_df = pd.DataFrame(review_rows)[["geo_name", "geo_state", "phmsa_name", "score"]]
        review_df.columns = ["geojson_NAME", "geojson_LOCATION", "phmsa_OPERATOR_NAME", "similarity_score"]
        review_df = review_df.sort_values("similarity_score")

        def lookup_prior(row):
            key = (normalize(row["geojson_NAME"]), str(row["geojson_LOCATION"]).strip(),
                   normalize(row["phmsa_OPERATOR_NAME"]))
            return prior_decisions.get(key, "")  # blank = needs fresh review

        review_df["Reject"] = review_df.apply(lookup_prior, axis=1)
        n_prepop = (review_df["Reject"] != "").sum()
        n_new    = (review_df["Reject"] == "").sum()

        review_df.to_csv(OUT_FUZZY_REVIEW, index=False)
        print(f"\n  Flagged matches written to: {OUT_FUZZY_REVIEW}")
        print(f"  {n_prepop} rows pre-populated from prior decisions, {n_new} need fresh review.")

        # Persist any 'y' rejections in the review CSV to the permanent ledger so they
        # survive future reruns even if the pair drops out of the fuzzy output.
        new_rejections = review_df[review_df["Reject"] == "y"][
            ["geojson_NAME", "geojson_LOCATION", "phmsa_OPERATOR_NAME", "similarity_score", "Reject"]
        ]
        if not new_rejections.empty:
            if os.path.exists(REJECTIONS_LEDGER):
                existing_ledger = pd.read_csv(REJECTIONS_LEDGER)
                # De-duplicate: keep ledger rows whose key isn't already in new_rejections
                ledger_keys = set(zip(new_rejections["geojson_NAME"].str.upper().str.strip(),
                                      new_rejections["geojson_LOCATION"].str.strip(),
                                      new_rejections["phmsa_OPERATOR_NAME"].str.upper().str.strip()))
                existing_ledger = existing_ledger[
                    ~existing_ledger.apply(
                        lambda r: (str(r["geojson_NAME"]).upper().strip(),
                                   str(r["geojson_LOCATION"]).strip(),
                                   str(r["phmsa_OPERATOR_NAME"]).upper().strip()) in ledger_keys,
                        axis=1
                    )
                ]
                combined = pd.concat([existing_ledger, new_rejections], ignore_index=True)
            else:
                combined = new_rejections
            combined.to_csv(REJECTIONS_LEDGER, index=False)
            print(f"  {len(new_rejections)} rejections saved to ledger ({REJECTIONS_LEDGER})")
    else:
        print(f"\n  All fuzzy matches scored >= {FUZZY_REVIEW_THRESHOLD} — no review needed.")

print(f"\n  Saved: {OUT_MERGED}")
print("\nDone.")
