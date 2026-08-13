#!/Users/noahrauschkolb/Documents/energymap/venv/bin/python3
"""
5_join_gas_financials.py
========================
Joins gasfinancials.xlsx financial attributes onto gas_territories.geojson
by matching on Company name + State, using normalized text matching with
a fuzzy fallback.

Output: gas_territories_v2.geojson  (never touches original)

Financial columns added to each matched feature:
  fin_company           – matched company name from spreadsheet
  fin_parent            – ultimate parent company
  fin_utility_key       – EIA utility ID
  fin_revenue_000       – Total Retail Revenue ($000)
  fin_customers         – Total Retail Customers (actual)
  fin_sales_mcf         – Total Retail Sales (Mcf)
  fin_avg_rev_per_cust  – Average Revenue per Customer ($/customer)
  fin_avg_price_mcf     – Average Customer Price ($/Mcf)
  fin_res_price_mcf     – Average Residential Price ($/Mcf)
  fin_com_price_mcf     – Average Commercial Price ($/Mcf)
  fin_ind_price_mcf     – Average Industrial Price ($/Mcf)
  fin_power_price_mcf   – Average Sale to Power Plants Price ($/Mcf)
"""

import json
import re
import sys
from difflib import get_close_matches

try:
    import openpyxl
except ImportError:
    print("Installing openpyxl …")
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "openpyxl", "-q"], check=True)
    import openpyxl

# ── Paths ────────────────────────────────────────────────────────────────────
XLSX_PATH   = "../data/sources/gasfinancials.xlsx"
GEO_IN      = "../../../utility_territories/raw/gas_territories.geojson"
GEO_OUT     = "../data/processed/gas_territories_v2.geojson"

# ── Normalization ─────────────────────────────────────────────────────────────
def normalize(s: str) -> str:
    """Lower-case, strip common legal suffixes and punctuation."""
    s = str(s).lower().strip()
    for pat in [
        r'\bllc\b', r'\bl\.l\.c\.', r'\binc\.?', r'\bcorp\.?',
        r'\bco\.?\b', r'\bcompany\b', r'\bcorporation\b', r'\bltd\.?',
    ]:
        s = re.sub(pat, '', s)
    s = re.sub(r'[,\.\-&]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


# ── Manual overrides ──────────────────────────────────────────────────────────
# Maps (normalized_GEO_name, STATE) -> normalized_EXCEL_name
# These fire BEFORE fuzzy matching when the auto-matcher fails or gets it wrong.
MANUAL_GEO_TO_EXCEL = {
    # Avista
    ('avista', 'WA'): 'avista oration',
    ('avista', 'ID'): 'avista oration',
    ('avista', 'OR'): 'avista oration',
    ('avista corp', 'WA'): 'avista oration',
    ('avista corp', 'ID'): 'avista oration',
    ('avista corp', 'OR'): 'avista oration',
    # Atmos (all Texas features named "ATMOS ENERGY CORPORATION" map to Mid-Tex)
    ('atmos energy oration', 'TX'): 'atmos energy mid tex div',
    ('atmos energy   lousiana division', 'TX'): 'atmos energy louisiana div',
    ('atmos energy', 'TX'): 'atmos energy mid tex div',
    ('atmos energy', 'LA'): 'atmos energy louisiana div',
    ('atmos energy', 'KY'): 'atmos energy kentucky div',
    ('atmos energy', 'CO'): 'atmos energy colorado kansas',
    ('atmos energy', 'KS'): 'atmos energy colorado kansas',
    ('atmos energy', 'TN'): 'atmos energy mid states div',
    ('atmos energy', 'VA'): 'atmos energy mid states div',
    ('atmos energy', 'MS'): 'atmos energy mississippi valle',
    # Alabama Gas Corp = Spire Alabama
    ('alabama gas oration', 'AL'): 'spire alabama',
    ('alabama gas', 'AL'): 'spire alabama',
    # Spire Gulf
    ('spire gulf', 'AL'): 'spire gulf',
    # Laclede / Spire Missouri
    ('laclede gas', 'MO'): 'spire missouri',
    # Mississippi Valley Gas / Spire MS
    ('mississippi valley gas', 'MS'): 'spire mississippi',
    # Nicor Gas = Northern Illinois Gas (parent Southern Co)
    ('nicor gas', 'IL'): 'northern illinois gas',
    # Minnesota Energy Resources
    ('minnesota energy resources', 'MN'): 'mn energy res png',
    # East Ohio Gas = The East Ohio Gas Company
    ('east ohio gas', 'OH'): 'the east ohio gas',
    ('east ohio gas ominion', 'OH'): 'the east ohio gas',
    # Black Hills Energy (multiple states)
    ('black hills energy', 'SD'): 'black hills gas distribution',
    ('black hills energy', 'CO'): 'black hills colorado gas',
    ('black hills energy', 'NE'): 'black hills nebraska gas',
    ('black hills energy', 'WY'): 'black hills gas distribution',
    ('black hills energy', 'KS'): 'black hills kansas gas utility',
    ('black hills energy', 'IA'): 'black hills iowa gas utility',
    ('black hills energy', 'AR'): 'black hills energy arkansas',
    # Chesapeake Utilities
    ('chesapeake utilities oration', 'DE'): 'chesapeake util delaware div',
    ('chesapeake utilities oration', 'FL'): 'chesapeake util florida div',
    ('chesapeake utilities oration', 'MD'): 'chesapeake util maryland div',
    # Columbia Gas of Maryland / Washington
    ('columbia gas of washington maryland', 'MD'): 'columbia gas of maryland orporated',
    # Dominion Hope Gas = Hope Gas
    ('dominion hope gas', 'WV'): 'hope gas',
    # NYS Electric and Gas
    ('nys electric and gas', 'NY'): 'new york state electric gas oration',
    # Public Service Company of NC (SC territory)
    ('public service of north carolina', 'SC'): 'public service of north carolina orporated',
    # Alabama Gas Corp
    ('alabama gas', 'AL'): 'spire alabama',
    # Equitable Gas (WV/PA)
    ('equitable gas wv', 'WV'): 'equitable gas',
    ('equitable gas peoples natural gas', 'WV'): 'equitable gas',
    # Northwest Natural
    ('northwest natural gas', 'OR'): 'northwest natural gas',
    ('northwest natural gas', 'WA'): 'northwest natural gas',
    # National Grid (MA, NY)
    ('national grid', 'MA'): 'boston gas',
    ('national grid', 'NY'): 'keyspan gas east oration',
    # Washington Gas
    ('washington gas', 'DC'): 'washington gas light',
    ('washington gas', 'MD'): 'washington gas light',
    ('washington gas', 'VA'): 'washington gas light',
    # Ameren Illinois (MO features show "AMEREN ILLINOIS" in GeoJSON)
    ('ameren illinois', 'MO'): 'ameren illinois oration',
    # Summit Natural Gas
    ('summit natural gas', 'ME'): 'summit utilities arkansas',  # placeholder – ME not in Excel
    ('summit natural gas', 'CO'): 'summit natural gas of missouri',
    # Energy West
    ('energy west great falls', 'MT'): 'energy west   great falls',
    ('energy west wyoming', 'WY'): 'energy west   great falls',
    ('energy west gas natural', 'MT'): 'energy west   great falls',
    # Narragansett Electric Gas Division
    ('narragansett electric oration gas division of ri', 'RI'): 'the narragansett electric',
    # UGI Central Penn Gas
    ('ugi central penn gas', 'PA'): 'ugi central penn gas',
}


# ── Load Excel ─────────────────────────────────────────────────────────────────
print("Loading Excel …")
wb = openpyxl.load_workbook(XLSX_PATH)
ws = wb.active
rows_iter = ws.iter_rows(values_only=True)
headers = list(next(rows_iter))

# Map header names to short output keys
COL_MAP = {
    'Company':                                    'fin_company',
    'Ultimate Parent':                            'fin_parent',
    'Utility Key':                                'fin_utility_key',
    'State':                                      '_state',     # internal use only
    'Total Retail Revenue ($000)':               'fin_revenue_000',
    'Total Retail Customers (actual)':           'fin_customers',
    'Total Retail Sales (Mcf)':                  'fin_sales_mcf',
    'Average Revenue per Ult Customer ($/customer)': 'fin_avg_rev_per_cust',
    'Average Ult Customer Price ($/Mcf)':        'fin_avg_price_mcf',
    'Average Residential Price ($/Mcf)':         'fin_res_price_mcf',
    'Average Commercial Price ($/Mcf)':          'fin_com_price_mcf',
    'Average Industrial Price ($/Mcf)':          'fin_ind_price_mcf',
    'Average Sale to Power Plants Price ($/Mcf)':'fin_power_price_mcf',
}

excel_records = []   # list of dicts
for row in rows_iter:
    if not row[0] or not row[3]:
        continue
    d = {}
    for i, h in enumerate(headers):
        key = COL_MAP.get(h)
        if key:
            val = row[i]
            # Convert 'NA' strings to None, keep numeric as-is
            if val == 'NA' or val == '' or val is None:
                val = None
            d[key] = val
    excel_records.append(d)

print(f"  Loaded {len(excel_records)} Excel rows")


# ── Build lookup structures ─────────────────────────────────────────────────
# Primary: (norm_name, STATE) -> list of Excel record dicts
excel_by_norm_state = {}
for rec in excel_records:
    company = rec.get('fin_company') or ''
    state   = (rec.get('_state') or '').strip().upper()
    key     = (normalize(company), state)
    excel_by_norm_state.setdefault(key, []).append(rec)

# For fuzzy matching: state -> set of normalized names
excel_names_by_state = {}
for (name, state) in excel_by_norm_state:
    excel_names_by_state.setdefault(state, set()).add(name)


# ── Load GeoJSON ──────────────────────────────────────────────────────────────
print("Loading GeoJSON …")
with open(GEO_IN) as f:
    gj = json.load(f)
features = gj['features']
print(f"  Loaded {len(features)} gas territory features")


# ── Match and join ─────────────────────────────────────────────────────────────
FUZZY_CUTOFF = 0.72

matched   = 0
ambiguous = 0
unmatched = 0

for feat in features:
    props = feat['properties']
    geo_name = props.get('NAME', '')
    state    = (props.get('STATE') or '').strip().upper()
    gn       = normalize(geo_name)

    records = None

    # 1) Manual override: GEO name → EXCEL name
    excel_name_override = MANUAL_GEO_TO_EXCEL.get((gn, state))
    if excel_name_override:
        en_norm = normalize(excel_name_override)
        records = excel_by_norm_state.get((en_norm, state))

    # 2) Direct normalized match
    if records is None:
        key = (gn, state)
        if key in excel_by_norm_state:
            records = excel_by_norm_state[key]

    # 3) Fuzzy match within same state
    if records is None:
        excel_names = excel_names_by_state.get(state, set())
        closes = get_close_matches(gn, excel_names, n=1, cutoff=FUZZY_CUTOFF)
        if closes:
            records = excel_by_norm_state.get((closes[0], state))

    # Merge financial attributes
    if records:
        if len(records) > 1:
            ambiguous += 1
        # Use first (or only) matching record
        rec = records[0]
        for k, v in rec.items():
            if k != '_state':
                props[k] = v
        matched += 1
    else:
        # Set all financial fields to None so downstream code can test presence
        for col_key in COL_MAP.values():
            if col_key != '_state':
                props.setdefault(col_key, None)
        unmatched += 1

print(f"\n  Matched:   {matched}")
print(f"  Ambiguous: {ambiguous}  (used first record)")
print(f"  Unmatched: {unmatched}")


# ── Write output ────────────────────────────────────────────────────────────────
print(f"\nWriting {GEO_OUT} …")
with open(GEO_OUT, 'w') as f:
    json.dump(gj, f, separators=(',', ':'))

size_mb = __import__('os').path.getsize(GEO_OUT) / 1e6
print(f"  Done — {size_mb:.1f} MB")
print("\nFinished.")
