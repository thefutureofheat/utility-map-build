"""
build_all_data_176_labeled.py

Adds Description (from line_crosswalk.csv), ATYPE_Label, and Company Name
(from all_company_176.csv) to all_data_176.csv and saves the result as
all_data_176_labeled.csv in this folder.

Source: EIA Form 176 Annual Respondent Query System
Crosswalk derived from: https://www.eia.gov/naturalgas/ngqs/ngqs_user_guide.pdf (Appendix A)

Run from any directory:
    python3 processed/build_all_data_176_labeled.py
"""

import os
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RAW_DIR  = os.path.join(HERE, "..", "raw")
OUT_DIR  = os.path.join(HERE, "..", "processed")

data     = pd.read_csv(os.path.join(RAW_DIR, "all_data_176.csv"))
crosswalk= pd.read_csv(os.path.join(RAW_DIR, "line_crosswalk.csv"))
company  = pd.read_csv(os.path.join(RAW_DIR, "all_company_176.csv"))

# Merge line descriptions
data = data.merge(crosswalk, on="LINE", how="left")

# Add ATYPE label (source: NGQS user guide Appendix A)
ATYPE_LABELS = {
    "VL": "Volume (MMcf)",
    "PR": "Price ($/Mcf)",
    "PC": "Percentage",
    "CS": "Cost (thousand $)",
    "CT": "Count",
    "YA": "Capacity (MMcf) — Lines 8.1 & 8.2 only",
}
data["ATYPE_Label"] = data["ATYPE"].str.strip().map(ATYPE_LABELS)

# Merge company names — ID in all_data matches COMPANY_ID in all_company
company = company.rename(columns={"COMPANY_ID": "ID", "NAME1": "Name"})
data = data.merge(company[["ID", "Name"]], on="ID", how="left")

# Reorder: put Name, Description, and ATYPE_Label near the front
cols = ["YEAR", "ID", "Name", "ATYPE", "ATYPE_Label", "RKEY", "AREA1", "LINE", "Description", "VALUE", "REF_CODE", "REF_NAME"]
remaining = [c for c in data.columns if c not in cols]
data = data[cols + remaining]

out = os.path.join(OUT_DIR, "all_data_176_labeled.csv")
data.to_csv(out, index=False)
print(f"Saved {len(data):,} rows → {out}")

unmatched_lines = data.loc[data["Description"].isna(), "LINE"].unique()
if len(unmatched_lines):
    print(f"Warning: {len(unmatched_lines)} LINE values not in crosswalk: {sorted(unmatched_lines)}")

unmatched_atype = data.loc[data["ATYPE_Label"].isna(), "ATYPE"].str.strip().unique()
if len(unmatched_atype):
    print(f"Warning: {len(unmatched_atype)} ATYPE values not in label map: {sorted(unmatched_atype)}")

unmatched_cos = data.loc[data["Name"].isna(), "ID"].nunique()
if unmatched_cos:
    print(f"Warning: {unmatched_cos} company IDs not found in all_company_176.csv")
