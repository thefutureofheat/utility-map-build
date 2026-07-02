"""
build_phmsa_timeseries.py

Consolidates PHMSA annual gas distribution reports from 1997–2024 into a
single long-format CSV with one row per (OPERATOR_ID, STOP, REPORT_YEAR).

Sources
-------
  annual_gas_distribution_2010_present/  – xlsx, header row 2, long col names
  annual_gas_distribution_2004_2009/     – xlsx, header row 0, short coded names
  annual_gas_distribution_1970_2003/     – xlsx, header row 0, short coded names
                                           (same schema as 2004–2009 with minor
                                           differences: OPID not OPERATOR_ID,
                                           column name whitespace, leak suffix "1")

Output
------
  ../../all_ng_data/processed/phmsa_all_years.csv

Column naming
-------------
All columns are standardized to the 2010+ naming convention
(e.g. MMILES_STEEL_UNP_BARE, MMILES_BY_DCD_PRE1940, KNOWN_LEAKS).

Deduplication
-------------
Within each year, an operator may file multiple reports (initial +
supplementals) and appear across multiple COMMODITY types.  We keep
only Natural Gas (2010+) and resolve supplemental revisions by keeping
the row with the highest SUPPLEMENTAL_NUMBER per (OPERATOR_ID, STOP, YEAR).

Column-mapping validation (2009 vs 2010)
-----------------------------------------
Confirmed by cross-checking Atlanta Gas Light Co (ID=792, GA):
  B1M_3=59  → MMILES_STEEL_CP_BARE=58.44   ✓
  B1M_4=11064 → MMILES_STEEL_CP_COATED=11097 ✓
  B1M_5=19484 → MMILES_PLASTIC=19643          ✓
  DINSTM_1=UNK, DINSTM_2=PRE1940 … DINSTM_9=2000-2009 (user-confirmed)
"""

import os
import re
import glob
import pandas as pd

HERE       = os.path.dirname(os.path.abspath(__file__))
DIR_2010   = os.path.join(HERE, "../../../resources/Gas Distribution Infrastructure/annual_gas_distribution_2010_present")
DIR_2004   = os.path.join(HERE, "../../../resources/Gas Distribution Infrastructure/annual_gas_distribution_2004_2009")
DIR_1970   = os.path.join(HERE, "../../../resources/Gas Distribution Infrastructure/annual_gas_distribution_1970_2003")
OUT_DIR    = HERE
OUT_FILE   = os.path.join(OUT_DIR, "phmsa_all_years.csv")

# ── Drop columns we don't need ────────────────────────────────────────────────

DROP_2010 = {
    "DATAFILE_AS_OF", "REPORT_NUMBER", "SUPPLEMENTAL_NUMBER",
    "OFFICE_ADDRESS_STREET", "OFFICE_ADDRESS_CITY", "OFFICE_ADDRESS_COUNTY",
    "OFFICE_ADDRESS_STATE", "OFFICE_ADDRESS_ZIP",
    "HQ_ADDRESS_STREET", "HQ_ADDRESS_CITY", "HQ_ADDRESS_COUNTY",
    "HQ_ADDRESS_STATE", "HQ_ADDRESS_ZIP",
    "COMMODITY", "OPERATOR_TYPE",
    "REPORT_SUBMISSION_TYPE", "REPORT_DATE", "FILING_DATE", "FORM_REV",
    "PREPARERS_NAME", "PREPARERS_TITLE", "PREPARERS_PHONE",
    "PREPARERS_FAX", "PREPARERS_EMAIL", "ADDITIONAL_INFORMATION",
    "MMILES_OTHER_MATERIAL_DETAIL", "NUM_SRVS_OTHER_MATERIAL_DETAIL",
}

DROP_2004 = {
    "ORIGINAL", "SUPPLEMENT", "RPTID", "D_SUP_ID",
    "OFCITY", "OFCOUNTY", "OFSTATE", "OFSTREET", "OFZIP",
    "HQCITY", "HQCOUNTY", "HQSTATE", "HQSTREET", "HQZIP",
    "DOR", "DOE", "COMMENTS", "PNAME", "PEMAIL", "PFAX", "PPHONE",
}

DROP_1970 = {
    "RPTID", "LOG",
    "STADD", "CITY", "COUNT", "ST", "ZIP",      # office address
    "HSTAD", "HCITY", "HCNTY", "HST", "HZIP",  # HQ address
    "COMMENTS", "PNAME", "PHONE", "DOE", "DOC",
}

# ── Column rename map: 2004–2009 short codes → 2010+ standard names ──────────

RENAME_2004 = {
    "YR":   "REPORT_YEAR",
    "NAME": "OPERATOR_NAME",
    # OPERATOR_ID and STOP are already named correctly

    # ── Part B1: material summary (mains) ─────────────────────────────────────
    "B1M_1": "MMILES_STEEL_UNP_BARE",
    "B1M_2": "MMILES_STEEL_UNP_COATED",
    "B1M_3": "MMILES_STEEL_CP_BARE",
    "B1M_4": "MMILES_STEEL_CP_COATED",
    "B1M_5": "MMILES_PLASTIC",
    "B1M_6": "MMILES_CI",
    "B1M_7": "MMILES_DI",
    "B1M_8": "MMILES_CU",
    "B1M_9": "MMILES_OTHER",
    "B1M_10": "MMILES_OTHER2",   # rarely used 10th category (~13 rows)
    "B1MT":  "MMILES_TOTAL",

    # ── Part B1: material summary (services) ──────────────────────────────────
    "B1S_1": "NUM_SRVS_STEEL_UNP_BARE",
    "B1S_2": "NUM_SRVS_STEEL_UNP_COATED",
    "B1S_3": "NUM_SRVS_STEEL_CP_BARE",
    "B1S_4": "NUM_SRVS_STEEL_CP_COATED",
    "B1S_5": "NUM_SRVS_PLASTIC",
    "B1S_6": "NUM_SRVS_CI",
    "B1S_7": "NUM_SRVS_DI",
    "B1S_8": "NUM_SRVS_CU",
    "B1S_9": "NUM_SRVS_OTHER",
    "B1S_10": "NUM_SRVS_OTHER2",
    "B1ST":  "NUM_SRVCS_TOTAL",

    # ── Steel mains by diameter ────────────────────────────────────────────────
    "STM_1": "MMILES_STEEL_UNK",      "STM_2": "MMILES_STEEL_LT2IN",
    "STM_3": "MMILES_STEEL_2IN_TO_4IN","STM_4": "MMILES_STEEL_4IN_TO_8IN",
    "STM_5": "MMILES_STEEL_8IN_TO_12IN","STM_6": "MMILES_STEEL_GT12IN",
    "STMT":  "MMILES_STEEL_TOTAL",

    # ── Ductile iron mains by diameter ────────────────────────────────────────
    "DIM_1": "MMILES_DI_UNK",         "DIM_2": "MMILES_DI_LT2IN",
    "DIM_3": "MMILES_DI_2IN_TO_4IN",  "DIM_4": "MMILES_DI_4IN_TO_8IN",
    "DIM_5": "MMILES_DI_8IN_TO_12IN", "DIM_6": "MMILES_DI_GT12IN",
    "DIMT":  "MMILES_DI_TOTAL",

    # ── Copper mains by diameter ──────────────────────────────────────────────
    "CUM_1": "MMILES_CU_UNK",         "CUM_2": "MMILES_CU_LT2IN",
    "CUM_3": "MMILES_CU_2IN_TO_4IN",  "CUM_4": "MMILES_CU_4IN_TO_8IN",
    "CUM_5": "MMILES_CU_8IN_TO_12IN", "CUM_6": "MMILES_CU_GT12IN",
    "CUMT":  "MMILES_CU_TOTAL",

    # ── Cast iron mains by diameter (maps to CI_WR in 2010+ convention) ───────
    "CIM_1": "MMILES_CI_WR_UNK",         "CIM_2": "MMILES_CI_WR_LT2IN",
    "CIM_3": "MMILES_CI_WR_2IN_TO_4IN",  "CIM_4": "MMILES_CI_WR_4IN_TO_8IN",
    "CIM_5": "MMILES_CI_WR_8IN_TO_12IN", "CIM_6": "MMILES_CI_WR_GT12IN",
    "CIMT":  "MMILES_CI_WR_TOTAL",

    # ── Plastic (PVC total) mains by diameter ─────────────────────────────────
    "PVCM_1": "MMILES_PLASTIC_UNK",         "PVCM_2": "MMILES_PLASTIC_LT2IN",
    "PVCM_3": "MMILES_PLASTIC_2IN_TO_4IN",  "PVCM_4": "MMILES_PLASTIC_4IN_TO_8IN",
    "PVCM_5": "MMILES_PLASTIC_8IN_TO_12IN", "PVCM_6": "MMILES_PLASTIC_GT12IN",
    "PVCMT":  "MMILES_PLASTIC_TOTAL",

    # ── PE mains by diameter ──────────────────────────────────────────────────
    "PEM_1": "MMILES_PE_UNK",         "PEM_2": "MMILES_PE_LT2IN",
    "PEM_3": "MMILES_PE_2IN_TO_4IN",  "PEM_4": "MMILES_PE_4IN_TO_8IN",
    "PEM_5": "MMILES_PE_8IN_TO_12IN", "PEM_6": "MMILES_PE_GT12IN",
    "PEMT":  "MMILES_PE_TOTAL",

    # ── ABS mains by diameter ─────────────────────────────────────────────────
    "ABSM_1": "MMILES_ABS_UNK",         "ABSM_2": "MMILES_ABS_LT2IN",
    "ABSM_3": "MMILES_ABS_2IN_TO_4IN",  "ABSM_4": "MMILES_ABS_4IN_TO_8IN",
    "ABSM_5": "MMILES_ABS_8IN_TO_12IN", "ABSM_6": "MMILES_ABS_GT12IN",
    "ABSMT":  "MMILES_ABS_TOTAL",

    # ── Other plastic mains by diameter ───────────────────────────────────────
    "OT1M_1": "MMILES_OTH_PLSTC_UNK",        "OT1M_2": "MMILES_OTH_PLSTC_LT2IN",
    "OT1M_3": "MMILES_OTH_PLSTC_2IN_TO_4IN", "OT1M_4": "MMILES_OTH_PLSTC_4IN_TO_8IN",
    "OT1M_5": "MMILES_OTH_PLSTC_8IN_TO_12IN","OT1M_6": "MMILES_OTH_PLSTC_GT12IN",
    "OT1MT":  "MMILES_OTH_PLSTC_TOTAL",

    # ── Other material mains by diameter ──────────────────────────────────────
    "OT2M_1": "MMILES_OTHER_UNK",         "OT2M_2": "MMILES_OTHER_LT2IN",
    "OT2M_3": "MMILES_OTHER_2IN_TO_4IN",  "OT2M_4": "MMILES_OTHER_4IN_TO_8IN",
    "OT2M_5": "MMILES_OTHER_8IN_TO_12IN", "OT2M_6": "MMILES_OTHER_GT12IN",
    "OT2MT":  "MMILES_OTHER_TOTAL",

    # ── Total mains by diameter ────────────────────────────────────────────────
    "TOTM_1": "MMILES_UNK_TOTAL",       "TOTM_2": "MMILES_LT2IN_TOTAL",
    "TOTM_3": "MMILES_2IN_TO_4IN_TOTAL","TOTM_4": "MMILES_4IN_TO_8IN_TOTAL",
    "TOTM_5": "MMILES_8IN_TO_12IN_TOTAL","TOTM_6": "MMILES_GT12IN_TOTAL",
    "TOTMT":  "MMILES_PART_B2_TOTAL",

    "AVER": "AVERAGE_LENGTH",

    # ── Steel services by diameter ────────────────────────────────────────────
    "STS_1": "NUM_SRVS_STEEL_UNK",         "STS_2": "NUM_SRVS_STEEL_LT1IN",
    "STS_3": "NUM_SRVS_STEEL_1IN_TO_2IN",  "STS_4": "NUM_SRVS_STEEL_2IN_TO_4IN",
    "STS_5": "NUM_SRVS_STEEL_4IN_TO_8IN",  "STS_6": "NUM_SRVS_STEEL_GT8IN",
    "STST":  "NUM_SRVS_STEEL_TOTAL",

    # ── Ductile iron services by diameter ─────────────────────────────────────
    "DIS_1": "NUM_SRVS_DI_UNK",         "DIS_2": "NUM_SRVS_DI_LT1IN",
    "DIS_3": "NUM_SRVS_DI_1IN_TO_2IN",  "DIS_4": "NUM_SRVS_DI_2IN_TO_4IN",
    "DIS_5": "NUM_SRVS_DI_4IN_TO_8IN",  "DIS_6": "NUM_SRVS_DI_GT8IN",
    "DIST":  "NUM_SRVS_DI_TOTAL",

    # ── Copper services by diameter ───────────────────────────────────────────
    "CUS_1": "NUM_SRVS_CU_UNK",         "CUS_2": "NUM_SRVS_CU_LT1IN",
    "CUS_3": "NUM_SRVS_CU_1IN_TO_2IN",  "CUS_4": "NUM_SRVS_CU_2IN_TO_4IN",
    "CUS_5": "NUM_SRVS_CU_4IN_TO_8IN",  "CUS_6": "NUM_SRVS_CU_GT8IN",
    "CUST":  "NUM_SRVS_CU_TOTAL",

    # ── Cast iron services by diameter ────────────────────────────────────────
    "CIS_1": "NUM_SRVS_CI_WR_UNK",         "CIS_2": "NUM_SRVS_CI_WR_LT1IN",
    "CIS_3": "NUM_SRVS_CI_WR_1IN_TO_2IN",  "CIS_4": "NUM_SRVS_CI_WR_2IN_TO_4IN",
    "CIS_5": "NUM_SRVS_CI_WR_4IN_TO_8IN",  "CIS_6": "NUM_SRVS_CI_WR_GT8IN",
    "CIST":  "NUM_SRVS_CI_WR_TOTAL",

    # ── Plastic services by diameter ──────────────────────────────────────────
    "PVCS_1": "NUM_SRVS_PLASTIC_UNK",        "PVCS_2": "NUM_SRVS_PLASTIC_LT1IN",
    "PVCS_3": "NUM_SRVS_PLASTIC_1IN_TO_2IN", "PVCS_4": "NUM_SRVS_PLASTIC_2IN_TO_4IN",
    "PVCS_5": "NUM_SRVS_PLASTIC_4IN_TO_8IN", "PVCS_6": "NUM_SRVS_PLASTIC_GT8IN",
    "PVCST":  "NUM_SRVS_PLASTIC_TOTAL",

    # ── PE services by diameter ───────────────────────────────────────────────
    "PES_1": "NUM_SRVS_PE_UNK",         "PES_2": "NUM_SRVS_PE_LT1IN",
    "PES_3": "NUM_SRVS_PE_1IN_TO_2IN",  "PES_4": "NUM_SRVS_PE_2IN_TO_4IN",
    "PES_5": "NUM_SRVS_PE_4IN_TO_8IN",  "PES_6": "NUM_SRVS_PE_GT8IN",
    "PEST":  "NUM_SRVS_PE_TOTAL",

    # ── ABS services by diameter ──────────────────────────────────────────────
    "ABSS_1": "NUM_SRVS_ABS_UNK",        "ABSS_2": "NUM_SRVS_ABS_LT1IN",
    "ABSS_3": "NUM_SRVS_ABS_1IN_TO_2IN", "ABSS_4": "NUM_SRVS_ABS_2IN_TO_4IN",
    "ABSS_5": "NUM_SRVS_ABS_4IN_TO_8IN", "ABSS_6": "NUM_SRVS_ABS_GT8IN",
    "ABSST":  "NUM_SRVS_ABS_TOTAL",

    # ── Other plastic services ────────────────────────────────────────────────
    "OT1S_1": "NUM_SRVS_OTH_PLSTC_UNK",        "OT1S_2": "NUM_SRVS_OTH_PLSTC_LT1IN",
    "OT1S_3": "NUM_SRVS_OTH_PLSTC_1IN_TO_2IN", "OT1S_4": "NUM_SRVS_OTH_PLSTC_2IN_TO_4IN",
    "OT1S_5": "NUM_SRVS_OTH_PLSTC_4IN_TO_8IN", "OT1S_6": "NUM_SRVS_OTH_PLSTC_GT8IN",
    "OT1ST":  "NUM_SRVS_OTH_PLSTC_TOTAL",

    # ── Other material services ───────────────────────────────────────────────
    "OT2S_1": "NUM_SRVS_OTHER_UNK",        "OT2S_2": "NUM_SRVS_OTHER_LT1IN",
    "OT2S_3": "NUM_SRVS_OTHER_1IN_TO_2IN", "OT2S_4": "NUM_SRVS_OTHER_2IN_TO_4IN",
    "OT2S_5": "NUM_SRVS_OTHER_4IN_TO_8IN", "OT2S_6": "NUM_SRVS_OTHER_GT8IN",
    "OT2ST":  "NUM_SRVS_OTHER_TOTAL",

    # ── Total services by diameter ────────────────────────────────────────────
    "TOTS_1": "NUM_SRVS_UNK_TOTAL",       "TOTS_2": "NUM_SRVS_LT1IN_TOTAL",
    "TOTS_3": "NUM_SRVS_1IN_TO_2IN_TOTAL","TOTS_4": "NUM_SRVS_2IN_TO_4IN_TOTAL",
    "TOTS_5": "NUM_SRVS_4IN_TO_8IN_TOTAL","TOTS_6": "NUM_SRVS_GT8IN_TOTAL",
    "TOTST":  "NUM_SRVS_PART_B3_TOTAL",

    # ── Decade-installed mains (user-confirmed from PDF) ──────────────────────
    "DINSTM_1": "MMILES_BY_DCD_UNK",
    "DINSTM_2": "MMILES_BY_DCD_PRE1940",
    "DINSTM_3": "MMILES_BY_DCD_1940_TO_1949",
    "DINSTM_4": "MMILES_BY_DCD_1950_TO_1959",
    "DINSTM_5": "MMILES_BY_DCD_1960_TO_1969",
    "DINSTM_6": "MMILES_BY_DCD_1970_TO_1979",
    "DINSTM_7": "MMILES_BY_DCD_1980_TO_1989",
    "DINSTM_8": "MMILES_BY_DCD_1990_TO_1999",
    "DINSTM_9": "MMILES_BY_DCD_2000_TO_2009",
    "DINSTMT":  "MMILES_BY_DCD_TOTAL",

    # ── Decade-installed services ─────────────────────────────────────────────
    "DINSTS_1": "NUM_SRVS_BY_DCD_UNK",
    "DINSTS_2": "NUM_SRVS_BY_DCD_PRE1940",
    "DINSTS_3": "NUM_SRVS_BY_DCD_1940_TO_1949",
    "DINSTS_4": "NUM_SRVS_BY_DCD_1950_TO_1959",
    "DINSTS_5": "NUM_SRVS_BY_DCD_1960_TO_1969",
    "DINSTS_6": "NUM_SRVS_BY_DCD_1970_TO_1979",
    "DINSTS_7": "NUM_SRVS_BY_DCD_1980_TO_1989",
    "DINSTS_8": "NUM_SRVS_BY_DCD_1990_TO_1999",
    "DINSTS_9": "NUM_SRVS_BY_DCD_2000_TO_2009",
    "DINSTST":  "NUM_SRVS_BY_DCD_TOTAL",

    # ── Leaks by cause (2004–2009 codes) ─────────────────────────────────────
    "CM":    "TOTAL_LEAKS_COR_MAINS",    "CS":    "TOTAL_LEAKS_COR_SRVS",
    "NFM":   "TOTAL_LEAKS_NF_MAINS",    "NFS":   "TOTAL_LEAKS_NF_SRVS",
    "EXCM":  "TOTAL_LEAKS_EX_MAINS",    "EXCS":  "TOTAL_LEAKS_EX_SRVS",
    "OOFM":  "TOTAL_LEAKS_OF_DAM_MAINS","OOFS":  "TOTAL_LEAKS_OF_DAM_SRVS",
    "MWM":   "TOTAL_LEAKS_MAT_WELD_MAINS","MWS": "TOTAL_LEAKS_MAT_WELD_SRVS",
    "EQM":   "TOTAL_LEAKS_EQ_MAINS",    "EQS":   "TOTAL_LEAKS_EQ_SRVS",
    "OPERM": "TOTAL_LEAKS_OP_MAINS",    "OPERS": "TOTAL_LEAKS_OP_SRVS",
    "OTHM":  "TOTAL_LEAKS_OT_MAINS",    "OTHS":  "TOTAL_LEAKS_OT_SRVS",
    "KNLK":  "KNOWN_LEAKS",
    "FEDLK": "FED_LAND_LEAKS_REPAIRED",
    "UNACC": "PERCENT_UNACC_GAS",
}

# Pre-2004-specific renames applied BEFORE RENAME_2004.
# Handles: OPID (different ID field name), leak columns with "1" suffix,
# and the direct-to-final-name mapping for pre-2004 leak categories.
RENAME_1970_PRE = {
    "OPID": "OPERATOR_ID",
    # Leak columns (pre-2004 use cause-based categories with suffix "1")
    "CM1":   "TOTAL_LEAKS_COR_MAINS",    "CS1":   "TOTAL_LEAKS_COR_SRVS",
    "TM1":   "TOTAL_LEAKS_TP_MAINS",     "TS1":   "TOTAL_LEAKS_TP_SRVS",
    "OM1":   "TOTAL_LEAKS_OF_MAINS",     "OS1":   "TOTAL_LEAKS_OF_SRVS",
    "CDM1":  "TOTAL_LEAKS_CD_MAINS",     "CDS1":  "TOTAL_LEAKS_CD_SRVS",
    "MDM1":  "TOTAL_LEAKS_MD_MAINS",     "MDS1":  "TOTAL_LEAKS_MD_SRVS",
    "OTHM1": "TOTAL_LEAKS_OT_MAINS",     "OTHS1": "TOTAL_LEAKS_OT_SRVS",
}

KEY_COLS = ["OPERATOR_ID", "STOP", "REPORT_YEAR"]

_STATE_RE = re.compile(r'\b[A-Z]{2}\b')


# ── Helpers ───────────────────────────────────────────────────────────────────

def expand_multistate_stops(df):
    """
    When a company files one combined report covering multiple states (e.g.
    STOP = 'TX LA MS' or 'PA & WV'), duplicate the row for each constituent
    state and mark COMBINED_REPORT=1.  Where a single-state filing already
    exists for that (OPERATOR_ID, STOP, YEAR) key, the single-state row wins.
    """
    single_mask = df["STOP"].apply(
        lambda s: isinstance(s, str) and len(_STATE_RE.findall(s)) <= 1
    )
    single = df[single_mask].copy()
    single["COMBINED_REPORT"] = 0

    multi = df[~single_mask]
    if multi.empty:
        df["COMBINED_REPORT"] = 0
        return df

    expanded_rows = []
    for _, row in multi.iterrows():
        states = _STATE_RE.findall(str(row["STOP"]))
        for state in states:
            r = row.copy()
            r["STOP"] = state
            r["COMBINED_REPORT"] = 1
            expanded_rows.append(r)

    result = pd.concat([single, pd.DataFrame(expanded_rows)], ignore_index=True)

    # If both a single-state and an expanded combined row exist for the same key,
    # keep the single-state one (sort False/0 before True/1 → first() picks it)
    result = result.sort_values("COMBINED_REPORT")
    result = result.groupby(KEY_COLS, as_index=False).first()
    return result


def dedup(df):
    """Keep latest supplemental per (OPERATOR_ID, STOP, REPORT_YEAR).
    For numeric cols, takes that row's values (not a sum), since supplementals
    are corrections to the full filing, not additions.
    """
    if "SUPPLEMENTAL_NUMBER" in df.columns:
        df = (df.sort_values("SUPPLEMENTAL_NUMBER", ascending=True)
                .groupby(KEY_COLS, as_index=False)
                .last())
    else:
        df = df.groupby(KEY_COLS, as_index=False).last()
    return df


def load_2010_file(path):
    year = int(os.path.basename(path).split("_")[-1].replace(".xlsx",""))
    print(f"  Loading {year}...", end=" ", flush=True)
    df = pd.read_excel(path, header=2)
    # Filter to Natural Gas only (column added ~2016; earlier files have no COMMODITY)
    if "COMMODITY" in df.columns:
        df = df[df["COMMODITY"].str.strip().str.lower() == "natural gas"].copy()
    df = df.drop(columns=[c for c in DROP_2010 if c in df.columns], errors="ignore")
    df = dedup(df)
    # Drop leftover supplemental col if still present
    df = df.drop(columns=["SUPPLEMENTAL_NUMBER"], errors="ignore")
    df["REPORT_YEAR"] = year  # ensure year is set even if col missing
    print(f"{len(df)} rows")
    return df


def load_2004_file(path):
    year = int(os.path.basename(path).split("_")[-1].replace(".xlsx",""))
    print(f"  Loading {year}...", end=" ", flush=True)
    df = pd.read_excel(path)
    df = df.drop(columns=[c for c in DROP_2004 if c in df.columns], errors="ignore")
    df = df.rename(columns=RENAME_2004)
    df = dedup(df)
    df["REPORT_YEAR"] = year
    print(f"{len(df)} rows")
    return df


def load_1970_file(path):
    year = int(os.path.basename(path).split("_")[-1].replace(".xlsx", ""))
    print(f"  Loading {year}...", end=" ", flush=True)
    df = pd.read_excel(path)
    # Strip trailing whitespace from column names (text-format parsing artifact)
    df.columns = [c.strip() for c in df.columns]
    # Fix "DIM_1       Integer" → "DIM_1" style artifacts
    df.columns = [re.sub(r'\s+Integer$', '', c) for c in df.columns]
    # Strip trailing whitespace from string values (fixed-width format artifact).
    # Guard: only strip columns whose non-null values are actually strings —
    # some numeric columns (e.g. UNACC) are read as object dtype due to mixed
    # types, and .str.strip() would silently convert their floats to NaN.
    for col in df.select_dtypes(include="object").columns:
        sample = df[col].dropna()
        if len(sample) > 0 and sample.apply(lambda x: isinstance(x, str)).all():
            df[col] = df[col].str.strip()
    df = df.drop(columns=[c for c in DROP_1970 if c in df.columns], errors="ignore")
    # Apply pre-2004-specific renames first (OPID, leak columns with "1" suffix)
    df = df.rename(columns=RENAME_1970_PRE)
    # Then apply the shared 2004-era rename map (B1M_*, YR, NAME, KNLK, etc.)
    df = df.rename(columns=RENAME_2004)
    df = dedup(df)
    df["REPORT_YEAR"] = year
    print(f"{len(df)} rows")
    return df


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    frames = []

    print("── 2010–2024 ─────────────────────────────────────────────────────────")
    files_2010 = sorted(glob.glob(os.path.join(DIR_2010, "annual_gas_distribution_20*.xlsx")))
    for path in files_2010:
        frames.append(load_2010_file(path))

    print("\n── 2004–2009 ─────────────────────────────────────────────────────────")
    files_2004 = sorted(glob.glob(os.path.join(DIR_2004, "annual_gas_distribution_200*.xlsx")))
    for path in files_2004:
        frames.append(load_2004_file(path))

    print("\n── 1997–2003 ─────────────────────────────────────────────────────────")
    files_1997 = sorted(
        glob.glob(os.path.join(DIR_1970, "annual_gas_distribution_199[7-9].xlsx")) +
        glob.glob(os.path.join(DIR_1970, "annual_gas_distribution_200[0-3].xlsx"))
    )
    for path in files_1997:
        frames.append(load_1970_file(path))

    print("\nCombining all years...")
    combined = pd.concat(frames, ignore_index=True, sort=False)

    print("Expanding multi-state combined filings...")
    combined = expand_multistate_stops(combined)
    n_combined = int(combined["COMBINED_REPORT"].sum())
    print(f"  {n_combined} rows expanded from combined multi-state filings")

    # Coerce OPERATOR_ID and REPORT_YEAR to int
    combined["OPERATOR_ID"] = pd.to_numeric(combined["OPERATOR_ID"], errors="coerce").astype("Int64")
    combined["REPORT_YEAR"] = pd.to_numeric(combined["REPORT_YEAR"], errors="coerce").astype("Int64")

    # Sort
    combined = combined.sort_values(["REPORT_YEAR", "OPERATOR_ID", "STOP"]).reset_index(drop=True)

    print(f"\nFinal shape: {combined.shape}")
    print(f"Years:       {sorted(combined['REPORT_YEAR'].dropna().unique())}")
    print(f"Operators:   {combined['OPERATOR_ID'].nunique()} unique IDs")
    print(f"Columns:     {len(combined.columns)}")

    # Quick sanity check: MMILES_TOTAL range
    if "MMILES_TOTAL" in combined.columns:
        mt = combined["MMILES_TOTAL"].dropna()
        print(f"MMILES_TOTAL: min={mt.min():.1f}  median={mt.median():.1f}  max={mt.max():.1f}")

    os.makedirs(OUT_DIR, exist_ok=True)
    combined.to_csv(OUT_FILE, index=False)
    print(f"\nSaved → {OUT_FILE}")


if __name__ == "__main__":
    main()
