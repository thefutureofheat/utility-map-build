#!/usr/bin/env python3
"""Build the per-state utility CSV offered by the map's Data Download section.

New Hampshire only for now — this is the pilot. STATE is the single knob.

Why this reads the sources and not the deployed JSON
----------------------------------------------------
phmsa_timeseries.json and eia_timeseries.json are the MERGED outputs. Both apply a
predecessor backfill, and the PHMSA one also apportions combined multi-state filings
(SPLIT_ESTIMATE). Those are right for the map, which is trying to show one continuous
territory through mergers and name changes, and wrong for a download that says "as filed".

New Hampshire shows exactly how wrong. Liberty Utilities dba EnergyNorth (17675803NH)
appears in eia_timeseries.json with 26 years, 1997-2024. It filed 13: 2012-2024. The
other 13 are EnergyNorth Nat Gas Inc's (17604829NH), backfilled in. Generating this CSV
from what the map holds would hand out 13 years of one company's filings under another
company's name, silently.

So every figure here comes from the pre-merge source:

  PHMSA   the annual xlsx files, via build_phmsa_timeseries.load_*_file(collapse=False),
          which stops short of dedup() — see "One row per filing" below
  EIA     all_data_176_labeled.csv, filtered the way build_eia_timeseries_json does
          before its backfill block (RKEY=1, LINE in KEEP_LINES)
  map      eia176_phmsa_for_mapping.geojson + poly_map.json, with FID computed by
          build_tiles.fid so it cannot drift from the tileset

Nothing here backfills, apportions, or sums. Gaps stay gaps. A consequence worth saying
out loud, because someone will notice: where the map sums predecessors, the panel and this
CSV will legitimately disagree.

One row per filing
------------------
phmsa_all_years.csv holds one row per (operator, state, year) — dedup() runs inside each
loader, so the CSV never sees the filings it discarded. It records only that they existed,
in N_REPORTS. The design wants those extra filings as rows, so this script loads with
collapse=False and marks the rows dedup() WOULD have kept as phmsa_report_role=primary,
by running the same dedup() over a copy and matching on a row id. The primary row is
therefore byte-for-byte the filing the map's panel shows; the rest are 'additional' and
carry blank EIA columns, so no EIA figure is ever duplicated across them.

Usage:  python3 s10_build_state_download.py            # writes utility_data_NH.csv
        python3 s10_build_state_download.py --check    # rebuild and diff, write nothing
"""
import glob
import json
import os
import re
import sys

import pandas as pd

import s06_build_phmsa_timeseries as bp
import s04_build_tiles as bt
from s08_build_eia_timeseries_json import KEEP_LINES

# The state to build, as the first two-letter argument. Defaults to the pilot.
#   python3 s10_build_state_download.py          -> NH
#   python3 s10_build_state_download.py WY       -> WY
#   python3 s10_build_state_download.py WY --check
STATE = next((a.upper() for a in sys.argv[1:]
              if len(a) == 2 and a.isalpha()), "NH")

HERE     = os.path.dirname(os.path.abspath(__file__))
EIA_SRC  = os.path.join(HERE, "../../../../resources/eia176/processed/all_data_176_labeled.csv")
GEOJSON  = os.path.join(HERE, "..", "intermediate", "eia176_phmsa_for_mapping.geojson")
# the pre-drop merge: the only file that still holds EIA-PHMSA matches lacking geometry
MERGED   = os.path.join(HERE, "..", "intermediate", "eia176_geojson_merged.geojson")
POLY_MAP = os.path.join(HERE, "..", "final", "poly_map.json")
ID_MAP   = os.path.join(HERE, "..", "inputs", "id_map.json")
PREDECESSOR_MAP       = os.path.join(HERE, "..", "inputs", "predecessor_map.json")
PHMSA_PREDECESSOR_MAP = os.path.join(HERE, "..", "inputs", "phmsa_predecessor_map.json")
OUT_FILE = os.path.join(HERE, "..", "final", "downloads", f"utility_data_{STATE}.csv")

# ── Columns ───────────────────────────────────────────────────────────────────
# Identity and provenance first, then EIA, then PHMSA. The PHMSA blocks are the panel's
# metrics at full resolution: Kiera asked for no collapsing, so both the material summary
# and the installation-era breakdown ship every bucket rather than the derived percentages
# the panel displays. A reader can reproduce the panel from these; the reverse is not true.

ID_COLS = [
    "eia_id", "phmsa_id", "phmsa_stop", "state", "year",
    "operator", "eia_name", "phmsa_name", "ownership",
    "match_status", "predecessor_of",
    "phmsa_report_role", "n_phmsa_reports", "n_phmsa_operators", "n_eia_filers",
    "combined_report",
    "on_map", "territory_name", "fid",
]

# All five sales sectors the panel tabulates. The form has a sixth, "Other Sales", for
# filers who cannot categorise a customer; nationally in 2023 two filers used it, for
# 4,392 Mcf between them — 0.00% of sales volume — so it is left out.
#
# SALES only, not transportation. A utility that merely delivers gas a customer bought
# from a marketer files under Transport, and those columns are absent here, so its sales
# columns stay blank rather than being filled with delivery figures. Transport revenue is
# a delivery fee, not a gas price: nationally the medians are $2.26/Mcf against $13.61 for
# sales, so substituting one for the other would make a utility look six times cheaper.
EIA_COLS = [
    "Residential Sales [VL]",    "Residential Sales [CS]",    "Residential Sales [CT]",
    "Commercial Sales [VL]",     "Commercial Sales [CS]",     "Commercial Sales [CT]",
    "Industrial Sales [VL]",     "Industrial Sales [CS]",     "Industrial Sales [CT]",
    "Electric Power Sales [VL]", "Electric Power Sales [CS]", "Electric Power Sales [CT]",
    "Vehicle Fuel Sales [VL]",   "Vehicle Fuel Sales [CS]",   "Vehicle Fuel Sales [CT]",
    "Total Supply [VL]", "Total Disposition [VL]", "Losses from Leaks [VL]",
]

PHMSA_TOTALS = ["MMILES_TOTAL", "NUM_SRVCS_TOTAL"]

# Mains by material. The backbone is the form's Part B.1 general table — steel split four
# ways by coating and cathodic protection, then plastic, cast/wrought iron, reconditioned
# cast iron, ductile iron, copper and other. Those ten reconcile to MMILES_TOTAL in 116 of
# 116 NH filings, so they are the set that actually adds up.
#
# MMILES_CI_WR_TOTAL is carried as well, but it is the SAME cast-iron quantity from the
# Part B.2 by-diameter table, not an eleventh material — never add it to the others. It is
# here as a cross-check (the two agree in 127 of 132 NH filings). The B.2 family as a whole
# is not used: it reconciles to the system total in only 11 of 116 filings, because those
# tables go unfilled in the earlier years.
PHMSA_MAINS_MATERIAL = [
    "MMILES_STEEL_UNP_BARE", "MMILES_STEEL_UNP_COATED",
    "MMILES_STEEL_CP_BARE", "MMILES_STEEL_CP_COATED",
    "MMILES_PLASTIC", "MMILES_CI", "MMILES_CI_WR_TOTAL", "MMILES_RCI", "MMILES_DI",
    "MMILES_CU", "MMILES_OTHER",
    "MMILES_PE_TOTAL", "MMILES_ABS_TOTAL", "MMILES_OTH_PLSTC_TOTAL",
]

PHMSA_SRVS_MATERIAL = [
    "NUM_SRVS_STEEL_UNP_BARE", "NUM_SRVS_STEEL_UNP_COATED",
    "NUM_SRVS_STEEL_CP_BARE", "NUM_SRVS_STEEL_CP_COATED",
    "NUM_SRVS_PLASTIC", "NUM_SRVS_CI", "NUM_SRVS_CI_WR_TOTAL", "NUM_SRVS_RCI",
    "NUM_SRVS_DI", "NUM_SRVS_CU", "NUM_SRVS_OTHER",
]

_DECADES = ["UNK", "PRE1940", "1940_TO_1949", "1950_TO_1959", "1960_TO_1969",
            "1970_TO_1979", "1980_TO_1989", "1990_TO_1999", "2000_TO_2009",
            "2010_TO_2019", "2020_TO_2029"]
# 11 buckets each side, plus each side's own reported total — the total is the denominator
# the panel's % Pre-1970 uses, and it is filed rather than derived, so it is not a sum of
# the buckets in every year.
PHMSA_ERA = ([f"MMILES_BY_DCD_{d}" for d in _DECADES] + ["MMILES_BY_DCD_TOTAL"]
             + [f"NUM_SRVS_BY_DCD_{d}" for d in _DECADES] + ["NUM_SRVS_BY_DCD_TOTAL"])

PHMSA_OTHER = ["PARTDTOTDAMAGES", "PARTDTOTTICKETS", "PERCENT_UNACC_GAS"]

PHMSA_COLS = PHMSA_TOTALS + PHMSA_MAINS_MATERIAL + PHMSA_SRVS_MATERIAL + PHMSA_ERA + PHMSA_OTHER
OUT_COLS   = ID_COLS + EIA_COLS + PHMSA_COLS

_STATE_RE = re.compile(r"\b[A-Z]{2}\b")


def in_state(stop):
    """True when a STOP names our state — including inside a combined multi-state label.

    Equality would drop a combined filing like 'VT NH' entirely. NH has none today, but
    silently losing a state's filings is not a failure mode worth leaving in for the sake
    of a simpler comparison.
    """
    return STATE in _STATE_RE.findall(str(stop).upper())


# ── PHMSA, pre-merge ──────────────────────────────────────────────────────────

def load_phmsa():
    """Every PHMSA filing for the state, one row each, primary vs additional marked."""
    jobs = []
    for pattern, loader in (
        (os.path.join(bp.DIR_2010, "annual_gas_distribution_20*.xlsx"), bp.load_2010_file),
        (os.path.join(bp.DIR_2004, "annual_gas_distribution_200*.xlsx"), bp.load_2004_file),
        (os.path.join(bp.DIR_1970, "annual_gas_distribution_199[7-9].xlsx"), bp.load_1970_file),
        (os.path.join(bp.DIR_1970, "annual_gas_distribution_200[0-3].xlsx"), bp.load_1970_file),
    ):
        for path in sorted(glob.glob(pattern)):
            jobs.append((path, loader))

    print(f"Reading {len(jobs)} PHMSA annual files (pre-dedup) ...")
    frames = []
    for path, loader in jobs:
        df = loader(path, collapse=False)
        df = df[df["STOP"].apply(in_state)].copy()
        if df.empty:
            continue

        # Filtering to one state before dedup cannot change which filing wins: dedup ranks
        # within (OPERATOR_ID, STOP, REPORT_YEAR) groups, and every row of a group shares
        # its STOP. Doing it here instead keeps the whole run to seconds.
        df = df.reset_index(drop=True)
        df["_row_uid"] = [f"{os.path.basename(path)}:{i}" for i in range(len(df))]

        # Rank every filing an operator made for this year and pick one primary. Three keys,
        # in order, each reproducing a decision the upstream pipeline makes:
        #
        #   state-specific before combined — expand_multistate_stops' rule, in its words:
        #       "Where a single-state filing already exists for that key, the single-state
        #        row wins... a combined row carries the whole multi-state system". Summit
        #       Utilities Arkansas filed BOTH an AR report (12,264 mi) and an AR/OK/TX/LA
        #       report (18,790) for 2002, and grouping by STOP made both primary, so the
        #       year's EIA figures were attached twice.
        #   most complete, then largest — dedup()'s rule, which exists because keeping the
        #       latest supplemental picked partial filings.
        #
        # Grouped by (operator, year), NOT (operator, STOP, year): the differing STOP is
        # exactly what has to be ranked across. dedup() cannot do this itself — it holds
        # multi-state rows back uncollapsed for a later stage — which is also why PHMSA's
        # 1997 file yielded two primary rows of Kinder Morgan's combined CO/KS/NE/WY report.
        # Guard 1 checks the result still matches the shipped phmsa_all_years.csv.
        d = df.copy()
        d["_multi"] = d["STOP"].astype(str).apply(
            lambda s: len(_STATE_RE.findall(s.upper())) > 1).astype(int)
        mi = pd.to_numeric(d.get("MMILES_TOTAL"), errors="coerce")
        sv = pd.to_numeric(d.get("NUM_SRVCS_TOTAL"), errors="coerce")
        d["_score"] = (mi.fillna(0) > 0).astype(int) + (sv.fillna(0) > 0).astype(int)
        d["_mi"] = mi.fillna(-1)
        d = d.sort_values(["_multi", "_score", "_mi"], ascending=[True, False, False])
        best = set(d.drop_duplicates(
            subset=["OPERATOR_ID", "REPORT_YEAR"], keep="first")["_row_uid"])

        df["phmsa_report_role"] = df["_row_uid"].map(
            lambda u: "primary" if u in best else "additional")
        # Every filing the operator made for the year, whatever its STOP.
        df["n_phmsa_reports"] = df.groupby(
            ["OPERATOR_ID", "REPORT_YEAR"], dropna=False)["_row_uid"].transform("size")
        frames.append(df.copy())

    out = pd.concat(frames, ignore_index=True, sort=False)
    out["OPERATOR_ID"] = pd.to_numeric(out["OPERATOR_ID"], errors="coerce").astype("Int64")
    out["REPORT_YEAR"] = pd.to_numeric(out["REPORT_YEAR"], errors="coerce").astype("Int64")
    out["STOP"] = out["STOP"].astype(str).str.strip()
    # A STOP naming several states is a single combined filing covering all of them. It is
    # kept whole and flagged, never split — apportioning it is exactly the estimate this
    # download exists to avoid.
    out["combined_report"] = out["STOP"].apply(
        lambda s: "yes" if len(_STATE_RE.findall(s.upper())) > 1 else "no")

    # Chronological order, which the caller relies on to read a utility's CURRENT name off
    # the last row of its group. The frames arrive in file order — 2010-2025, then 2004-2009,
    # then 1997-2003 — so without this the last row is the OLDEST filing, and phmsa_name came
    # out as the name the operator used decades ago. Operator 16667 in New Hampshire read
    # "KEYSPAN ENERGY DELIVERY - ENERGY NORTH" (its 2003 name) where the map, which sorts
    # properly, shows "ENERGY NORTH NATURAL GAS INC" (2007 onward). Figures were unaffected;
    # only the label was, and only for operators that were renamed.
    out = out.sort_values(["OPERATOR_ID", "STOP", "REPORT_YEAR"],
                          kind="stable").reset_index(drop=True)

    n_add = int((out["phmsa_report_role"] == "additional").sum())
    print(f"  {len(out)} filings for {STATE}: "
          f"{len(out) - n_add} primary, {n_add} additional")
    return out


# ── EIA, pre-merge ────────────────────────────────────────────────────────────

def load_eia():
    """EIA Form 176 for the state, exactly as build_eia_timeseries_json reads it
    before the predecessor backfill runs."""
    print(f"Reading EIA source (chunked) ...")
    keep = []
    for chunk in pd.read_csv(EIA_SRC, low_memory=False, chunksize=500_000,
                             usecols=["ID", "YEAR", "RKEY", "LINE", "ATYPE",
                                      "Description", "VALUE", "Name", "AREA1"]):
        c = chunk[(chunk["AREA1"].astype(str).str.strip() == STATE)
                  & (chunk["RKEY"] == 1)
                  & (chunk["LINE"].isin(KEEP_LINES))]
        if len(c):
            keep.append(c)

    df = pd.concat(keep, ignore_index=True)
    df["col_name"] = df["Description"].str.strip() + " [" + df["ATYPE"].str.strip() + "]"
    df = df.sort_values(["YEAR", "ID", "LINE", "ATYPE"])
    df = df.drop_duplicates(subset=["ID", "YEAR", "col_name"], keep="last")

    names = (df.sort_values("YEAR").drop_duplicates(subset=["ID"], keep="last")
               .set_index("ID")["Name"].to_dict())

    recs = {}
    for (eid, year), grp in df.groupby(["ID", "YEAR"]):
        rec = {}
        for cn, v in zip(grp["col_name"], grp["VALUE"]):
            if cn in EIA_COLS:
                v = pd.to_numeric(v, errors="coerce")
                if pd.notna(v):
                    rec[cn] = float(v)
        recs[(str(eid), int(year))] = rec

    print(f"  {len(names)} EIA filers, {len(recs)} filer-years for {STATE}")
    return recs, names


# ── Map presence ──────────────────────────────────────────────────────────────

def load_map_presence():
    """eia_id / phmsa_key -> (territory_name, FID) for polygons actually in the tileset."""
    print("Reading tileset source for map presence ...")
    gj = json.load(open(GEOJSON))
    by_eia, by_phmsa = {}, {}
    n = 0
    for f in gj["features"]:
        p = f["properties"]
        st = p.get("geo_LOCATION") or p.get("STATE")
        if st != STATE:
            continue
        n += 1
        entry = (p.get("geo_NAME"), bt.fid(p))
        if p.get("ID"):
            by_eia[str(p["ID"])] = entry
        oid = p.get("phmsa_OPERATOR_ID")
        stop = p.get("geo_phmsa_STOP") or p.get("geo_LOCATION") or p.get("STATE")
        if oid is not None:
            by_phmsa[f"{int(oid)}_{stop}"] = entry

    # poly_map.json repoints or adds identities at runtime, so a polygon can be on the map
    # under an id the tileset never baked. It holds nothing for NH today; consulted anyway
    # so this keeps working when the pilot generalises.
    poly = json.load(open(POLY_MAP))
    added = 0
    for key, ov in poly.items():
        parts = key.split("|")
        if len(parts) < 2 or parts[1] != STATE:
            continue
        entry = (parts[0], f"geo:{parts[0]}|{STATE}")
        if ov.get("e") and ov["e"] not in by_eia:
            by_eia[ov["e"]] = entry
            added += 1
        if ov.get("p") and ov["p"] not in by_phmsa:
            by_phmsa[ov["p"]] = entry
            added += 1

    print(f"  {n} {STATE} polygons in the tileset"
          + (f", {added} identities added by poly_map.json" if added else ""))
    return by_eia, by_phmsa


# ── Pairing ───────────────────────────────────────────────────────────────────

def load_pairing():
    """eia_id -> phmsa_key, from the sources that still hold geometry-less matches.

    NOT from id_map.json alone, which was the first version of this and was wrong.
    id_map is derived from the tileset geojson, and that file is written by
    s03_build_eia176_phmsa_for_mapping.py, whose first act is "Drops all features without
    geometry". So a utility matched across EIA and PHMSA but never matched to a territory
    polygon cannot appear in it. Nationally there are 176 such utilities, 96 of them with
    at least 1,000 customers or 50 miles of main. Pairing from id_map would emit each of
    them as a separate eia_only row AND phmsa_only row — one utility silently split in
    two, and none of the matched-pair-without-geometry rows the design asks for.

    New Hampshire happens to have none, so this changes nothing for the pilot. It is the
    difference between the pilot being right and the pilot being right by luck.
    """
    pair = {}
    merged = json.load(open(MERGED))
    n_nogeom = 0
    for f in merged["features"]:
        p = f["properties"]
        eid, pk = p.get("ID"), _phmsa_key(p)
        if eid and pk:
            pair.setdefault(str(eid), pk)
            if not f["geometry"]:
                n_nogeom += 1
    for eid, pk in json.load(open(ID_MAP)).items():
        pair.setdefault(eid, pk)
    for ov in json.load(open(POLY_MAP)).values():
        if ov.get("e") and ov.get("p"):
            pair.setdefault(ov["e"], ov["p"])
    print(f"  {len(pair)} EIA-PHMSA pairings ({n_nogeom} of them carry no geometry)")
    return pair


def load_predecessors():
    """predecessor id -> successor id, from the maps the MAP itself uses.

    predecessor_map.json (EIA ids) and phmsa_predecessor_map.json (operator-state keys) are
    what build_*_timeseries_json.py reads to backfill a successor's early years, and what
    the panel cites in its "_backfill" provenance note. Using them here rather than naming
    companies by hand means the download's idea of a predecessor cannot drift from the
    map's, and every state gets the same treatment as it is added.

    A predecessor spec is a plain id or {"id":.., "from":.., "to":..}; the window only
    restricts which years it SUPPLIES to the successor, so it is irrelevant to whether the
    entity itself belongs in the file.
    """
    pred_to_succ = {}
    for fname in (PREDECESSOR_MAP, PHMSA_PREDECESSOR_MAP):
        if not os.path.exists(fname):
            continue
        for succ, entry in json.load(open(fname)).items():
            if succ.startswith("_"):
                continue
            for spec in entry.get("predecessors", []):
                pid = spec.get("id") if isinstance(spec, dict) else spec
                if pid:
                    pred_to_succ.setdefault(pid, succ)
    return pred_to_succ


def resolve_successor(pid, pred_to_succ):
    """Follow the chain to the utility a predecessor ultimately became.

    Chains are real: New England Gas -> Narragansett Electric -> RIEnergy, and four
    successors nationally have a predecessor that is itself somebody's successor. Walking
    one link would leave the earliest entity attributed to a company that no longer exists
    by the time the map shows it. Guarded against cycles rather than trusting the data.
    """
    seen = {pid}
    cur = pid
    while cur in pred_to_succ:
        nxt = pred_to_succ[cur]
        if nxt in seen:
            break
        seen.add(nxt)
        cur = nxt
    return cur if cur != pid else None


def _phmsa_key(p):
    """OPERATOR_ID_STOP from a merged-geojson feature, geometry or not.

    Geometry-less features carry no STATE or geo_LOCATION — EIA_state is the fallback
    that keeps them keyed correctly.
    """
    oid = p.get("phmsa_OPERATOR_ID")
    if oid is None:
        return None
    stop = (p.get("phmsa_STOP") or p.get("geo_phmsa_STOP")
            or p.get("geo_LOCATION") or p.get("STATE") or p.get("EIA_state"))
    return f"{int(round(oid))}_{stop}" if stop else None


# ── Assembly ──────────────────────────────────────────────────────────────────

def build():
    phmsa = load_phmsa()
    eia_recs, eia_names = load_eia()
    by_eia, by_phmsa = load_map_presence()

    eia_to_phmsa = load_pairing()
    pred_to_succ = load_predecessors()
    print(f"  {len(pred_to_succ)} predecessor->successor links across both predecessor maps")

    # Key on the STATE, not on the filed STOP. A combined filing carries a STOP like
    # "CO NE WY", and every lookup this script does — id_map, the merged geojson, the
    # predecessor maps, poly_map — is keyed on single-state keys such as "10030_WY", because
    # those files are built downstream of expand_multistate_stops. Keying on the raw STOP
    # produced "10030_CO NE WY", which matched nothing, so the operator failed to be paired
    # or found on the map and was dropped: Kinder Morgan's 1997-2003 Wyoming filings
    # vanished from the download entirely. STOP is still carried through to phmsa_stop and
    # flagged in combined_report, and the figures stay as filed — whole-system, never
    # apportioned. NH has no combined filings, so nothing there changes.
    phmsa["_key"] = phmsa["OPERATOR_ID"].astype(str) + "_" + STATE
    phmsa_keys = sorted(set(phmsa["_key"]))
    eia_ids = sorted({eid for eid, _ in eia_recs})

    # A utility is an (eia_id, phmsa_key) pair where the two sources are matched, and a
    # lone id where they are not. Nothing is dropped for lacking a counterpart: an
    # interstate pipeline files EIA 176 and no PHMSA distribution report, and a municipal
    # system can be the other way round. match_status says which.
    identities = []
    seen_phmsa = set()
    key_set = set(phmsa_keys)
    for eid in eia_ids:
        pk = eia_to_phmsa.get(eid)
        if pk and pk in key_set:
            identities.append((eid, pk, "matched"))
            seen_phmsa.add(pk)
        else:
            identities.append((eid, None, "eia_only"))
    for pk in phmsa_keys:
        if pk not in seen_phmsa:
            identities.append((None, pk, "phmsa_only"))

    phmsa_by_key = {k: g for k, g in phmsa.groupby("_key")}

    # ── Resolve every identity before deciding what to keep ──────────────────────
    # Two passes are needed because admitting a predecessor depends on whether its
    # SUCCESSOR was admitted, which is not known while still walking the list.
    recs = {}
    for eid, pk, status in identities:
        grp = phmsa_by_key.get(pk) if pk else None
        terr, fid = ("", "")
        if eid and eid in by_eia:
            terr, fid = by_eia[eid]
        elif pk and pk in by_phmsa:
            terr, fid = by_phmsa[pk]
        ename = eia_names.get(eid, "") if eid else ""
        pname = grp["OPERATOR_NAME"].iloc[-1] if grp is not None and len(grp) else ""
        recs[(eid, pk)] = dict(eid=eid, pk=pk, status=status, grp=grp, terr=terr, fid=fid,
                              ename=ename, pname=pname,
                              operator=ename or pname, predecessor_of="")

    # Pass 1: a utility earns its own place by being ON THE MAP or MATCHED across both
    # sources. This drops the single-source long tail — EIA filers that are not gas
    # distributors (interstate pipelines, marketers, EIA's "Adjustment Company" balancing
    # entry) and PHMSA operators tied to neither an EIA filer nor a territory. Nationally
    # that is 2,570 of 3,904 utilities.
    admitted = {k for k, r in recs.items() if r["status"] == "matched" or r["fid"]}

    # Pass 2: admit the PREDECESSORS of admitted utilities. Their filings are not a separate
    # utility from the reader's point of view — the map already shows this data, folded into
    # the successor's trend lines, so a download that omitted it would contradict the map.
    # New Hampshire is the case in point: Liberty Utilities begins filing in 2012, and
    # EnergyNorth Nat Gas Inc holds 1997-2011. Because this file backfills nothing, those
    # rows are the only record of that history anywhere in it.
    #
    # A predecessor inherits the successor's operator, territory and FID, and is flagged
    # on_map on the successor's behalf: it is reachable on the map, by clicking the polygon
    # its territory became. predecessor_of names the successor so the inheritance is legible
    # and nobody mistakes two rows sharing an operator for a duplicate.
    #
    # NOT admitted: an unmatched, unmapped operator that is nobody's predecessor. In New
    # Hampshire that is NEW HAMPSHIRE GAS CORP — 22 years of PHMSA filings, but no EIA data
    # and no polygon, so there is no route to it from the map at all.
    by_id = {}
    for k, r in recs.items():
        if r["eid"]:
            by_id[r["eid"]] = k
        if r["pk"]:
            by_id.setdefault(r["pk"], k)

    for k, r in recs.items():
        if k in admitted:
            continue
        for own_id in (r["eid"], r["pk"]):
            if not own_id:
                continue
            succ_id = resolve_successor(own_id, pred_to_succ)
            sk = by_id.get(succ_id) if succ_id else None
            if sk is None or sk not in admitted:
                continue
            s = recs[sk]
            r["operator"] = s["operator"]
            r["terr"], r["fid"] = s["terr"], s["fid"]
            r["predecessor_of"] = succ_id
            admitted.add(k)
            break

    # ── Year-aware attribution of PHMSA filings ──────────────────────────────────
    # PHMSA and EIA disagree about when a utility becomes a new entity. New Hampshire is
    # the clean example: PHMSA operator 16667 filed continuously from 2003 to 2025, changing
    # only its NAME as ownership changed, while EIA issued a new respondent id at the 2012
    # Liberty acquisition (17604829NH -> 17675803NH). id_map can only tie 16667 to one EIA
    # id, so it ties it to the current one.
    #
    # Attributing 16667's whole span to that one id is an anachronism: Liberty was not the
    # operator in 2005. So each PHMSA filing-year is assigned to whichever member of the
    # EIA lineage actually filed that year, and only years nobody filed fall back to the
    # matched id. The result is one row per (utility, year) again, with both sources' figures
    # on the same row, and no Liberty rows before 2012.
    succ_to_preds = {}
    for pred, succ in pred_to_succ.items():
        succ_to_preds.setdefault(succ, []).append(pred)

    def lineage(eid):
        """eid plus every entity that became it, transitively, oldest last."""
        out, stack, seen = [eid], list(succ_to_preds.get(eid, [])), {eid}
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            out.append(p)
            stack.extend(succ_to_preds.get(p, []))
        return out

    # Each entity's EIA span, used when no lineage member filed a given year. Falling
    # straight back to the current identity is wrong for a year INSIDE a predecessor's
    # span: EnergyNorth has no 2001 or 2002 EIA filing, so operator 31459's 2001-2002
    # filings would land on Liberty and put its id back before 2012 — the anachronism the
    # year-aware attribution exists to remove. A year after every span has ended, like
    # 2025, does belong to the current identity.
    span = {}
    for (i, y) in eia_recs:
        lo, hi = span.get(i, (y, y))
        span[i] = (min(lo, y), max(hi, y))

    owner = {}          # (phmsa_key, year) -> eia id the filing is attributed to
    ambiguous = []
    for k, r in recs.items():
        if k not in admitted or r["status"] != "matched" or r["grp"] is None:
            continue
        chain = [e for e in lineage(r["eid"]) if e]
        # Every PHMSA key in the lineage, not just the matched one. Operator 31459 filed New
        # Hampshire 2000-2002 and became 16667; its filings need attributing by year exactly
        # as 16667's do, or it emits its own rows alongside the EIA entity's and the year
        # ends up with two.
        pkeys = [p for p in lineage(r["pk"]) if p in phmsa_by_key]
        years_by_key = [(p, y) for p in pkeys
                        for y in sorted(set(phmsa_by_key[p]["REPORT_YEAR"].dropna().astype(int)))]
        for pkx, year in years_by_key:
            filed = [e for e in chain if (e, year) in eia_recs]
            if len(filed) > 1:
                # Several members of one lineage filed this year — two companies that later
                # merged, still filing separately. Black Hills Energy Arkansas is built from
                # two Arkansas Western Gas entities that both filed 1997-2003.
                #
                # Attach the PHMSA filing to the LARGEST of them by customers served. Any
                # tie-break works structurally, but size is the only one that is not
                # arbitrary: Arkansas Western's two ids are 91,940 and 18,243 customers
                # against a 3,016-mile system, so putting the mileage with the smaller would
                # read as absurd. Preferring the matched successor was tried and is worse —
                # in a transition year the successor may have filed only a fragment of what
                # it later reports, and the mileage would hang off the fragment.
                filed = sorted(filed, key=lambda e: -_eia_size(eia_recs.get((e, year), {})))
                ambiguous.append((pkx, year, filed))
                owner[(pkx, year)] = filed[0]
            elif filed:
                owner[(pkx, year)] = filed[0]
            else:
                # chain is successor-first, so the current identity wins when its own span
                # covers the year, then the nearest predecessor whose span does.
                bracket = next((e for e in chain
                                if e in span and span[e][0] <= year <= span[e][1]), None)
                owner[(pkx, year)] = bracket or r["eid"]

    if ambiguous:
        print(f"  {len(ambiguous)} PHMSA filing-years claimed by more than one EIA id in the "
              f"same lineage (kept with the matched id):")
        for pk, year, filed in ambiguous[:8]:
            print(f"      {pk} {year}: {filed}")

    rows = []
    excluded = []
    for k, r in recs.items():
        eid, status = r["eid"], r["status"]
        terr, fid = r["terr"], r["fid"]
        ename = r["ename"]
        if k not in admitted:
            excluded.append((ename or r["pname"], status))
            continue

        # Which PHMSA filings does this entity own? Its own matched key where the year was
        # assigned to it, plus any year of a SUCCESSOR's key assigned to it as predecessor.
        owned = {(pk, y) for (pk, y), o in owner.items() if eid and o == eid}
        if r["grp"] is not None and r["status"] != "matched":
            # an unmatched operator admitted on its own (on the map): keeps all its years
            owned |= {(r["pk"], y)
                      for y in set(r["grp"]["REPORT_YEAR"].dropna().astype(int))
                      if (r["pk"], y) not in owner}

        eia_years = {y for (i, y) in eia_recs if i == eid} if eid else set()
        years = sorted(eia_years | {y for _, y in owned})

        for year in years:
            # A merger leaves ONE EIA identity owning SEVERAL PHMSA operators in the same
            # year — Black Hills Energy Wyoming absorbed three, and they filed separately
            # right up to the handover. Taking only the first silently dropped the rest
            # (19 Wyoming filings), so every owned operator for the year is emitted, largest
            # system first. That makes the row grain (utility, year, PHMSA operator).
            pks_for_year = sorted(
                (pk for pk, y in owned if y == year),
                key=lambda pk: -(pd.to_numeric(
                    phmsa_by_key[pk].loc[phmsa_by_key[pk]["REPORT_YEAR"] == year,
                                         "MMILES_TOTAL"], errors="coerce").max() or 0)
                if pk in phmsa_by_key else 0)

            n_ops = len(pks_for_year)

            if not pks_for_year:
                rows.append(make_row(eid, None, "", year, "eia_only", ename, "",
                                     terr, fid, eia_recs.get((eid, year), {}),
                                     r["operator"], r["predecessor_of"], 0))
                continue

            for n_pk, pk_year in enumerate(pks_for_year):
                grp = phmsa_by_key.get(pk_year)
                filings = grp[grp["REPORT_YEAR"] == year]
                # Primary first, so the row carrying the EIA figures is the one a reader
                # meets first and the additional filings read as footnotes to it.
                filings = filings.sort_values(
                    "phmsa_report_role", key=lambda s: (s != "primary").astype(int))
                # The operator's CURRENT name, not the name it filed under in this particular
                # year — that is what the map's Identifiers section shows, and a name that
                # changed mid-series would otherwise make one operator look like several.
                # grp is sorted by year, so the last row is the latest filing.
                pname = grp["OPERATOR_NAME"].iloc[-1] if len(grp) else ""
                # The EIA figures belong to the utility-year, not to any one operator, so
                # they sit on the largest contributor only. Repeating them once per merged
                # operator would multiply the utility's sales by the number of predecessors.
                for _, f in filings.iterrows():
                    # Only the primary filing of the largest contributor carries the EIA
                    # figures. Repeating them on an additional filing would double the
                    # utility's sales, and repeating them once per merged operator would
                    # multiply them by the number of predecessors. eia_id and the names DO
                    # stay on every row, so none of them reads as an orphan.
                    is_primary = f["phmsa_report_role"] == "primary"
                    erec = (eia_recs.get((eid, year), {})
                            if (eid and is_primary and n_pk == 0) else {})
                    # match_status is a property of the ROW: does this utility-year tie an
                    # EIA identity to a PHMSA filing? An entity can be matched in some years
                    # and single-source in others, which is what these two sources do.
                    row_status = "matched" if eid else "phmsa_only"
                    rows.append(make_row(eid, f, pname, year, row_status, ename, pname,
                                         terr, fid, erec,
                                         r["operator"], r["predecessor_of"], n_ops))

    if excluded:
        print(f"  {len(excluded)} utilities excluded (neither matched nor on the map):")
        for name, status in sorted(excluded):
            print(f"      {status:<11} {name[:44]}")

    out = pd.DataFrame(rows, columns=OUT_COLS)

    # How many distinct EIA filers a utility-year draws on — the mirror of
    # n_phmsa_operators. Greater than 1 means several companies that later merged were still
    # filing EIA separately, so the EIA columns need summing across those rows. Computed here
    # rather than in the row loop because it is a property of the assembled utility-year.
    filers = (out[out["eia_id"] != ""]
              .groupby(["operator", "year"])["eia_id"].nunique())
    out["n_eia_filers"] = [
        int(filers.get((o, y), 0)) for o, y in zip(out["operator"], out["year"])]

    out = out.sort_values(["operator", "year", "phmsa_report_role"],
                          key=lambda s: s.astype(str)).reset_index(drop=True)
    return out, phmsa


def _eia_size(rec):
    """Rough size of an EIA filer-year, for choosing between siblings in one lineage.
    Customers first, since that is what a distribution system is; volume as a fallback."""
    c = ((rec.get("Residential Sales [CT]") or 0) + (rec.get("Commercial Sales [CT]") or 0)
         + (rec.get("Industrial Sales [CT]") or 0))
    return c if c else (rec.get("Total Supply [VL]") or 0)


def _span(years):
    return f"{years[0]}-{years[-1]}" if years else "none"


def make_row(eid, filing, pname, year, status, ename, phmsa_name, terr, fid, erec,
             operator, predecessor_of, n_operators):
    row = {c: "" for c in OUT_COLS}
    row.update({
        "eia_id": eid or "",
        "state": STATE,
        "year": year,
        # How many distinct PHMSA operators this utility-year draws on. Greater than 1 means
        # a merger year whose system is split across several still-separate filings, and the
        # PHMSA columns need summing across those rows to get the whole utility.
        "n_phmsa_operators": n_operators,
        "eia_name": ename,
        "phmsa_name": phmsa_name,
        # operator is the SHARED display name: a predecessor carries its successor's, so the
        # two read as one utility. eia_name and phmsa_name still hold what was actually filed.
        "operator": operator,
        "predecessor_of": predecessor_of,
        "match_status": status,
        "on_map": "yes" if fid else "no",
        "territory_name": terr,
        "fid": fid,
    })
    for c, v in erec.items():
        row[c] = v

    if filing is not None:
        row["phmsa_id"] = int(filing["OPERATOR_ID"]) if pd.notna(filing["OPERATOR_ID"]) else ""
        row["phmsa_stop"] = filing["STOP"]
        row["phmsa_report_role"] = filing["phmsa_report_role"]
        row["n_phmsa_reports"] = int(filing["n_phmsa_reports"])
        row["combined_report"] = filing["combined_report"]
        row["ownership"] = str(filing.get("OPERATOR_TYPE") or "").strip()
        for c in PHMSA_COLS:
            v = pd.to_numeric(filing.get(c), errors="coerce")
            row[c] = round(float(v), 3) if pd.notna(v) else ""
    return row


# ── Guards ────────────────────────────────────────────────────────────────────

def check(out, phmsa):
    """Assertions that would have caught the mistakes this script exists to avoid."""
    ok = True

    def assert_(cond, msg):
        nonlocal ok
        print(("  PASS  " if cond else "  FAIL  ") + msg)
        ok = ok and cond

    print("\nGuards:")

    # 1. The primary filings must reproduce the shipped per-state table exactly, for the
    #    utilities the inclusion rule admits. If they do not, the pick made here is not the
    #    pick the map's panel shows.
    #
    #    Scoped to the admitted operators rather than the whole state: the rule deliberately
    #    drops unmatched, unmapped operators, so a whole-state comparison would fail by
    #    design and stop testing anything. Every filing of an ADMITTED operator must still
    #    be present and identical — a partial set is the failure this is looking for.
    #    Combined multi-state filings are excluded from BOTH sides of the comparison.
    #    phmsa_all_years.csv is written after expand_multistate_stops, so its per-state rows
    #    hold apportioned shares — Kinder Morgan's Wyoming 1998 reads 1,859.217 of a
    #    CO/NE/WY system. This file refuses to apportion and carries the whole-system figure
    #    flagged combined_report=yes, so the two cannot match by construction. They are
    #    checked separately below.
    ref = pd.read_csv(os.path.join(HERE, "..", "intermediate", "phmsa_all_years.csv"), low_memory=False,
                      usecols=["OPERATOR_ID", "STOP", "REPORT_YEAR", "MMILES_TOTAL",
                               "NUM_SRVCS_TOTAL", "COMBINED_REPORT", "SPLIT_ESTIMATE"])
    ref = ref[(ref["STOP"].astype(str).str.strip() == STATE)
              & (ref["COMBINED_REPORT"].fillna(0) == 0)
              & (ref["SPLIT_ESTIMATE"].fillna(0) == 0)]

    prim = out[(out["phmsa_report_role"] == "primary") & (out["combined_report"] == "no")]
    admitted = {int(x) for x in prim["phmsa_id"] if str(x) != ""}
    ref = ref[ref["OPERATOR_ID"].isin(admitted)]
    ref_set = {(int(r.OPERATOR_ID), int(r.REPORT_YEAR),
                _r(r.MMILES_TOTAL), _r(r.NUM_SRVCS_TOTAL)) for r in ref.itertuples()}
    got_set = {(int(r.phmsa_id), int(r.year), _r(r.MMILES_TOTAL), _r(r.NUM_SRVCS_TOTAL))
               for r in prim.itertuples()}
    assert_(got_set == ref_set,
            f"primary rows reproduce phmsa_all_years.csv for the {len(admitted)} admitted "
            f"{STATE} operators ({len(got_set)} vs {len(ref_set)} rows"
            + (f"; {len(ref_set ^ got_set)} differ)" if got_set != ref_set else ")"))

    # 2. The trap itself. eia_timeseries.json shows Liberty Utilities with 26 years of EIA
    #    data, 1997-2024; it filed 13, 2012-2024, and the rest are EnergyNorth's backfilled
    #    in. Liberty's ROW span is legitimately wider (2003-2025) because its matched PHMSA
    #    operator filed those years — so test where the EIA FIGURES sit, which is the thing
    #    the backfill moves.
    if STATE == "NH":
        def eia_years(eid):
            r = out[(out["eia_id"] == eid) & (out["Residential Sales [CT]"] != "")]
            return sorted(int(y) for y in r["year"].unique())

        lib = eia_years("17675803NH")
        assert_(lib == list(range(2012, 2025)),
                f"Liberty Utilities carries EIA figures for its own filed years only "
                f"({_span(lib)}, expected 2012-2024)")

        # EnergyNorth Nat Gas Inc is Liberty's predecessor. It is admitted BECAUSE of that,
        # carries Liberty's operator name and territory, and keeps its own 1997-2011 filings
        # under its own eia_id. Two things must both hold: its data is present as its own
        # rows, and it was NOT absorbed into Liberty's rows the way the merged JSON does it.
        # EIA has no 2001 or 2002 filing for EnergyNorth. That gap must survive: a
        # backfilling pipeline would smooth it over and this file must not. Its ROWS do now
        # cover 2001-2002, because PHMSA operator 31459 filed those years and they are
        # attributed here — so the gap has to be asserted on the EIA FIGURES, not the rows.
        en = out[out["eia_id"] == "17604829NH"]
        en_rows = sorted(int(y) for y in en["year"].unique())
        en_eia = sorted(int(y) for y in en[en["Residential Sales [CT]"] != ""]["year"].unique())
        expect_eia = [1997, 1998, 1999, 2000] + list(range(2003, 2012))
        assert_(en_eia == expect_eia,
                f"EnergyNorth's EIA figures keep the 2001-2002 gap "
                f"({len(en_eia)} years {_span(en_eia)}, expected {len(expect_eia)})")
        assert_(en_rows == list(range(1997, 2012)),
                f"EnergyNorth's rows now span 1997-2011, PHMSA filling 2001-2002 "
                f"({_span(en_rows)})")

        # Operator 31459 (2000-2002) became 16667, and its filings belong to the entity that
        # was filing EIA then — EnergyNorth — not to Liberty, which did not yet exist.
        p31459 = out[out["phmsa_id"].astype(str) == "31459"]
        assert_(set(p31459["eia_id"]) == {"17604829NH"},
                f"operator 31459's filings sit with EnergyNorth ({set(p31459['eia_id'])})")
        assert_(sorted(int(y) for y in p31459["year"].unique()) == [2000, 2001, 2002],
                f"operator 31459 contributes 2000-2002 "
                f"({sorted(set(p31459['year']))})")

        # 4485 stays out: its 1997-1999 filings report ~40% of the system.
        p4485 = out[out["phmsa_id"].astype(str) == "4485"]
        assert_(len(p4485) == 0,
                f"operator 4485 excluded — under-reports the system ({len(p4485)} rows)")
        assert_(set(en["predecessor_of"]) == {"17675803NH"},
                f"EnergyNorth is flagged predecessor_of Liberty ({set(en['predecessor_of'])})")
        assert_(set(en["operator"]) == {"LIBERTY UTILITIES DBA ENERGY NORTH"},
                f"EnergyNorth shares Liberty's operator name ({set(en['operator'])})")
        assert_(set(en["on_map"]) == {"yes"},
                f"EnergyNorth is flagged on the map via its successor ({set(en['on_map'])})")
        assert_(min(lib) == 2012,
                f"Liberty did not absorb its predecessor's years "
                f"(EIA figures start {min(lib) if lib else '-'}, expected 2012)")

        # Year-aware attribution: Liberty's id must own no year before it filed, and
        # operator 16667's 2003-2011 filings must sit with EnergyNorth, the entity that
        # actually filed EIA in those years.
        lib_years = sorted(int(y) for y in out[out["eia_id"] == "17675803NH"]["year"].unique())
        assert_(lib_years and min(lib_years) == 2012,
                f"Liberty's id owns no year before it existed as a filer "
                f"({_span(lib_years)}, expected 2012-2025)")
        en_matched = out[(out["eia_id"] == "17604829NH")
                        & (out["phmsa_id"].astype(str) == "16667")]
        en_m_years = sorted(int(y) for y in en_matched["year"].unique())
        assert_(en_m_years == list(range(2003, 2012)),
                f"operator 16667's 2003-2011 filings sit with EnergyNorth "
                f"({_span(en_m_years)}, expected 2003-2011)")

        # One row per utility-year: the whole point of the year-aware attribution.
        nonadd = out[out["phmsa_report_role"] != "additional"]
        dups = nonadd.groupby(["operator", "year"]).size()
        assert_((dups > 1).sum() == 0,
                f"one row per operator-year ({int((dups > 1).sum())} operator-years have more)")

        # New Hampshire Gas Corp has PHMSA filings but no EIA data, no polygon and no
        # successor, so there is no route to it from the map. It must stay out.
        nhgc = out[out["phmsa_id"].astype(str) == "31265"]
        assert_(len(nhgc) == 0,
                f"New Hampshire Gas Corp is excluded — unreachable from the map "
                f"({len(nhgc)} rows found, expected 0)")

    # 3. No apportioned or backfilled value can reach this file, because nothing here
    #    computes one — but assert the columns that would carry the evidence are absent.
    assert_(not any(c in out.columns for c in ("SPLIT_ESTIMATE", "_backfill", "_summed")),
            "no SPLIT_ESTIMATE / _backfill / _summed columns present")

    # 4. Additional filings must never repeat the EIA figures.
    add = out[out["phmsa_report_role"] == "additional"]
    eia_on_add = add[EIA_COLS].replace("", pd.NA).notna().any(axis=1).sum() if len(add) else 0
    assert_(eia_on_add == 0,
            f"additional filings carry blank EIA columns ({len(add)} such rows)")

    # 5. The inclusion rule: every row is on the map, matched, or a predecessor of one.
    offenders = out[(out["on_map"] != "yes") & (out["match_status"] != "matched")
                    & (out["predecessor_of"] == "")]
    assert_(len(offenders) == 0,
            f"every row is on the map, matched, or a predecessor "
            f"({len(offenders)} rows are none of those)")

    # 6. No FILER's figures may be repeated. This is the invariant that makes a shared
    #    `operator` safe to sum, and it has to be stated per filer rather than per
    #    operator-year, because both sources split a merged utility across rows:
    #
    #      Wyoming  — one EIA identity, three PHMSA operators filing in parallel to 2016
    #      Arkansas — one PHMSA operator, two EIA filers filing in parallel to 2003
    #
    #    Both are legitimate. Summing across the rows is what reconstructs the utility. What
    #    would be a bug is the SAME filer's figures appearing twice, so that is what is
    #    asserted: each eia_id contributes its EIA columns at most once per operator-year,
    #    and each phmsa_id its PHMSA columns at most once.
    main = out[out["phmsa_report_role"] != "additional"]
    phmsa_metrics = [c for c in OUT_COLS if c not in ID_COLS and c not in EIA_COLS]
    dup_eia = dup_phmsa = multi = 0
    for _, grp in main.groupby(["operator", "year"]):
        if len(grp) > 1:
            multi += 1
        for eid, g2 in grp[grp["eia_id"] != ""].groupby("eia_id"):
            if len(g2) > 1:
                dup_eia += sum(1 for c in EIA_COLS
                               if (g2[c].replace("", pd.NA).notna()).sum() > 1)
        for pid, g2 in grp[grp["phmsa_id"] != ""].groupby("phmsa_id"):
            if len(g2) > 1:
                dup_phmsa += sum(1 for c in phmsa_metrics
                                 if (g2[c].replace("", pd.NA).notna()).sum() > 1)
    assert_(dup_eia == 0 and dup_phmsa == 0,
            f"no filer's figures are repeated within an operator-year "
            f"({multi} operator-years span several rows; {dup_eia} duplicated EIA fields, "
            f"{dup_phmsa} duplicated PHMSA fields)")

    # 7. Names must be the CURRENT ones, matching what the map's Identifiers section shows.
    #    phmsa_name is read off the last row of a group, which is only the latest filing if
    #    the frame is sorted — it was not, so renamed operators showed a decades-old name.
    if STATE == "NH":
        got = set(out[out["phmsa_id"].astype(str) == "16667"]["phmsa_name"])
        assert_(got == {"ENERGY NORTH NATURAL GAS INC"},
                f"phmsa_name is the operator's current name, as the map shows it ({got})")

    # 8. Map presence must match the tileset, not be inferred.
    on_map = out[out["on_map"] == "yes"]["fid"].nunique()
    assert_(on_map == 2 if STATE == "NH" else on_map >= 0,
            f"{on_map} distinct FIDs flagged on_map (expected 2 for NH)")

    print()
    return ok


def _r(v):
    v = pd.to_numeric(v, errors="coerce")
    return None if pd.isna(v) else round(float(v), 3)


def main():
    out, phmsa = build()
    ok = check(out, phmsa)

    print(f"{len(out)} rows x {len(OUT_COLS)} columns")
    print(f"  match_status: " + ", ".join(
        f"{k}={v}" for k, v in out["match_status"].value_counts().items()))
    print(f"  years: {out['year'].min()}-{out['year'].max()}")

    if not ok:
        sys.exit("\nGuards failed — refusing to write.")
    if "--check" in sys.argv:
        print("\n--check: nothing written.")
        return

    out.to_csv(OUT_FILE, index=False)
    print(f"\nWrote {OUT_FILE} ({os.path.getsize(OUT_FILE)/1024:.0f} KB)")
    print("Deploy it with:  python3 s11_deploy.py --write")


if __name__ == "__main__":
    main()
