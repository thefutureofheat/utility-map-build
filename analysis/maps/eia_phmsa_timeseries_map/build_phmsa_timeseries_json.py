#!/usr/bin/env python3
"""
Build phmsa_timeseries.json from phmsa_all_years.csv.

Output structure:
  {
    "18_KS": {                          # key = OPERATOR_ID_STOP
      "name": "ABBYVILLE, CITY OF",
      "state": "KS",
      "data": {
        "2004": { "MMILES_TOTAL": 2.5, "KNOWN_LEAKS": 0, ... },
        "2010": { ... },
        ...
      }
    },
    ...
  }

Null values are dropped from each year dict to minimize file size.
Floats are rounded to 3 decimal places.
"""

import os, json, math
import pandas as pd

HERE     = os.path.dirname(os.path.abspath(__file__))
SRC      = os.path.join(HERE, "phmsa_all_years.csv")
OUT_DIR  = HERE
OUT_FILE = os.path.join(OUT_DIR, "phmsa_timeseries.json")

# ---------------------------------------------------------------------------
# Columns to include in the timeseries JSON
# ---------------------------------------------------------------------------
KEY_COLS = ["OPERATOR_ID", "STOP", "REPORT_YEAR", "OPERATOR_NAME", "COMBINED_REPORT"]

METRIC_COLS = [
    # --- Infrastructure totals ---
    "MMILES_TOTAL", "NUM_SRVCS_TOTAL", "AVERAGE_LENGTH",

    # --- Material summary (mains) ---
    "MMILES_STEEL_UNP_BARE", "MMILES_STEEL_UNP_COATED",
    "MMILES_STEEL_CP_BARE", "MMILES_STEEL_CP_COATED",
    "MMILES_PLASTIC", "MMILES_CI", "MMILES_DI", "MMILES_CU", "MMILES_OTHER",

    # --- Plastic subtypes ---
    "MMILES_PE_TOTAL", "MMILES_ABS_TOTAL", "MMILES_OTH_PLSTC_TOTAL",

    # --- Size distribution (mains totals) ---
    "MMILES_LT2IN_TOTAL", "MMILES_2IN_TO_4IN_TOTAL",
    "MMILES_4IN_TO_8IN_TOTAL", "MMILES_8IN_TO_12IN_TOTAL", "MMILES_GT12IN_TOTAL",

    # --- Decade-installed mains ---
    "MMILES_BY_DCD_UNK",
    "MMILES_BY_DCD_PRE1940",     "MMILES_BY_DCD_1940_TO_1949",
    "MMILES_BY_DCD_1950_TO_1959","MMILES_BY_DCD_1960_TO_1969",
    "MMILES_BY_DCD_1970_TO_1979","MMILES_BY_DCD_1980_TO_1989",
    "MMILES_BY_DCD_1990_TO_1999","MMILES_BY_DCD_2000_TO_2009",
    "MMILES_BY_DCD_2010_TO_2019","MMILES_BY_DCD_2020_TO_2029",
    "MMILES_BY_DCD_TOTAL",

    # --- Decade-installed services ---
    "NUM_SRVS_BY_DCD_UNK",
    "NUM_SRVS_BY_DCD_PRE1940",     "NUM_SRVS_BY_DCD_1940_TO_1949",
    "NUM_SRVS_BY_DCD_1950_TO_1959","NUM_SRVS_BY_DCD_1960_TO_1969",
    "NUM_SRVS_BY_DCD_1970_TO_1979","NUM_SRVS_BY_DCD_1980_TO_1989",
    "NUM_SRVS_BY_DCD_1990_TO_1999","NUM_SRVS_BY_DCD_2000_TO_2009",
    "NUM_SRVS_BY_DCD_2010_TO_2019","NUM_SRVS_BY_DCD_2020_TO_2029",
    "NUM_SRVS_BY_DCD_TOTAL",

    # --- Service counts by material ---
    "NUM_SRVS_PLASTIC", "NUM_SRVS_CI", "NUM_SRVS_DI", "NUM_SRVS_CU",
    "NUM_SRVS_OTHER", "NUM_SRVS_STEEL_CP_COATED",
    "NUM_SRVS_STEEL_UNP_BARE", "NUM_SRVS_STEEL_UNP_COATED", "NUM_SRVS_STEEL_CP_BARE",

    # --- Leak summary ---
    "KNOWN_LEAKS", "FED_LAND_LEAKS_REPAIRED",
    "MECHANICAL_JOINT_LEAKS", "PERCENT_UNACC_GAS",

    # --- Leaks by cause — mains ---
    "TOTAL_LEAKS_COR_MAINS", "TOTAL_LEAKS_NF_MAINS", "TOTAL_LEAKS_EX_MAINS",
    "TOTAL_LEAKS_OF_DAM_MAINS", "TOTAL_LEAKS_MAT_WELD_MAINS",
    "TOTAL_LEAKS_EQ_MAINS", "TOTAL_LEAKS_OP_MAINS", "TOTAL_LEAKS_OT_MAINS",

    # --- Leaks by cause — services ---
    "TOTAL_LEAKS_COR_SRVS", "TOTAL_LEAKS_NF_SRVS", "TOTAL_LEAKS_EX_SRVS",
    "TOTAL_LEAKS_OF_DAM_SRVS", "TOTAL_LEAKS_MAT_WELD_SRVS",
    "TOTAL_LEAKS_EQ_SRVS", "TOTAL_LEAKS_OP_SRVS", "TOTAL_LEAKS_OT_SRVS",

    # --- Hazardous leaks by cause — mains ---
    "TOTAL_HAZLEAKS_COR_MAINS", "TOTAL_HAZLEAKS_NF_MAINS", "TOTAL_HAZLEAKS_EX_MAINS",
    "TOTAL_HAZLEAKS_OF_DAM_MAINS", "TOTAL_HAZLEAKS_MAT_WELD_MAINS",
    "TOTAL_HAZLEAKS_EQ_MAINS", "TOTAL_HAZLEAKS_OP_MAINS", "TOTAL_HAZLEAKS_OT_MAINS",

    # --- Hazardous leaks by cause — services ---
    "TOTAL_HAZLEAKS_COR_SRVS", "TOTAL_HAZLEAKS_NF_SRVS", "TOTAL_HAZLEAKS_EX_SRVS",
    "TOTAL_HAZLEAKS_OF_DAM_SRVS", "TOTAL_HAZLEAKS_MAT_WELD_SRVS",
    "TOTAL_HAZLEAKS_EQ_SRVS", "TOTAL_HAZLEAKS_OP_SRVS", "TOTAL_HAZLEAKS_OT_SRVS",

    # --- Excavation damage prevention (present ~2015+) ---
    "PARTDTOTDAMAGES", "PARTDTOTTICKETS",
]


def clean_val(v):
    """Return None for missing/inf; coerce numeric strings to float; round floats to 3 dp."""
    if v is None:
        return None
    # Coerce strings that should be numbers (e.g. object-dtype columns from older Excel files)
    if isinstance(v, str):
        v = v.strip()
        if v == '' or v.lower() in ('nan', 'none', 'null', 'na', 'n/a', '#n/a'):
            return None
        try:
            v = float(v)
        except ValueError:
            return v  # genuinely non-numeric string — keep as-is
    try:
        if math.isnan(v) or math.isinf(v):
            return None
        if isinstance(v, float):
            return round(v, 3)
        return v
    except TypeError:
        return v if v == v else None  # catches NaT-style objects


def main():
    print(f"Loading {SRC} ...")
    df = pd.read_csv(SRC, low_memory=False)
    print(f"  {len(df):,} rows × {len(df.columns)} columns")

    # Only keep columns we need
    keep = KEY_COLS + [c for c in METRIC_COLS if c in df.columns]
    missing = [c for c in METRIC_COLS if c not in df.columns]
    if missing:
        print(f"  WARNING: {len(missing)} metric columns not found and will be skipped:")
        for c in missing:
            print(f"    {c}")
    df = df[keep].copy()

    df["OPERATOR_ID"] = df["OPERATOR_ID"].astype(int)
    df["REPORT_YEAR"] = df["REPORT_YEAR"].astype(int)
    if "COMBINED_REPORT" not in df.columns:
        df["COMBINED_REPORT"] = 0
    df["COMBINED_REPORT"] = df["COMBINED_REPORT"].fillna(0).astype(int)

    out = {}
    metric_cols_present = [c for c in METRIC_COLS if c in df.columns]
    has_combined_col = "COMBINED_REPORT" in df.columns

    for (op_id, stop), grp in df.groupby(["OPERATOR_ID", "STOP"]):
        key = f"{op_id}_{stop}"
        # Most recent name for the operator (names can change slightly over years)
        name = grp.sort_values("REPORT_YEAR")["OPERATOR_NAME"].iloc[-1]

        year_data = {}
        for row in grp.itertuples(index=False):
            year_str = str(row.REPORT_YEAR)
            rec = {}
            for col in metric_cols_present:
                v = clean_val(getattr(row, col))
                if v is not None:
                    rec[col] = v
            # Include combined-report flag only when set (keeps JSON compact)
            if has_combined_col and getattr(row, "COMBINED_REPORT", 0):
                rec["COMBINED_REPORT"] = True
            year_data[year_str] = rec

        out[key] = {"name": name, "state": stop, "data": year_data}

    print(f"\nBuilding JSON for {len(out):,} operator-state keys ...")

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_FILE, "w") as f:
        json.dump(out, f, separators=(",", ":"))

    size_mb = os.path.getsize(OUT_FILE) / 1e6
    print(f"\nWrote {OUT_FILE}")
    print(f"  File size: {size_mb:.1f} MB")
    print(f"  Keys (operator-state pairs): {len(out):,}")

    # Sample verification
    sample_key = "18_KS"
    if sample_key in out:
        entry = out[sample_key]
        print(f"\nSample — {sample_key} ({entry['name']}):")
        years_avail = sorted(entry["data"].keys())
        print(f"  Years present: {years_avail}")
        yr = years_avail[-1]
        sample_rec = entry["data"][yr]
        print(f"  {yr} data ({len(sample_rec)} non-null fields):")
        for k, v in list(sample_rec.items())[:10]:
            print(f"    {k}: {v}")
        if len(sample_rec) > 10:
            print(f"    ... (+{len(sample_rec)-10} more)")

    # Coverage report
    print(f"\nColumn coverage across all year-records:")
    total_recs = sum(len(e["data"]) for e in out.values())
    col_counts = {}
    for entry in out.values():
        for yr_data in entry["data"].values():
            for col in yr_data:
                col_counts[col] = col_counts.get(col, 0) + 1
    for col in metric_cols_present:
        pct = 100 * col_counts.get(col, 0) / total_recs
        print(f"  {col:<45} {pct:5.1f}%")

    print("\nDone.")


if __name__ == "__main__":
    main()
