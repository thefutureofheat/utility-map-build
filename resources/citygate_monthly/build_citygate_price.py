"""
build_citygate_price.py

Computes annual volume-weighted average citygate prices from EIA monthly data:
  - NG_PRI_SUM_A_EPG0_PG1_DMCF_M.xls  : monthly citygate price ($/Mcf), all states
  - NG_CONS_SUM_A_EPG0_VGT_MMCF_M.xls : monthly natural gas delivered to consumers (MMcf), all states

Annual price = sum(price_i * volume_i) / sum(volume_i) for each state/year.
Units are kept in $/Mcf to match the existing CITYGATE_PRICE constant in eia_phmsa_map.html.

Output: citygate_price_monthly_weighted.json
  { "AL": { "1997": 3.45, ... }, "AK": { ... }, ... }
"""

import xlrd
import json
import os
from collections import defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

PRICE_FILE  = os.path.join(SCRIPT_DIR, "NG_PRI_SUM_A_EPG0_PG1_DMCF_M.xls")
VOLUME_FILE = os.path.join(SCRIPT_DIR, "NG_CONS_SUM_A_EPG0_VGT_MMCF_M.xls")
OUT_FILE    = os.path.join(SCRIPT_DIR, "citygate_price_monthly_weighted.json")

# ── helpers ────────────────────────────────────────────────────────────────────

def excel_date_to_year_month(serial):
    """Convert Excel serial date to (year, month) tuple."""
    dt = xlrd.xldate_as_tuple(serial, 0)  # datemode 0 = 1900 epoch
    return dt[0], dt[1]

def parse_sheet(path):
    """
    Returns: {state_code: {(year, month): value}}
    Skips the US aggregate column (N3050US3 / N3060US2).
    """
    wb = xlrd.open_workbook(path)
    ws = wb.sheet_by_name("Data 1")

    # Row 1: source keys, e.g. N3050AL3 → state = 'AL'
    keys = ws.row_values(1)
    state_cols = {}  # col_index → state_code
    for col, key in enumerate(keys):
        if isinstance(key, str) and len(key) == 8 and key[0] == "N":
            state = key[5:7]          # characters 5-6 are the 2-letter state
            if state != "US":
                state_cols[col] = state

    data = defaultdict(dict)          # state → {(year, month): value}

    for row in range(3, ws.nrows):
        date_val = ws.cell_value(row, 0)
        if not isinstance(date_val, float) or date_val == 0:
            continue
        try:
            year, month = excel_date_to_year_month(date_val)
        except Exception:
            continue

        for col, state in state_cols.items():
            val = ws.cell_value(row, col)
            if isinstance(val, float) and val > 0:
                data[state][(year, month)] = val

    return data


# ── load monthly prices and volumes ───────────────────────────────────────────

print("Loading monthly prices …")
prices = parse_sheet(PRICE_FILE)

print("Loading monthly volumes …")
volumes = parse_sheet(VOLUME_FILE)

all_states = sorted(set(prices.keys()) | set(volumes.keys()))
print(f"States with price data:  {len(prices)}")
print(f"States with volume data: {len(volumes)}")

# ── compute annual volume-weighted averages ────────────────────────────────────

result = {}

for state in all_states:
    p_data = prices.get(state, {})
    v_data = volumes.get(state, {})

    # Collect years that appear in both datasets
    years = set()
    for (yr, mo) in p_data:
        years.add(yr)

    annual = {}
    for yr in sorted(years):
        months_with_both = [
            mo for mo in range(1, 13)
            if (yr, mo) in p_data and (yr, mo) in v_data
        ]
        months_price_only = [
            mo for mo in range(1, 13)
            if (yr, mo) in p_data and (yr, mo) not in v_data
        ]

        if months_with_both:
            # Volume-weighted average over months that have both series
            total_rev = sum(p_data[(yr, mo)] * v_data[(yr, mo)] for mo in months_with_both)
            total_vol = sum(v_data[(yr, mo)] for mo in months_with_both)
            avg = round(total_rev / total_vol, 2) if total_vol > 0 else None
        elif months_price_only:
            # Fall back to simple average if no volume data for this year
            avg = round(sum(p_data[(yr, mo)] for mo in months_price_only) / len(months_price_only), 2)
        else:
            avg = None

        if avg is not None:
            annual[str(yr)] = avg

    if annual:
        result[state] = annual

# ── write output ───────────────────────────────────────────────────────────────

with open(OUT_FILE, "w") as f:
    json.dump(result, f, separators=(",", ":"))

print(f"\nWrote {OUT_FILE}")
print(f"States: {len(result)}")

# Quick sanity check: Oklahoma 2021
ok = result.get("OK", {})
print(f"\nOK 2021 volume-weighted avg:  ${ok.get('2021', 'N/A')}/Mcf  (EIA annual was $19.27)")
print(f"OK 2020: ${ok.get('2020', 'N/A')}   OK 2022: ${ok.get('2022', 'N/A')}")

# Show OK 2021 month count used
p_ok = prices.get("OK", {})
v_ok = volumes.get("OK", {})
both = [(mo, round(p_ok[(2021,mo)],2), round(v_ok[(2021,mo)],1))
        for mo in range(1,13) if (2021,mo) in p_ok and (2021,mo) in v_ok]
print(f"\nOK 2021 month-by-month (price, volume):")
for mo, p, v in both:
    print(f"  Month {mo:>2}: ${p:>6.2f}/Mcf  {v:>8,.0f} MMcf  revenue={p*v:>12,.0f}")
