"""
s06_build_phmsa_timeseries.py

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
  ./phmsa_all_years.csv  (beside this script, in the map build folder)

Inputs come from resources/phmsa_gd_annual/raw/. The consolidation lives here rather
than in that data folder because s07_build_phmsa_timeseries_json.py and
s10_build_state_download.py both import this module for dedup() and the loaders.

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

The loaders take collapse=True so that s10_build_state_download.py can ask for the rows
BEFORE that pick, which is the only place the discarded filings still exist — this CSV
records their existence in N_REPORTS but not their figures. Nothing else passes the
argument, so the output here is unchanged.

Column-mapping validation (2009 vs 2010)
-----------------------------------------
Confirmed by cross-checking Atlanta Gas Light Co (ID=792, GA):
  B1M_3=59  → MMILES_STEEL_CP_BARE=58.44   ✓
  B1M_4=11064 → MMILES_STEEL_CP_COATED=11097 ✓
  B1M_5=19484 → MMILES_PLASTIC=19643          ✓
  DINSTM_1=UNK, DINSTM_2=PRE1940 … DINSTM_9=2000-2009 (user-confirmed)
"""

import os
import itertools
import re
import glob
import pandas as pd

HERE       = os.path.dirname(os.path.abspath(__file__))
DIR_2010   = os.path.join(HERE, "../../../../resources/phmsa_gd_annual/raw/annual_gas_distribution_2010_present")
DIR_2004   = os.path.join(HERE, "../../../../resources/phmsa_gd_annual/raw/annual_gas_distribution_2004_2009")
DIR_1970   = os.path.join(HERE, "../../../../resources/phmsa_gd_annual/raw/annual_gas_distribution_1970_2003")
OUT_DIR    = os.path.join(HERE, "..", "intermediate")
OUT_FILE   = os.path.join(OUT_DIR, "phmsa_all_years.csv")

# ── Drop columns we don't need ────────────────────────────────────────────────

DROP_2010 = {
    "DATAFILE_AS_OF", "REPORT_NUMBER", "SUPPLEMENTAL_NUMBER",
    "OFFICE_ADDRESS_STREET", "OFFICE_ADDRESS_CITY", "OFFICE_ADDRESS_COUNTY",
    "OFFICE_ADDRESS_STATE", "OFFICE_ADDRESS_ZIP",
    "HQ_ADDRESS_STREET", "HQ_ADDRESS_CITY", "HQ_ADDRESS_COUNTY",
    "HQ_ADDRESS_STATE", "HQ_ADDRESS_ZIP",
    "COMMODITY",
    # OPERATOR_TYPE is KEPT. The panel used to read ownership from the territory shapefile's
    # TYPE field, which labels Peoples Gas Light of Chicago "MUNICIPAL" when it is investor
    # owned. Nationally the shapefile agrees with PHMSA on municipal counts but is short 32
    # investor-owned, 145 private and 25 cooperative, so it mislabels non-municipals as
    # municipal. PHMSA asks the operator directly.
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

# Known STOP typos in the source. Southwest Gas filed its Arizona system under
# "AR" in 1999 and 2003; it has no Arkansas operations, and the mileage (13,244 and
# 15,823) sits exactly on the Arizona trend (12,846 in 1998, 13,762 in 2000, 14,801
# in 2002, 16,480 in 2004). Left uncorrected this both blanks Arizona for those years
# and invents a phantom Arkansas utility.
# Miskeyed state codes. Each of these empties the right state AND puts the utility's
# whole system into a state it does not serve, so they matter more than a plain gap.
# Every one was confirmed by size: the misfiled figure interpolates between the correct
# state's neighbouring years. Note the typo pattern — adjacent letters and adjacent keys.
STOP_FIXES = {
    (18536, 1999, "AR"): "AZ",
    (18536, 2003, "AR"): "AZ",
    # Consumers Energy Michigan. "MA MS" also parses as a two-state COMBINED filing, so
    # expansion copied its whole 25,055-mile system into Massachusetts AND Mississippi.
    (2748, 2003, "MA MS"): "MI",
    (5700, 2000, "AK"): "AL",     # Fultondale Gas Board, Alabama -> Alaska
    (5700, 2003, "AK"): "AL",
    (12816, 1998, "MI"): "MS",    # Moss Point, Mississippi -> Michigan
    (12606, 2004, "MI"): "MO",    # Empire District Gas, Missouri -> Michigan

    # Found by report_stray_states rather than by anyone noticing a gap. Each fills a
    # missing year in the home state at a value that interpolates between its neighbours.
    (15845, 2008, "MT"): "MI",    # Presque Isle Electric & Gas, 584 mi, fits MI to 0.3%
    (17430, 2002, "NC"): "NM",    # Rio Grande Natural Gas, 472 mi, fits NM to 7.5%
    (14340, 2004, "CA"): "SC",    # Department of Public Utilities, 292 mi, fits SC to 0.8%
    (12697, 2007, "WA"): "TN",    # Munford Gas Dept, 160 mi, fits TN to 0.2%
    (11888, 2003, "AK"): "WV",    # Lumberport-Shinnston Gas, 151 mi, fits WV to 0.7%

    # These four are the same year filed TWICE, once correctly and once miskeyed, so the
    # home state already holds the figure and moving the stray row changes no value — it
    # deletes a phantom state entry. Hastings filed "NB", which is not a state code at all.
    (13535, 2004, "AZ"): "AL",    # North Alabama Gas District
    (2336, 2008, "NC"): "MS",     # Chickasawhay Natural Gas District
    (13400, 2010, "MS"): "MN",    # New Ulm Public Utilities
    (7135, 1997, "NB"): "NE",     # Hastings Utilities
}

# Deliberately NOT fixed: Avista 2003 "CA", 233 miles and 16,097 services. It looks like
# the same shape as the above but is not. Avista's three states all report 2003 already,
# and 233 miles matches none of them — Idaho 1,502, Oregon 1,741, Washington 2,609, so it
# is 84 to 91 percent out. Continuity gives no state to move it to, and a stray state is
# not on its own evidence of a typo.

# Kansas Gas Service filed its Kansas system under OK (its parent ONEOK is an Oklahoma
# company). It cannot use STOP_FIXES: those years hold TWO rows under OK, the misfiled
# Kansas system at ~10,400 miles and a genuine ~600-mile Oklahoma system. Moving both
# would empty Oklahoma, so only rows at or above the threshold move.
STOP_FIXES_BY_SIZE = {
    (31159, 1999, "OK"): ("KS", 5000),
    (31159, 2000, "OK"): ("KS", 5000),
    (31159, 2002, "OK"): ("KS", 5000),
}


def apply_stop_fixes(df, year):
    if "OPERATOR_ID" not in df.columns or "STOP" not in df.columns:
        return df
    for (oid, yr, wrong), right in STOP_FIXES.items():
        if yr != year:
            continue
        m = (df["OPERATOR_ID"] == oid) & (df["STOP"].astype(str).str.strip() == wrong)
        if m.any():
            df.loc[m, "STOP"] = right
            print(f"    STOP fix: operator {oid} {yr} {wrong} -> {right} ({int(m.sum())} row)")
    for (oid, yr, wrong), (right, min_mi) in STOP_FIXES_BY_SIZE.items():
        if yr != year or "MMILES_TOTAL" not in df.columns:
            continue
        m = ((df["OPERATOR_ID"] == oid)
             & (df["STOP"].astype(str).str.strip() == wrong)
             & (pd.to_numeric(df["MMILES_TOTAL"], errors="coerce") >= min_mi))
        if m.any():
            df.loc[m, "STOP"] = right
            print(f"    STOP fix: operator {oid} {yr} {wrong} -> {right} "
                  f"({int(m.sum())} row over {min_mi:,} mi; smaller rows left in {wrong})")
    return df


def report_stray_states(df, min_mi=100):
    """Flag operator-years whose state appears in only ONE of that operator's years.

    Every miskeyed code above has this shape: an operator reporting Alabama for decades
    files Alaska once. Rather than needing someone to notice a gap in the map, the build
    now surfaces the candidates itself. Reported, never auto-applied — a utility really
    can enter or leave a state — but a one-off state on a system of any size is worth a
    look, and this is what would have caught all five without being told where to look.
    """
    if not {"OPERATOR_ID", "STOP", "REPORT_YEAR", "MMILES_TOTAL"} <= set(df.columns):
        return
    d = df[["OPERATOR_ID", "STOP", "REPORT_YEAR", "MMILES_TOTAL", "OPERATOR_NAME"]].copy()
    d["STOP"] = d["STOP"].astype(str).str.strip()
    d["MMILES_TOTAL"] = pd.to_numeric(d["MMILES_TOTAL"], errors="coerce")
    d = d[(d["MMILES_TOTAL"] >= min_mi) & (d["STOP"].str.len() == 2)]
    yrs_per_state = d.groupby(["OPERATOR_ID", "STOP"])["REPORT_YEAR"].nunique()
    yrs_per_op = d.groupby("OPERATOR_ID")["REPORT_YEAR"].nunique()
    strays = []
    for (oid, stop), n in yrs_per_state.items():
        if n == 1 and yrs_per_op.get(oid, 0) >= 5:
            r = d[(d.OPERATOR_ID == oid) & (d.STOP == stop)].iloc[0]
            others = sorted(set(d[(d.OPERATOR_ID == oid) & (d.STOP != stop)]["STOP"]))
            if others:
                strays.append((oid, str(r.OPERATOR_NAME)[:34], int(r.REPORT_YEAR), stop,
                               float(r.MMILES_TOTAL), others))
    known = {(o, y, w) for (o, y, w) in STOP_FIXES} | {(o, y, w) for (o, y, w) in STOP_FIXES_BY_SIZE}
    new = [s for s in strays if (s[0], s[2], s[3]) not in known]
    print(f"\nStray-state check: {len(strays)} operator-years report a state used in no "
          f"other year ({len(new)} not already in STOP_FIXES)")
    for oid, nm, yr, stop, mi, others in sorted(new, key=lambda x: -x[4])[:15]:
        print(f"    {oid:<7} {nm:36} {yr}  {stop} {mi:>9,.0f} mi   otherwise files: "
              f"{','.join(others[:6])}")


def resolve_mislabelled_state_rows(df, metrics=("MMILES_TOTAL", "NUM_SRVCS_TOTAL"),
                                   tol=0.25, margin=0.7):
    """Re-label per-state filings that were given a combined STOP string.

    Some operator-years hold SEVERAL rows sharing one multi-state STOP with different
    figures. That is not one combined filing — it is the individual state filings with a
    bad label. Washington Gas 2002 has three rows marked 'MD DC VA' reading 1,181 /
    4,896 / 4,865 miles, and each lands exactly on one state's own trend (DC 1,173 ->
    1,181, VA 4,695 -> 4,896, MD 4,752 -> 4,865).

    Treating them as combined was actively wrong: expansion duplicated all three into
    every state, and Maryland then lost to a genuine 441-mile fragment filed separately,
    so MD 2002 read 441 against a real 4,865 while DC 2002 got Virginia's figure.

    Each row is matched to the state whose adjacent years it continues. Assignment is
    chosen to minimise total relative error across the group, and the whole group is
    skipped unless every row lands within `tol` of its state — continuity is only
    evidence when it is close. Preferring the larger row instead was tried first and
    broke Washington Gas 1997, whose per-state rows are genuine.
    """
    stop_s = df["STOP"].astype(str)
    nstates = stop_s.apply(lambda s: len(_STATE_RE.findall(s.upper())))
    metrics = [m for m in metrics if m in df.columns]
    # Score on mileage AND services. Mileage alone is not enough: Maryland and Virginia
    # are near-identical in size, and their two candidate rows score 0.0268 either way —
    # an exact tie. Services separate them cleanly (0.0208 against 0.0486).
    single = nstates == 1
    ref = {m: {} for m in metrics}
    for m in metrics:
        for op, st, yr, v in zip(df.loc[single, "OPERATOR_ID"],
                                 stop_s[single].str.strip().str.upper(),
                                 df.loc[single, "REPORT_YEAR"],
                                 pd.to_numeric(df.loc[single, m], errors="coerce")):
            if pd.notna(v) and v > 0:
                ref[m][(op, st, int(yr))] = float(v)

    df = df.copy()
    df["STATE_MATCHED"] = 0
    fixed_groups = ambiguous = 0
    cand = df[nstates >= 2]
    for (op, yr, stop), grp in cand.groupby(["OPERATOR_ID", "REPORT_YEAR", "STOP"]):
        vals = {m: pd.to_numeric(grp[m], errors="coerce") for m in metrics}
        lead = vals[metrics[0]]
        if len(grp) < 2 or lead.dropna().nunique() < 2:
            continue                      # one filing, or identical copies: genuinely combined
        states = _STATE_RE.findall(str(stop).upper())
        if len(grp) > len(states):
            continue

        def expected(m, st):
            near = [ref[m].get((op, st, int(yr) + d)) for d in (-1, 1)]
            near = [v for v in near if v]
            return sum(near) / len(near) if near else None

        exp = {m: {st: expected(m, st) for st in states} for m in metrics}
        usable = [st for st in states if exp[metrics[0]][st]]
        if len(usable) < len(grp):
            continue                      # not enough neighbouring evidence to match on

        idx, scored = list(grp.index), []
        for perm in itertools.permutations(usable, len(idx)):
            err, terms = 0.0, 0
            for i, st in zip(idx, perm):
                for m in metrics:
                    v, e = vals[m].get(i), exp[m][st]
                    if v and v > 0 and e:
                        err += abs(v - e) / e
                        terms += 1
            if terms:
                scored.append((err / terms, perm))
        if not scored:
            continue
        scored.sort()
        (err, perm) = scored[0]
        # Reject a near-tie outright. A margin this thin means continuity does not
        # actually identify which state is which, and guessing would be worse than
        # leaving the label alone, since the result looks authoritative either way.
        if len(scored) > 1 and err > margin * scored[1][0]:
            print(f"    {op} {yr}: '{stop}' AMBIGUOUS "
                  f"({err:.4f} vs {scored[1][0]:.4f}) — left as filed")
            ambiguous += 1
            continue
        if max(abs(lead[i] - exp[metrics[0]][st]) / exp[metrics[0]][st]
               for i, st in zip(idx, perm)) > tol:
            continue                      # no assignment close enough to be evidence

        for i, st in zip(idx, perm):
            df.at[i, "STOP"] = st
            df.at[i, "STATE_MATCHED"] = 1
        fixed_groups += 1
        print(f"    {op} {yr}: '{stop}' -> " +
              ", ".join(f"{st}={lead[i]:,.0f}" for i, st in zip(idx, perm)) +
              f"   (mean rel. error {err:.4f} vs {scored[1][0]:.4f} for the next best)"
              if len(scored) > 1 else "")

    print(f"  re-labelled {fixed_groups} mislabelled multi-state groups by continuity"
          f"{f', {ambiguous} left alone as ambiguous' if ambiguous else ''}")
    return df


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
    single["SPLIT_ESTIMATE"] = 0

    multi = df[~single_mask]
    if multi.empty:
        df["COMBINED_REPORT"] = 0
        df["SPLIT_ESTIMATE"] = 0
        return df

    # Where the operator's own single-state filings give a share for EVERY state in the
    # combined report, apportion the total instead of copying it whole. Copying is what
    # made Black Hills Wyoming read ~9,900 miles for 1997-2003 against a real ~2,700: the
    # figure it inherited was SourceGas's entire CO/NE/WY/AR system.
    #
    # Shares come from the nearest year in which the operator filed each state separately,
    # searching outward up to SHARE_MAX_DIST years. Apportioned rows are marked
    # SPLIT_ESTIMATE, NOT COMBINED_REPORT — they are our estimate, not a filing, and the
    # map labels them differently. Rate-like columns are copied rather than scaled.
    ref = {}
    single_states = single["STOP"].astype(str).str.strip().str.upper()
    for col in ("MMILES_TOTAL", "NUM_SRVCS_TOTAL"):
        if col not in single.columns:
            continue
        vals = pd.to_numeric(single[col], errors="coerce")
        for op, st, yr, v in zip(single["OPERATOR_ID"], single_states,
                                 single["REPORT_YEAR"], vals):
            if pd.notna(v) and v > 0 and pd.notna(yr):
                ref[(col, op, st, int(yr))] = float(v)

    # 8 rather than 4: Black Hills Wyoming's combined years run 1997-2003 and the first
    # separate per-state filings are 2004, so a short reach leaves the earliest years
    # copied whole. Shares move slowly, so a distant year is still a fair split even
    # though the absolute figures are not.
    SHARE_MAX_DIST = 8
    NO_SCALE = {"AVERAGE_LENGTH", "PERCENT_UNACC_GAS", "OPERATOR_ID", "REPORT_YEAR",
                "COMBINED_REPORT", "N_REPORTS", "STATE_MATCHED", "SPLIT_ESTIMATE"}
    numeric_cols = [c for c in df.columns
                    if c not in NO_SCALE and (c.startswith(("MMILES", "NUM_SRV", "TOTAL_",
                                                            "KNOWN_", "MECHANICAL", "FED_",
                                                            "PARTD")))]

    def shares(op, yr, states, col):
        """Fraction of `col` belonging to each state, from the nearest separate filings."""
        out = {}
        for st in states:
            best = None
            for d in range(1, SHARE_MAX_DIST + 1):
                for cand in (yr - d, yr + d):
                    v = ref.get((col, op, st, cand))
                    if v is not None:
                        best = v
                        break
                if best is not None:
                    break
            if best is None:
                return None
            out[st] = best
        tot = sum(out.values())
        return None if tot <= 0 else {k: v / tot for k, v in out.items()}

    expanded_rows = []
    n_split = n_copied = 0
    for _, row in multi.iterrows():
        states = _STATE_RE.findall(str(row["STOP"]))
        op, yr = row.get("OPERATOR_ID"), row.get("REPORT_YEAR")
        sh = None
        if len(states) > 1 and pd.notna(op) and pd.notna(yr):
            sh = shares(op, int(yr), states, "MMILES_TOTAL")
        if sh:
            n_split += 1
            for state in states:
                r = row.copy()
                r["STOP"] = state
                r["COMBINED_REPORT"] = 0
                r["SPLIT_ESTIMATE"] = 1
                f = sh[state]
                for c in numeric_cols:
                    v = pd.to_numeric(pd.Series([r.get(c)]), errors="coerce").iloc[0]
                    if pd.notna(v):
                        r[c] = round(float(v) * f, 3)
                expanded_rows.append(r)
        else:
            n_copied += 1
            for state in states:
                r = row.copy()
                r["STOP"] = state
                r["COMBINED_REPORT"] = 1
                r["SPLIT_ESTIMATE"] = 0
                expanded_rows.append(r)
    print(f"  apportioned {n_split} combined filings across their states by continuity; "
          f"{n_copied} left copied whole (no per-state history for every state)")

    result = pd.concat([single, pd.DataFrame(expanded_rows)], ignore_index=True)

    # If both a single-state and an expanded combined row exist for the same key, keep
    # the single-state one: it is state-specific, whereas a combined row carries the
    # whole multi-state system and would be duplicated into each state.
    #
    # Preferring the larger row was tried and reverted. It fixed Washington Gas
    # Maryland 2002-2003, where the only single-state row was a 441-mile fragment,
    # but broke 1997, where genuine per-state rows exist (MD 4,712, VA 4,110,
    # DC 1,199): all three states were overwritten with the 10,063-mile combined
    # total. Preserving real per-state figures matters more, so the fragment case is
    # left as a known limitation rather than traded for a worse one.
    # Order of preference: a single-state row first, then the largest filing among
    # equals. The tie-break matters — Ohio Valley Gas filed two combined rows for the
    # same pair of states, "OH IN" at 12 miles and "IN OH" at 656, and without it the
    # winner was whichever happened to come first.
    if "MMILES_TOTAL" in result.columns:
        result = result.sort_values(["COMBINED_REPORT", "MMILES_TOTAL"],
                                    ascending=[True, False], na_position="last")
    else:
        result = result.sort_values("COMBINED_REPORT")
    result = result.drop_duplicates(subset=KEY_COLS, keep="first").reset_index(drop=True)
    return result


def dedup(df):
    """Keep the LARGEST filing per (OPERATOR_ID, STOP, REPORT_YEAR).

    Operators sometimes file several reports for one state and year: a main filing
    plus small partial ones. Keeping the latest supplemental picked the partial —
    NorthWestern Montana 2006 filed 4,275 / 13 / 4 miles and we stored 4; Washington
    Gas Maryland 2002 stored 441 against a real 4,896.

    These are alternative filings, not additive divisions, so the largest is right
    rather than the sum: Montana-Dakota North Dakota 1999 filed 1,672 / 1,302 / 904 / 7
    where the true figure is 1,672 (1998 was 1,646, 2000 was 1,681) and summing would
    give 3,885.

    drop_duplicates keeps whole rows. groupby().last() took the last non-null value of
    each column independently, which could blend figures from different filings.
    """
    # Rank on COMPLETENESS first, then size. Largest-mileage alone could pick a filing
    # that reports miles but leaves services at zero, which shows up as a one-year dip
    # to zero between normal years — Avista Idaho 2000 reads 1,409 miles and 0 services
    # between 56,599 and 58,278.
    # Record how many filings this operator-state-year had before one was chosen, so the
    # map can say the figures come from a single report out of several rather than
    # presenting a pick as if it were the only filing.
    df = df.assign(N_REPORTS=df.groupby(KEY_COLS, dropna=False)[KEY_COLS[0]]
                              .transform("size").astype("Int64"))

    # Hold back rows whose STOP names several states. Collapsing those here would destroy
    # the evidence resolve_mislabelled_state_rows needs: it tells a genuine combined
    # filing from per-state filings wearing a combined label by comparing the rows against
    # each state's neighbouring years, and those neighbours live in other years' files, so
    # the decision cannot be made until every year is loaded. Whatever it does not claim is
    # collapsed later by expand_multistate_stops.
    multi_state = df["STOP"].astype(str).apply(
        lambda x: len(_STATE_RE.findall(x.upper())) > 1)
    held, df = df[multi_state], df[~multi_state]

    key_metrics = [c for c in ("MMILES_TOTAL", "NUM_SRVCS_TOTAL") if c in df.columns]
    if key_metrics:
        score = None
        for c in key_metrics:
            populated = (pd.to_numeric(df[c], errors="coerce").fillna(0) > 0).astype(int)
            score = populated if score is None else score + populated
        df = df.assign(_completeness=score).sort_values(
            ["_completeness"] + key_metrics, na_position="first")
        kept = (df.drop_duplicates(subset=KEY_COLS, keep="last")
                  .drop(columns="_completeness"))
        return pd.concat([kept, held], ignore_index=True, sort=False)
    if "SUPPLEMENTAL_NUMBER" in df.columns:
        df = df.sort_values("SUPPLEMENTAL_NUMBER", na_position="first")
    return pd.concat([df.drop_duplicates(subset=KEY_COLS, keep="last"), held],
                     ignore_index=True, sort=False)


def load_2010_file(path, collapse=True):
    year = int(os.path.basename(path).split("_")[-1].replace(".xlsx",""))
    print(f"  Loading {year}...", end=" ", flush=True)
    df = pd.read_excel(path, header=2)
    # Filter to Natural Gas only (column added ~2016; earlier files have no COMMODITY)
    if "COMMODITY" in df.columns:
        # Hawaii Gas files as "Synthetic Gas" (propane/synthetic network), not "Natural Gas"
        df = df[df["COMMODITY"].str.strip().str.lower().isin(["natural gas", "synthetic gas"])].copy()
    df = df.drop(columns=[c for c in DROP_2010 if c in df.columns], errors="ignore")
    # PHMSA renamed the excavation-damage fields in 2024: EXCAV_DAMAGES and EXCAV_TICKETS
    # became the PARTD* scheme. Only the new names were mapped, so 2010-2023 was silently
    # dropped and the map showed this metric for 2024-25 alone — 14 years of data present in
    # the source the whole time.
    df = df.rename(columns={"EXCAV_DAMAGES": "PARTDTOTDAMAGES",
                            "EXCAV_TICKETS": "PARTDTOTTICKETS"})
    df = apply_stop_fixes(df, year)
    if collapse:
        df = dedup(df)
    # Drop leftover supplemental col if still present
    df = df.drop(columns=["SUPPLEMENTAL_NUMBER"], errors="ignore")
    df["REPORT_YEAR"] = year  # ensure year is set even if col missing
    print(f"{len(df)} rows")
    return df


def load_2004_file(path, collapse=True):
    year = int(os.path.basename(path).split("_")[-1].replace(".xlsx",""))
    print(f"  Loading {year}...", end=" ", flush=True)
    df = pd.read_excel(path)
    df = df.drop(columns=[c for c in DROP_2004 if c in df.columns], errors="ignore")
    df = df.rename(columns=RENAME_2004)
    df = apply_stop_fixes(df, year)
    if collapse:
        df = dedup(df)
    df["REPORT_YEAR"] = year
    print(f"{len(df)} rows")
    return df


def load_1970_file(path, collapse=True):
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
    df = apply_stop_fixes(df, year)
    if collapse:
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

    report_stray_states(combined)

    print("Re-labelling per-state filings given a combined STOP...")
    combined = resolve_mislabelled_state_rows(combined)

    # A re-labelled row is that state's ONLY filing, so clear the count it inherited from
    # the combined group, then re-count: re-labelling can put a row alongside a genuine
    # single-state filing, which is a real choice the map should disclose. Maryland 2002
    # now holds the recovered 4,865-mile system and a separate 441-mile one.
    combined.loc[combined["STATE_MATCHED"] == 1, "N_REPORTS"] = 1
    regrouped = combined.groupby(KEY_COLS, dropna=False)[KEY_COLS[0]].transform("size")
    combined["N_REPORTS"] = (pd.to_numeric(combined["N_REPORTS"], errors="coerce")
                               .fillna(1).astype(int).clip(lower=1))
    combined["N_REPORTS"] = combined[["N_REPORTS"]].assign(r=regrouped.values).max(axis=1)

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
