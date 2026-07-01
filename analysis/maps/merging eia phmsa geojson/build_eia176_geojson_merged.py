"""
build_eia176_geojson_merged.py

Merges EIA Form 176 (2024, pivoted) with gas_territories_phmsa_2024.geojson.
Output is a complete GeoJSON with four feature types:
  1. EIA+PHMSA matched  — geometry from GeoJSON, EIA pivot data in properties
  2. EIA-only           — null geometry, EIA data only
  3. PHMSA-only (geom)  — geometry, PHMSA data, null EIA data
  4. GeoJSON no-match   — geometry, null PHMSA+EIA data

Matching strategy:
  Pass 1 (EIA → PHMSA, threshold 80): for each EIA company-state pair, find best
    PHMSA operator in same state.
  Pass 2 (PHMSA → EIA, threshold 75): for unmatched PHMSA operators, reverse-search
    EIA names in same state. Catches abbreviated-name mismatches like
    "ABITA SPRINGS NAT GAS & WATER" ↔ "ABITA SPRINGS NATURAL GAS DEPT".
  Both passes apply curated false-positive rejection lists.

Run from any directory:
    python3 processed/build_eia176_geojson_merged.py

Requirements: pandas, rapidfuzz
"""

import os, json
import pandas as pd
from rapidfuzz import fuzz, process
from collections import defaultdict

HERE     = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..")
GEOJSON  = os.path.join(HERE, "../../../resources/energymap/data/processed/gas_territories_phmsa_2024.geojson")

PASS1_THRESHOLD = 80  # EIA → PHMSA
PASS2_THRESHOLD = 75  # PHMSA → EIA (reverse pass for unmatched PHMSA operators)
PASS3_THRESHOLD = 80  # EIA → no_match territory NAME

# ── False-positive rejection lists ───────────────────────────────────────────
# Pass 1: (EIA_name_upper, state, phmsa_name_upper)
# Reviewed against web sources 2026-06-24.
REJECT_PASS1 = {
    ("GULFSTREAM NATURAL GAS SYSTEM LLC", "MS", "IUKA GAS SYSTEM"),
    ("GULFSTREAM NATURAL GAS SYSTEM LLC", "AL", "MULGA NATURAL GAS SYSTEM"),
    ("NORTHERN NATURAL GAS",              "MN", "NORTHWEST NATURAL GAS LLC"),
    ("UNITED NATURAL GAS LLC",            "MN", "NORTHWEST NATURAL GAS LLC"),
    ("HAWKINSVILLE NATURAL GAS SYSTEM CITY", "GA", "ELBERTON NATURAL GAS SYSTEM"),
    ("FORT VALLEY UTILITY COMMISSION",    "GA", "AMERICUS UTILITY COMMISSION"),
    ("TIPTON CITY OF",                    "IA", "CITY OF MAPLETON"),
    ("DUCK HILL NATURAL GAS SYSTEM",      "MS", "IUKA GAS SYSTEM"),
    ("CHENEY CITY OF",                    "KS", "CHANUTE, CITY OF"),
    ("CLEAN ENERGY",                      "NV", "NV ENERGY"),
    ("CITY OF MARFA",                     "TX", "MARIETTA, CITY OF"),
    ("CITY OF CROSS PLAINS",              "TX", "PLAINS, CITY OF"),
    ("CITY OF CUBA NATURAL GAS",          "MO", "HERMANN CITY NATURAL GAS SYSTEM"),
    ("SPINDLETOP OIL & GAS CO",           "TX", "T & L GAS CO"),
    ("CHRISNEY MUNICIPAL GAS DEPT",       "IN", "MONTEZUMA MUNICIPAL GAS UTILITIES DEPT"),
    ("HARVEYVILLE CITY OF",               "KS", "ABBYVILLE, CITY OF"),
    ("DILLEY CITY OF",                    "TX", "WOODVILLE, CITY OF"),
    ("GRAND COTEAU TOWN OF",              "LA", "GRAND ISLE, TOWN OF"),
    ("CITY OF IOLA",                      "KS", "MORLAND CITY OF"),
    ("MCFARLAND CITY OF",                 "KS", "MORLAND CITY OF"),
    ("FLORIDA GAS TRANSMISSION COMPANY",  "FL", "FLORIDA CITY GAS"),
    ("ALEDO CITY OF",                     "IL", "SALEM, CITY OF"),
    ("BIO ENERGY OHIO II LLC",            "OH", "DUKE ENERGY OHIO"),
    ("ARCHAEA ENERGY INC",                "OH", "KNG ENERGY INC"),
    ("VILLAGE ENERGY COOP ASSOC INC",     "OH", "KNG ENERGY INC"),
    ("SOUTHEAST SUPPLY HEADER",           "AL", "SOUTHEAST GAS"),
    ("GRAYSON UTILITY COMMISSION",        "KY", "WHEELWRIGHT UTILITY COMMISSION"),
    ("BAGLEY PUBLIC UTILITIES",           "MN", "HIBBING PUBLIC UTILITIES COMM"),
    ("BURBANK PUBLIC WORKS",              "OK", "RAMONA PUBLIC WORKS"),
    ("WISCONSIN POWER AND LIGHT COMPANY", "WI", "WISCONSIN ELECTRIC POWER COMPANY DBA WE ENERGIES"),
    ("EAST TENNESSEE NATURAL GAS LLC",    "TN", "MIDDLE TENNESSEE NATURAL GAS UTIL DIST"),
    ("BENTON GAS SYSTEM",                 "KY", "FULTON GAS SYSTEM"),
    ("NATURAL GAS PIPELINE CO OF AMERICA","AR", "HAZEN NATURAL GAS CO"),
    ("NATURAL GAS PIPELINE CO OF AMERICA","NM", "ZIA NATURAL GAS CO"),
    ("BELMONT NATURAL GAS TOWN OF",       "MS", "WEIR NATURAL GAS SYSTEM, TOWN OF"),
    ("EAST OHIO GAS COMP DOMINION EAST OH","OH","OHIO GAS CO"),
    ("BROOKLYN MUNICIPAL UTILITIES",      "IA", "LAMONI MUNICIPAL UTILITIES"),
    ("TIFTON NATURAL GAS SYSTEM",         "GA", "ELBERTON NATURAL GAS SYSTEM"),
    ("BLUE LAKE GAS STORAGE COMPANY",     "MI", "DTE GAS COMPANY"),
    ("SOUTHWEST GAS STORAGE COMPANY",     "MI", "DTE GAS COMPANY"),
    ("TOCCOA NATURAL GAS SYSTEM",         "NC", "TOCCOA NATURAL GAS SYSTEM, CITY OF"),
    ("DAISETTA CITY OF",                  "TX", "MARIETTA, CITY OF"),
    ("WASHINGTON PARISH GUD  2",          "LA", "WASHINGTON PARISH UTILITY DIST #1"),
    ("LEONVILLE TOWN OF",                 "LA", "JONESVILLE, TOWN OF"),
    ("KROTZ SPRINGS CITY OF",             "LA", "DENHAM SPRINGS GAS DEPT, CITY OF"),
    ("PRESTON CITY OF",                   "IA", "CITY OF MAPLETON"),
    ("CUTHBERT NATURAL GAS SYSTEM CITY OF","GA","AUSTELL NATURAL GAS SYSTEM, CITY OF"),
    ("ORANGE CITY MUNICIPAL UTILITIES",   "IA", "CORNING MUNICIPAL UTILITIES"),
    ("CHOUTEAU PUBLIC WORKS AUTHORITY",   "OK", "OILTON PUBLIC WORKS AUTHORITY"),
    ("TRAER MUNICIPAL UTILITIES",         "IA", "EMMETSBURG MUNICIPAL UTILITIES"),
    ("ENFIELD MUNICIPAL GAS SYSTEM",      "IL", "CASEY MUNICIPAL GAS SYSTEM"),
    ("GILMORE CITY MUNICIPAL GAS SYSTEM", "IA", "LENOX MUNICIPAL GAS SYSTEM"),
    ("HALLS MUNICIPAL GAS SYSTEM",        "TN", "MAURY CITY MUNICIPAL GAS SYSTEM"),
    ("HAWARDEN MUNICIPAL UTILITIES",      "IA", "HARTLEY MUNICIPAL UTILITIES"),
    ("WEST TEXAS GAS INC",                "OK", "WEST TEXAS GAS UTILITY, LLC."),
    ("KEVIL CITY OF",                     "KY", "CITY OF PIKEVILLE"),
    ("CLAYTON TOWN OF",                   "LA", "TOWN OF CLINTON"),
    ("UNICOI COUNTY UTILITY DISTRICT",    "TN", "HUMPHREYS COUNTY UTILITY DISTRICT"),
    ("KIEFER PUBLIC WORKS AUTH",          "OK", "VICI PUBLIC WORKS AUTH"),
    ("GARY NATURAL GAS SYSTEM",           "TX", "REKLAW NATURAL GAS SYSTEM"),
    ("LIBERTY GAS CO",                    "KY", "WEST LIBERTY GAS SERVICE"),
    ("MISSISSIPPI HUB LLC",               "MS", "MISSISSIPPI RIVER GAS LLC"),
    ("VIRGINIA NAT GAS INC",              "VA", "COLUMBIA GAS OF VIRGINIA INC"),
    ("ILLINOIS GAS COMPANY",              "IL", "AMEREN ILLINOIS COMPANY"),
    # Wisconsin/Minnesota: wrong cross-company matches caught 2026-06-25
    ("WISCONSIN GAS COMPANY",             "WI", "WISCONSIN ELECTRIC POWER COMPANY DBA WE ENERGIES"),
    ("MINNESOTA ENERGY RESOURCES CORP",   "MN", "CENTERPOINT ENERGY RESOURCES CORP., DBA CENTERPOINT ENERGY MINNESOTA GAS"),
}

# Pass 3: (EIA_name_upper, state, geo_NAME_upper) — no_match territory name false positives
# Reviewed 2026-06-25.
REJECT_PASS3 = {
    ("CHOUTEAU PUBLIC WORKS AUTHORITY",   "OK", "COPAN PUBLIC WORKS AUTHORITY"),
    ("MIGC INC",                          "WY", "MGTC INC"),
    ("MACON MUNICIPAL UTILITIES",         "MO", "ST. JAMES MUNICIPAL UTILITIES"),
    ("ENFIELD MUNICIPAL GAS SYSTEM",      "IL", "TAMMS MUNICIPAL GAS SYSTEM"),
    ("ORANGE CITY MUNICIPAL UTILITIES",   "IA", "ALTON MUNICIPAL UTILITIES"),
    ("GEARY UTILITY AUTHORITY",           "OK", "KEYES UTILITY AUTHORITY"),
    ("TRAER MUNICIPAL UTILITIES",         "IA", "HAWARDEN MUNICIPAL UTILITIES"),
    ("MIDDLETON GAS DEPARTMENT CITY OF",  "TN", "RIPLEY, CITY OF GAS DEPARTMENT"),
    ("GILMORE CITY MUNICIPAL GAS SYSTEM", "IA", "LORIMOR MUNICIPAL GAS SYSTEM"),
    ("BAY SPRINGS CITY OF",               "MS", "HOLLY SPRINGS, CITY OF"),
    ("EL PASO NATURAL GAS COMPANY LLC",   "TX", "PANTHER NATURAL GAS COMPANY"),
    ("UNADILLA  CITY OF",                 "GA", "CAMILLA, CITY OF"),
    ("GULFSTREAM NATURAL GAS SYSTEM LLC", "MS", "METCALFE NATURAL GAS SYSTEM"),
    ("WILTON TOWN OF",                    "AL", "SUMITON, TOWN OF"),
    ("KENTWOOD TOWN OF",                  "LA", "ESTHERWOOD, TOWN OF"),
    ("MARSHALL MUNICIPAL UTILITIES",      "MO", "ST. JAMES MUNICIPAL UTILITIES"),
    ("DUCK HILL NATURAL GAS SYSTEM",      "MS", "METCALFE NATURAL GAS SYSTEM"),
}

# Pass 2: (phmsa_name_upper, state, eia_name_upper) — reviewed 2026-06-24
REJECT_PASS2 = {
    ("TOCCOA NATURAL GAS SYSTEM, CITY OF","NC", "TOCCOA NATURAL GAS SYSTEM"),   # state mismatch
    ("LAS VEGAS NATURAL GAS SYSTEM",      "NM", "ZIA NATURAL GAS"),
    ("ELBERTON NATURAL GAS SYSTEM",       "GA", "TIFTON NATURAL GAS SYSTEM"),
    ("SELMER NATURAL GAS SYSTEM",         "TN", "MARION NATURAL GAS SYSTEM"),
    ("WEIR NATURAL GAS SYSTEM, TOWN OF",  "MS", "BELMONT NATURAL GAS TOWN OF"),
    ("NEW FLORENCE NATURAL GAS SYSTEM",   "MO", "NEW HAVEN CITY NATURAL GAS SYSTEM"),
    ("NEW ULM PUBLIC UTILITIES COMMISSION","MN", "BAGLEY PUBLIC UTILITIES"),
    ("EVERLY MUNICIPAL GAS",              "IA", "ROLFE MUNICIPAL GAS"),
    ("BRIGHTON MUNICIPAL GAS SYSTEM",     "IA", "GILMORE CITY MUNICIPAL GAS SYSTEM"),
    ("WAYLAND MUNICIPAL GAS CO",          "IA", "ROLFE MUNICIPAL GAS"),
    ("OSAGE MUNICIPAL GAS UTILITY, TOWN OF","IA","ROLFE MUNICIPAL GAS"),
    ("GRAETTINGER MUNICIPAL GAS SYSTEM",  "IA", "ROLFE MUNICIPAL GAS"),
    ("MANNING NATURAL GAS DEPT",          "IA", "MONTEZUMA NATURAL GAS DEPT"),
    ("HAWKINS COUNTY UTILITY DIST",       "TN", "LAKE COUNTY UTILITY DISTRICT"),
    ("ENFIELD GAS DEPT, VILLAGE OF",      "IL", "DUPO VILLAGE OF"),
    ("AMERICUS UTILITY COMMISSION",       "GA", "FORT VALLEY UTILITY COMMISSION"),
    ("NV ENERGY",                         "NV", "CLEAN ENERGY"),
    ("ANNA MUNICIPAL GAS CO",             "IL", "FLAT ROCK MUNICIPAL GAS"),
    ("BUSHNELL MUNICIPAL GAS UTILITY",    "IL", "EQUALITY MUNICIPAL GAS"),
    ("FAIRFIELD MUNICIPAL GAS UTILITY",   "IL", "EQUALITY MUNICIPAL GAS"),
    ("WEST JEFFERSON GAS SYSTEM",         "AL", "CULLMAN JEFFERSON GAS"),
    ("CAMP HILL UTILITY BOARD",           "AL", "ROANOKE UTILITY BOARD"),
    ("CPS ENERGY",                        "TX", "SIENERGY LP"),
    ("BALTIMORE GAS AND ELECTRIC COMPANY","MD", "ELKTON GAS COMPANY"),
    ("WEDOWEE UTILITIES GAS BOARD",       "AL", "SYLACAUGA UTILITIES BOARD"),
    ("UNION SPRINGS UTILITIES BOARD",     "AL", "SYLACAUGA UTILITIES BOARD"),
    ("NORTHERN ILLINOIS GAS CO",          "IL", "NORTHERN NATURAL GAS"),
    ("SMYRNA NATURAL GAS SYSTEM, TOWN OF","TN", "MASON NATURAL GAS"),
    ("DECATUR UTILITIES - GAS DEPARTMENT","AL", "FLORALA GAS DEPARTMENT"),
    ("CENTURY, TOWN OF",                  "FL", "TOWN OF JAY"),
    ("CHESTER, CITY OF",                  "TX", "HEMPSTEAD CITY OF"),
    ("TRION, CITY OF",                    "GA", "EDISON CITY OF"),
    ("ONEONTA UTILITIES BOARD",           "AL", "UTILITIES BOARD OF TRUSSVILLE"),
    ("IUKA GAS SYSTEM",                   "MS", "DUCK HILL NATURAL GAS SYSTEM"),
    ("IUKA GAS SYSTEM",                   "MS", "GULFSTREAM NATURAL GAS SYSTEM LLC"),
}

# ── Manual matches ─────────────────────────────────────────────────────────────
# (phmsa_OPERATOR_NAME, phmsa_STOP, EIA_ID)
# Used when fuzzy matching misses a correct pair due to name changes or low score.
# Reviewed 2026-06-25.
MANUAL_MATCHES = [
    # Enbridge acquisitions: PHMSA updated to new name, EIA still uses legacy name
    ("ENBRIDGE GAS UTAH/ WYOMING/IDAHO",   "UT", "17616302UT"),  # Questar Gas Company
    ("ENBRIDGE GAS OHIO",                  "OH", "17670317OH"),  # East Ohio Gas / Dominion
    ("ENBRIDGE GAS NORTH CAROLINA",        "NC", "17611460NC"),  # Public Svc Co of North Carolina
    # National Grid rebranding (KeySpan, Niagara Mohawk → National Grid)
    ("NIAGARA MOHAWK POWER CORP",          "NY", "17610204NY"),  # Niagara Mohawk DBA National Grid
    ("KEYSPAN ENERGY DELIVERY - LONG ISLAND","NY","17617823NY"), # KeySpan Energy DBA National Grid NY
    ("KEYSPAN ENERGY DELIVERY - NY CITY",  "NY", "17601565NY"),  # Brooklyn Union Gas DBA National Grid NY
    # Utilities whose EIA name differs substantially from PHMSA name
    ("BALTIMORE GAS AND ELECTRIC COMPANY", "MD", "17600813MD"),  # BGE (EIA abbreviation)
    ("CPS ENERGY",                         "TX", "17602484TX"),  # San Antonio Pub Svc Bd
    ("CITIZENS GAS & COKE UTILITY",        "IN", "17616537IN"),  # Citizens Energy Group
    ("AMERENUE",                           "MO", "17602900MO"),  # Ameren Missouri
    # Spire Missouri: PHMSA has East/West divisions, EIA is one entity → many-to-many
    ("SPIRE MISSOURI INC. EAST",           "MO", "17616572MO"),  # Spire Missouri Inc
    # Elizabethtown Gas (NJ): EIA uses Pivotal Utility Holdings name
    ("ELIZABETHTOWN GAS CO",               "NJ", "17672173NJ"),
    # Rhode Island Energy: long D/B/A name scores below threshold
    ("THE NARRAGANSETT ELECTRIC COMPANY D/B/A RHODE ISLAND ENERGY", "RI", "17681346RI"),
    # Unisource / UNS Gas: different name families
    ("UNISOURCE ENERGY SERVICES",          "AZ", "17698926AZ"),  # UNS Gas Inc
    # Municipal utilities: PHMSA uses formal city name, EIA uses dept name
    ("COLORADO SPRINGS, CITY OF",          "CO", "17602695CO"),  # Colorado Springs Utilities
    ("RICHMOND, CITY OF",                  "VA", "17611517VA"),  # Richmond City of Dept of Pub Util
    ("PENSACOLA, ENERGY SERVICES OF",      "FL", "17610913FL"),  # Pensacola Energy
    # Holding company name vs operating subsidiary name
    ("NV Energy",                          "NV", "17612364NV"),  # Sierra Pacific Power Company
    ("NORTHWEST ALABAMA GAS DISTRICT",     "AL", "17610347AL"),  # NW Alabama Gas Dist and Freebird Gas
    ("ENERGY NORTH NATURAL GAS INC",       "NH", "17675803NH"),  # Liberty Utilities DBA Energy North
    ("LIBERTY ENERGY (GEORGIA) CORP D/B/A LIBERTY UTILITIES GEORGIA","GA","17676210GA"),
    # Navitas Utility Corp files EIA under its Oklahoma subsidiary name
    ("NAVITAS UTILITY COPORATION",         "OK", "17600184OK"),  # Fort Cobb Fuel Authority (typo in PHMSA)
    # Avista Corp (PHMSA) = Avista Utilities (EIA) across three states
    ("AVISTA CORP",                        "WA", "17616595WA"),
    ("AVISTA CORP",                        "OR", "17611125OR"),
    ("AVISTA CORP",                        "ID", "17614616ID"),
    # Wisconsin Gas: score 76, below threshold; EIA wrongly matched to WE Energies Electric
    ("WISCONSIN GAS LLC DBA WE ENERGIES",  "WI", "17616597WI"),  # Wisconsin Gas Company
    # Minnesota Energy Resources: EIA wrongly matched to CenterPoint
    ("MINNESOTA ENERGY RESOURCES CORPORATION","MN","17676012MN"), # Minnesota Energy Resources Corp
]

def normalize(s):
    return str(s).upper().strip() if pd.notna(s) else ""

def safe(v):
    if not isinstance(v, (list, dict)) and pd.isna(v):
        return None
    if hasattr(v, "item"):
        return v.item()
    return v

# ── 1. Load & filter EIA 176 ──────────────────────────────────────────────────
print("Loading EIA 176 data...")
df = pd.read_csv(os.path.join(HERE, "../../../resources/all_ng_data/processed/all_data_176_labeled.csv"))
latest_year = df["YEAR"].max()
df = df[df["YEAR"] == latest_year].copy()
print(f"  Filtered to year {latest_year}: {len(df):,} rows, {df['ID'].nunique()} companies")

# ── 2. Pivot ──────────────────────────────────────────────────────────────────
print("Pivoting to one row per (company, state)...")
df["pivot_col"] = df["Description"].fillna("LINE_" + df["LINE"].astype(str)) + " [" + df["ATYPE"].str.strip() + "]"
pivot = df.pivot_table(
    index=["ID", "Name", "AREA1"],
    columns="pivot_col",
    values="VALUE",
    aggfunc="sum",
)
pivot.columns.name = None
pivot = pivot.reset_index().rename(columns={"AREA1": "EIA_state"})
EIA_VALUE_COLS = [c for c in pivot.columns if c not in ("ID", "Name", "EIA_state")]
print(f"  Pivoted shape: {pivot.shape[0]} rows × {pivot.shape[1]} columns")

# ── 3. Load GeoJSON ───────────────────────────────────────────────────────────
print("Loading GeoJSON...")
with open(GEOJSON) as f:
    geo = json.load(f)

geo_rows, geo_geometries = [], {}
for i, feat in enumerate(geo["features"]):
    p = dict(feat["properties"])
    p["_feat_idx"] = i
    geo_rows.append(p)
    geo_geometries[i] = feat.get("geometry")
geo_df = pd.DataFrame(geo_rows)

GEO_COLS = ["NAME", "STATE", "TYPE", "LOCATION", "match_type",
            "phmsa_OPERATOR_ID", "phmsa_OPERATOR_NAME", "phmsa_STOP", "phmsa_MMILES_TOTAL", "_feat_idx"]
GEO_COLS = [c for c in GEO_COLS if c in geo_df.columns]

# Unique PHMSA operators — keyed by (phmsa_OPERATOR_NAME, phmsa_STOP).
# phmsa_STOP is the operator's state from PHMSA data; used instead of LOCATION
# so that phmsa_only rows (no territory polygon, so no LOCATION) are included.
geo_phmsa = (
    geo_df[geo_df["phmsa_OPERATOR_NAME"].notna()]
    .drop_duplicates(subset=["phmsa_OPERATOR_NAME", "phmsa_STOP"])
    .copy()
)
print(f"  {len(geo_phmsa)} unique (phmsa_OPERATOR_NAME, phmsa_STOP) pairs with PHMSA data")

# no_match rows (territory polygons with no PHMSA operator) — keyed by NAME + LOCATION
geo_nomatch = geo_df[geo_df["match_type"] == "no_match"].drop_duplicates(subset=["NAME", "LOCATION"]).copy()
print(f"  {len(geo_nomatch)} no_match GeoJSON territories")

# ── 4. Pass 0: Manual matches ─────────────────────────────────────────────────
print("Pass 0: applying manual matches...")
# Build lookup: (phmsa_name_upper, phmsa_stop) → geo_idx
phmsa_idx_lookup = {}
for idx, row in geo_phmsa.iterrows():
    key = (normalize(row["phmsa_OPERATOR_NAME"]), str(row["phmsa_STOP"]).strip())
    phmsa_idx_lookup[key] = idx
# Build lookup: eia_id → (ID, EIA_state) from pivot
eia_id_lookup = {row["ID"]: row for _, row in pivot[["ID","Name","EIA_state"]].drop_duplicates().iterrows()}

p0_records = []  # (ID, EIA_state, geo_idx, match_score, match_pass)
for phmsa_name, phmsa_stop, eia_id in MANUAL_MATCHES:
    geo_idx = phmsa_idx_lookup.get((normalize(phmsa_name), phmsa_stop))
    eia_row = eia_id_lookup.get(eia_id)
    if geo_idx is None:
        print(f"  WARNING: PHMSA not found for manual match: {phmsa_name!r}, {phmsa_stop}")
        continue
    if eia_row is None:
        print(f"  WARNING: EIA ID not found for manual match: {eia_id!r}")
        continue
    p0_records.append((eia_row["ID"], eia_row["EIA_state"], geo_idx, 100, "manual"))

p0_df = pd.DataFrame(p0_records, columns=["ID", "EIA_state", "geo_idx", "match_score", "match_pass"])
matched_geo_idxs_p0 = set(p0_df["geo_idx"].dropna())
print(f"  Manual matches applied: {len(p0_df)}")

# ── 5. Pass 1: EIA → PHMSA (all matches above threshold, many-to-many) ────────
# Match EIA Name vs phmsa_OPERATOR_NAME, require AREA1 = phmsa_STOP.
# limit=None returns ALL candidates above threshold so one EIA company (e.g.
# ATMOS ENERGY CORPORATION) can link to multiple PHMSA divisions (MID-TEX,
# WEST TEXAS). Each PHMSA geo_idx is still matched to at most one EIA.
print(f"\nPass 1: EIA → PHMSA (threshold={PASS1_THRESHOLD}, many-to-many)...")
phmsa_by_state = defaultdict(list)
for idx, row in geo_phmsa.iterrows():
    if idx in matched_geo_idxs_p0:
        continue  # already claimed by manual match
    phmsa_by_state[str(row["phmsa_STOP"]).strip()].append(
        (normalize(row["phmsa_OPERATOR_NAME"]), idx)
    )

p1_records = []
matched_geo_idxs_p1 = set()
eia_pairs = pivot[["ID", "Name", "EIA_state"]].drop_duplicates()
for _, row in eia_pairs.iterrows():
    state    = str(row["EIA_state"]).strip()
    eia_name = normalize(row["Name"])
    cands    = phmsa_by_state.get(state, [])
    if not cands:
        continue
    cand_names = [c[0] for c in cands]
    cand_idxs  = [c[1] for c in cands]
    results = process.extract(eia_name, cand_names, scorer=fuzz.token_set_ratio,
                              score_cutoff=PASS1_THRESHOLD, limit=None)
    for best_name, score, pos in results:
        geo_idx = cand_idxs[pos]
        if geo_idx in matched_geo_idxs_p1:
            continue  # this PHMSA already claimed by a higher-scoring EIA
        rk = (row["Name"].upper().strip(), state, best_name.upper().strip())
        if rk in REJECT_PASS1:
            continue
        p1_records.append((row["ID"], state, geo_idx, score, "pass1"))
        matched_geo_idxs_p1.add(geo_idx)

p1_df = pd.DataFrame(p1_records, columns=["ID", "EIA_state", "geo_idx", "match_score", "match_pass"])
matched_geo_idxs = matched_geo_idxs_p0 | matched_geo_idxs_p1
print(f"  Matched: {len(p1_df)}")

# ── 6. Pass 2: PHMSA → EIA for unmatched PHMSA operators (threshold {PASS2_THRESHOLD}) ──
# An EIA company that was already matched in pass 0/1 can still be matched here
# (many PHMSA → one EIA is allowed). Only skip PHMSA rows already matched.
print(f"Pass 2: unmatched PHMSA → EIA (threshold={PASS2_THRESHOLD})...")

eia_by_state = defaultdict(list)
for _, row in eia_pairs.iterrows():
    eia_by_state[str(row["EIA_state"]).strip()].append(
        (normalize(row["Name"]), row["ID"])
    )

# Track (geo_idx, eia_id) pairs already matched to avoid true duplicates
matched_pairs = set(zip(p0_df["geo_idx"], p0_df["ID"])) | set(zip(p1_df["geo_idx"], p1_df["ID"]))

p2_records = []  # (geo_idx, eia_id, eia_state, score)
for idx, prow in geo_phmsa.iterrows():
    if idx in matched_geo_idxs:
        continue  # already matched in pass 0 or 1
    state      = str(prow["phmsa_STOP"]).strip()
    phmsa_name = normalize(prow["phmsa_OPERATOR_NAME"])
    cands      = eia_by_state.get(state, [])
    if not cands:
        continue
    cand_names = [c[0] for c in cands]
    cand_ids   = [c[1] for c in cands]
    results = process.extract(phmsa_name, cand_names, scorer=fuzz.token_set_ratio,
                              score_cutoff=PASS2_THRESHOLD, limit=1)
    if results:
        best_name, score, pos = results[0]
        rk = (prow["phmsa_OPERATOR_NAME"].upper().strip(), state, best_name.upper().strip())
        if rk in REJECT_PASS2:
            continue
        eia_id = cand_ids[pos]
        if (idx, eia_id) in matched_pairs:
            continue  # exact same pair already matched
        p2_records.append((idx, eia_id, state, score))
        matched_pairs.add((idx, eia_id))

p2_df = pd.DataFrame(p2_records, columns=["geo_idx", "ID", "EIA_state", "match_score"])
p2_df["match_pass"] = "pass2"
print(f"  New matches from pass 2: {len(p2_df)}")

# ── 6. Pass 3: EIA → no_match territory NAME (threshold {PASS3_THRESHOLD}) ───
print(f"Pass 3: unmatched EIA → no_match territory NAME (threshold={PASS3_THRESHOLD})...")

# Build candidate pool from no_match territories
nomatch_by_state = defaultdict(list)
for idx, row in geo_nomatch.iterrows():
    state = str(row["LOCATION"]).strip()
    name  = row.get("NAME", "")
    if name:
        nomatch_by_state[state].append((normalize(name), idx, name))

matched_geo_idxs_p012 = matched_geo_idxs | set(p2_df["geo_idx"])
# EIA IDs matched so far (for pass 3 exclusion — we still want one EIA per no_match territory)
matched_eia_ids_p012 = set(zip(p0_df["ID"], p0_df["EIA_state"])) | \
                       set(zip(p1_df["ID"], p1_df["EIA_state"])) | \
                       set(zip(p2_df["ID"], p2_df["EIA_state"]))

p3_records = []
for _, row in eia_pairs.iterrows():
    if (row["ID"], str(row["EIA_state"]).strip()) in matched_eia_ids_p012:
        continue  # already matched in passes 0/1/2
    state    = str(row["EIA_state"]).strip()
    eia_name = normalize(row["Name"])
    cands    = nomatch_by_state.get(state, [])
    if not cands:
        continue
    cand_names = [c[0] for c in cands]
    cand_idxs  = [c[1] for c in cands]
    results = process.extract(eia_name, cand_names, scorer=fuzz.token_set_ratio,
                              score_cutoff=PASS3_THRESHOLD, limit=1)
    if results:
        best_name, score, pos = results[0]
        rk = (row["Name"].upper().strip(), state, best_name.upper().strip())
        if rk in REJECT_PASS3:
            continue
        geo_idx = cand_idxs[pos]
        p3_records.append((row["ID"], state, geo_idx, score))
        matched_eia_ids_p012.add((row["ID"], state))

p3_df = pd.DataFrame(p3_records, columns=["ID", "EIA_state", "geo_idx", "match_score"])
p3_df["match_pass"] = "pass3"
print(f"  New matches from pass 3: {len(p3_df)}")
matched_nomatch_geo_idxs = set(p3_df["geo_idx"])

# ── 8. Build master match table ───────────────────────────────────────────────
# All matched geo_idxs across all passes
all_matched_geo_idxs = matched_geo_idxs_p012 | matched_nomatch_geo_idxs

# GeoJSON property lookup by geo_idx (PHMSA features)
geo_subset = geo_phmsa[GEO_COLS].copy()
geo_subset.index.name = "geo_idx"
geo_subset = geo_subset.reset_index()

# GeoJSON property lookup for no_match territories
geo_nomatch_subset = geo_nomatch.copy()
geo_nomatch_subset.index.name = "geo_idx"
geo_nomatch_subset = geo_nomatch_subset.reset_index()
NOMATCH_COLS = [c for c in ["geo_idx","NAME","LOCATION","_feat_idx"] if c in geo_nomatch_subset.columns]
geo_nomatch_subset = geo_nomatch_subset[NOMATCH_COLS]

def attach_geo(match_df):
    """Add PHMSA geo properties to a match dataframe that has geo_idx."""
    m = match_df.merge(geo_subset, on="geo_idx", how="left")
    return m.rename(columns={"NAME": "geo_NAME", "LOCATION": "geo_LOCATION", "phmsa_STOP": "geo_phmsa_STOP"})

def attach_nomatch_geo(match_df):
    """Add no_match territory geo properties to a match dataframe that has geo_idx."""
    m = match_df.merge(geo_nomatch_subset, on="geo_idx", how="left")
    return m.rename(columns={"NAME": "geo_NAME", "LOCATION": "geo_LOCATION"})

# Pass 0: manual matches
p0_matched_geo = attach_geo(p0_df)
p0_matched = pivot.merge(
    p0_matched_geo.rename(columns={"EIA_state": "_p0_state"}),
    left_on=["ID","EIA_state"], right_on=["ID","_p0_state"], how="inner"
).drop(columns=["_p0_state"])

# Pass 1 matched rows
p1_matched_geo = attach_geo(p1_df)
p1_matched = pivot.merge(
    p1_matched_geo.rename(columns={"EIA_state": "_p1_state"}),
    left_on=["ID","EIA_state"], right_on=["ID","_p1_state"], how="inner"
).drop(columns=["_p1_state"])

# Pass 2 matched rows
p2_matched_geo = attach_geo(p2_df)
p2_matched = pivot.merge(
    p2_matched_geo.rename(columns={"EIA_state": "_p2_state"}),
    left_on=["ID","EIA_state"], right_on=["ID","_p2_state"], how="inner"
).drop(columns=["_p2_state"])

# Pass 3 matched rows (EIA + no_match territory, no PHMSA data)
p3_matched_geo = attach_nomatch_geo(p3_df)
p3_matched = pivot.merge(
    p3_matched_geo.rename(columns={"EIA_state": "_p3_state"}),
    left_on=["ID","EIA_state"], right_on=["ID","_p3_state"], how="inner"
).drop(columns=["_p3_state"])
for col in ["phmsa_OPERATOR_ID","phmsa_OPERATOR_NAME","phmsa_MMILES_TOTAL","match_type"]:
    if col not in p3_matched.columns:
        p3_matched[col] = None

# EIA-only (not matched in any pass)
all_matched_eia_ids = set(zip(p0_matched["ID"], p0_matched["EIA_state"])) | \
                      set(zip(p1_matched["ID"], p1_matched["EIA_state"])) | \
                      set(zip(p2_matched["ID"], p2_matched["EIA_state"])) | \
                      set(zip(p3_matched["ID"], p3_matched["EIA_state"]))
eia_only = pivot[~pivot.apply(lambda r: (r["ID"], r["EIA_state"]) in all_matched_eia_ids, axis=1)].copy()
for col in ["geo_NAME","geo_LOCATION","STATE","TYPE","match_type","match_score","match_pass",
            "phmsa_OPERATOR_ID","phmsa_OPERATOR_NAME","phmsa_MMILES_TOTAL","_feat_idx"]:
    if col not in eia_only.columns:
        eia_only[col] = None

# PHMSA-only (not matched in any pass)
phmsa_only = geo_phmsa[~geo_phmsa.index.isin(all_matched_geo_idxs)][GEO_COLS].copy()
phmsa_only = phmsa_only.rename(columns={"NAME": "geo_NAME", "LOCATION": "geo_LOCATION", "phmsa_STOP": "geo_phmsa_STOP"})
for col in ["ID","Name","EIA_state","match_score","match_pass"] + EIA_VALUE_COLS:
    if col not in phmsa_only.columns:
        phmsa_only[col] = None
phmsa_only["match_type"] = phmsa_only.get("match_type", pd.Series("phmsa_only", index=phmsa_only.index))

# GeoJSON no-match territories — exclude those matched in pass 3
nomatch_out = geo_nomatch[~geo_nomatch.index.isin(matched_nomatch_geo_idxs)][GEO_COLS].copy()
nomatch_out = nomatch_out.rename(columns={"NAME": "geo_NAME", "LOCATION": "geo_LOCATION"})
for col in ["ID","Name","EIA_state","match_score","match_pass","phmsa_OPERATOR_NAME",
            "phmsa_OPERATOR_ID","phmsa_MMILES_TOTAL"] + EIA_VALUE_COLS:
    if col not in nomatch_out.columns:
        nomatch_out[col] = None

print(f"\n=== Summary ===")
print(f"  EIA+PHMSA matched (pass 0 manual): {len(p0_matched)}")
print(f"  EIA+PHMSA matched (pass 1):        {len(p1_matched)}")
print(f"  EIA+PHMSA matched (pass 2):        {len(p2_matched)}")
print(f"  EIA+geo matched  (pass 3):         {len(p3_matched)}")
print(f"  EIA-only (no geo match):    {len(eia_only)}")
print(f"  PHMSA-only (unmatched geo): {len(phmsa_only)}")
print(f"  GeoJSON no-match:           {len(nomatch_out)}")

# ── 8. Build GeoJSON ──────────────────────────────────────────────────────────
print("\nBuilding GeoJSON...")

def make_features(df_in, feature_type):
    feats = []
    for _, row in df_in.iterrows():
        feat_idx = row.get("_feat_idx")
        geometry = geo_geometries[int(feat_idx)] if pd.notna(feat_idx) else None
        props = {k: safe(v) for k, v in row.items() if k != "_feat_idx"}
        props["feature_type"] = feature_type
        feats.append({"type": "Feature", "geometry": geometry, "properties": props})
    return feats

features = (
    make_features(p0_matched,  "eia_phmsa_matched") +
    make_features(p1_matched,  "eia_phmsa_matched") +
    make_features(p2_matched,  "eia_phmsa_matched") +
    make_features(p3_matched,  "eia_geo_matched") +
    make_features(eia_only,    "eia_only") +
    make_features(phmsa_only,  "phmsa_only") +
    make_features(nomatch_out, "geo_nomatch")
)

out = os.path.join(HERE, "eia176_geojson_merged.geojson")
with open(out, "w") as f:
    json.dump({"type": "FeatureCollection", "features": features}, f)

with_geom = sum(1 for ft in features if ft["geometry"])
print(f"Saved → {out}")
print(f"Total features: {len(features)}, with geometry: {with_geom}, without: {len(features)-with_geom}")
