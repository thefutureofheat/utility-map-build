import os
import xlrd
import openpyxl
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RAW  = os.path.join(HERE, '..', '..', 'raw')
OUT  = os.path.join(HERE, '..', 'outputs')

# ── helpers ──────────────────────────────────────────────────────────────────

def to_float(v):
    try:
        return float(v) if v not in (None, '', ' ') else 0.0
    except (TypeError, ValueError):
        return 0.0

# ── 1970-1989 (.xls, 4 sheets with varying layouts) ─────────────────────────
#
# Sheet '70-79': header row 6, data from row 7, year in col 0 (2-digit)
#   totals: Steel=27, WI=36, CI=45, DI=54, Cu=63, Plastic=72, Other=81
#
# Sheet '80-81': same layout but cols shifted by 4
#   totals: Steel=31, WI=40, CI=49, DI=58, Cu=67, Plastic=76, Other=85
#
# Sheet '82-83': same as 80-81 but data starts row 8
#
# Sheet '84-89': different layout, header row 6, data row 7, year in col 1 (4-digit)
#   Steel (bare/coated/CP) at cols 5-8; col 15 = total steel
#   Plastic=9, Cast/Wrought Iron=10, Ductile Iron=11, Copper=12, Other=13+14

def _load_xls_sheet_7x(ws, data_start, yr_col, totals):
    """Load a sheet where totals are at fixed column indices."""
    rows = []
    for r in range(data_start, ws.nrows):
        row = ws.row_values(r)
        yr_raw = row[yr_col]
        if not yr_raw:
            continue
        try:
            yr = int(yr_raw)
        except (ValueError, TypeError):
            continue
        if yr < 100:
            yr += 1900
        rows.append({
            'year':         yr,
            'steel':        to_float(row[totals['steel']]),
            'wrought_iron': to_float(row[totals['wrought_iron']]),
            'cast_iron':    to_float(row[totals['cast_iron']]),
            'ductile_iron': to_float(row[totals['ductile_iron']]),
            'copper':       to_float(row[totals['copper']]),
            'plastic':      to_float(row[totals['plastic']]),
            'other':        to_float(row[totals['other']]),
        })
    return rows


def load_1970_1989():
    path = os.path.join(RAW, 'annual_gas_distribution_1970_2003',
                        'annual_gas_distribution_1970_1989.xls')
    wb = xlrd.open_workbook(path)
    rows = []

    # Sheet 70-79
    rows += _load_xls_sheet_7x(
        wb.sheet_by_name('70-79'), data_start=7, yr_col=0,
        totals=dict(steel=27, wrought_iron=36, cast_iron=45,
                    ductile_iron=54, copper=63, plastic=72, other=81))

    # Sheet 80-81
    rows += _load_xls_sheet_7x(
        wb.sheet_by_name('80-81'), data_start=7, yr_col=0,
        totals=dict(steel=31, wrought_iron=40, cast_iron=49,
                    ductile_iron=58, copper=67, plastic=76, other=85))

    # Sheet 82-83 (data starts at row 8)
    rows += _load_xls_sheet_7x(
        wb.sheet_by_name('82-83'), data_start=8, yr_col=0,
        totals=dict(steel=31, wrought_iron=40, cast_iron=49,
                    ductile_iron=58, copper=67, plastic=76, other=85))

    # Sheet 84-89: different layout
    ws = wb.sheet_by_name('84-89')
    for r in range(7, ws.nrows):
        row = ws.row_values(r)
        yr_raw = row[1]
        if not yr_raw:
            continue
        try:
            yr = int(yr_raw)
        except (ValueError, TypeError):
            continue
        rows.append({
            'year':         yr,
            'steel':        to_float(row[5]) + to_float(row[6]) + to_float(row[7]) + to_float(row[8]),
            'plastic':      to_float(row[9]),
            'cast_iron':    to_float(row[10]),
            'ductile_iron': to_float(row[11]),
            'copper':       to_float(row[12]),
            'other':        to_float(row[13]) + to_float(row[14]),
            'wrought_iron': 0.0,
        })

    return pd.DataFrame(rows)


# ── 1990-2003 (.xlsx, old B1M_* columns, header in row 0) ────────────────────
# Cols (0-indexed after header): YR=1, B1M_1..4=15-18 (steel), B1M_5=19 (plastic),
# B1M_6=20 (cast/wrought iron), B1M_7=21 (ductile iron), B1M_8=22 (copper),
# B1M_9=23, B1M_10=24 (other)

def load_xlsx_old(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = []
    headers = None
    for r in ws.iter_rows(values_only=True):
        if headers is None:
            headers = list(r)
            # Strip trailing spaces from header names
            h = {str(v).strip(): i for i, v in enumerate(headers) if v}
            continue
        yr = r[h.get('YR', 1)]
        if not yr:
            continue
        def g(col): return to_float(r[h[col]]) if col in h else 0.0
        rows.append({
            'year': int(yr),
            'steel':        g('B1M_1') + g('B1M_2') + g('B1M_3') + g('B1M_4'),
            'plastic':      g('B1M_5'),
            'cast_iron':    g('B1M_6'),
            'ductile_iron': g('B1M_7'),
            'copper':       g('B1M_8'),
            'other':        g('B1M_9') + g('B1M_10'),
            'wrought_iron': 0.0,
        })
    wb.close()
    return pd.DataFrame(rows)


# ── 2004-2009 (.xlsx, same B1M_* but different column positions) ─────────────
# Header row 0: YR=col2, B1M_1=col18 ... B1MT=col28

def load_xlsx_2004(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = []
    headers = None
    for r in ws.iter_rows(values_only=True):
        if headers is None:
            headers = list(r)
            h = {str(v).strip(): i for i, v in enumerate(headers) if v}
            continue
        yr = r[h.get('YR', 2)]
        if not yr:
            continue
        def g(col): return to_float(r[h[col]]) if col in h else 0.0
        rows.append({
            'year': int(yr),
            'steel':        g('B1M_1') + g('B1M_2') + g('B1M_3') + g('B1M_4'),
            'plastic':      g('B1M_5'),
            'cast_iron':    g('B1M_6'),
            'ductile_iron': g('B1M_7'),
            'copper':       g('B1M_8'),
            'other':        g('B1M_9') + g('B1M_10'),
            'wrought_iron': 0.0,
        })
    wb.close()
    return pd.DataFrame(rows)


# ── 2010-2024 (.xlsx, MMILES_* columns, header in row 2) ─────────────────────

def load_xlsx_new(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = []
    headers = None
    skip = 0
    for r in ws.iter_rows(values_only=True):
        # First two rows are notes, row 3 (0-indexed 2) is header
        if skip < 2:
            skip += 1
            continue
        if headers is None:
            headers = list(r)
            h = {v: i for i, v in enumerate(headers) if v}
            continue
        yr = r[h.get('REPORT_YEAR', 1)]
        if not yr:
            continue
        def g(col): return to_float(r[h[col]]) if col in h else 0.0
        rows.append({
            'year': int(yr),
            'steel':        g('MMILES_STEEL_UNP_BARE') + g('MMILES_STEEL_UNP_COATED')
                          + g('MMILES_STEEL_CP_BARE')  + g('MMILES_STEEL_CP_COATED'),
            'plastic':      g('MMILES_PLASTIC'),
            'cast_iron':    g('MMILES_CI'),
            'ductile_iron': g('MMILES_DI'),
            'copper':       g('MMILES_CU'),
            'other':        g('MMILES_OTHER'),
            'wrought_iron': 0.0,
        })
    wb.close()
    return pd.DataFrame(rows)


# ── 2017-2024 (.csv) ──────────────────────────────────────────────────────────

def load_csv(path):
    df = pd.read_csv(path, low_memory=False, encoding='latin-1')
    def g(col): return pd.to_numeric(df[col], errors='coerce').fillna(0) if col in df.columns else 0
    out = pd.DataFrame({
        'year':         pd.to_numeric(df['REPORT_YEAR'], errors='coerce'),
        'steel':        g('MMILES_STEEL_UNP_BARE') + g('MMILES_STEEL_UNP_COATED')
                      + g('MMILES_STEEL_CP_BARE')  + g('MMILES_STEEL_CP_COATED'),
        'plastic':      g('MMILES_PLASTIC'),
        'cast_iron':    g('MMILES_CI'),
        'ductile_iron': g('MMILES_DI'),
        'copper':       g('MMILES_CU'),
        'other':        g('MMILES_OTHER') + g('MMILES_RCI'),
        'wrought_iron': 0.0,
    })
    return out.dropna(subset=['year'])


# ── load all data ─────────────────────────────────────────────────────────────

frames = []

# 1970-1989
frames.append(load_1970_1989())

# 1990-2003
dir1 = os.path.join(RAW, 'annual_gas_distribution_1970_2003')
for yr in range(1990, 2004):
    p = os.path.join(dir1, f'annual_gas_distribution_{yr}.xlsx')
    if os.path.exists(p):
        frames.append(load_xlsx_old(p))

# 2004-2009
dir2 = os.path.join(RAW, 'annual_gas_distribution_2004_2009')
for yr in range(2004, 2010):
    p = os.path.join(dir2, f'annual_gas_distribution_{yr}.xlsx')
    if os.path.exists(p):
        frames.append(load_xlsx_2004(p))

# 2010-2016 xlsx (use xlsx for these; CSVs start from 2017)
dir3 = os.path.join(RAW, 'annual_gas_distribution_2010_present')
for yr in range(2010, 2017):
    p = os.path.join(dir3, f'annual_gas_distribution_{yr}.xlsx')
    if os.path.exists(p):
        frames.append(load_xlsx_new(p))

# 2017-2024 CSV (prefer CSV over xlsx where both exist)
for yr in range(2017, 2025):
    p = os.path.join(dir3, f'GD AR {yr}.csv')
    if os.path.exists(p):
        frames.append(load_csv(p))

all_data = pd.concat(frames, ignore_index=True)

# Combine cast_iron + wrought_iron (same material, split across eras)
all_data['cast_wrought_iron'] = all_data['cast_iron'] + all_data['wrought_iron']
cols = ['year', 'steel', 'plastic', 'cast_wrought_iron', 'ductile_iron', 'copper', 'other']
all_data = all_data[cols]

# Sum across operators by year
annual = all_data.groupby('year').sum().reset_index().sort_values('year')
annual = annual[annual['year'].between(1970, 2024)]

print("Year range:", annual['year'].min(), '-', annual['year'].max())
print(annual.tail(5).to_string(index=False))

# ── plot ──────────────────────────────────────────────────────────────────────

PIPE_TYPES = {
    'plastic':          ('Plastic',            '#2196F3'),   # blue
    'steel':            ('Steel',              '#FF5722'),   # deep orange
    'cast_wrought_iron':('Cast/Wrought Iron',  '#607D8B'),   # blue-grey
    'ductile_iron':     ('Ductile Iron',       '#9C27B0'),   # purple
    'copper':           ('Copper',             '#FF9800'),   # amber
    'other':            ('Other',              '#9E9E9E'),   # grey
}

years = annual['year'].values
stack_data = np.array([annual[col].values for col in PIPE_TYPES])

fig, ax = plt.subplots(figsize=(14, 7))

polys = ax.stackplot(
    years,
    stack_data,
    labels=[v[0] for v in PIPE_TYPES.values()],
    colors=[v[1] for v in PIPE_TYPES.values()],
    alpha=0.88,
)

# Styling
ax.set_xlim(years[0], years[-1])
ax.set_ylim(0)
ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
ax.set_xlabel('Year', fontsize=12)
ax.set_ylabel('Miles of Distribution Pipe', fontsize=12)
ax.set_title('U.S. Natural Gas Distribution Piping\nMiles by Material, 1970–2024',
             fontsize=15, fontweight='bold', pad=14)

ax.tick_params(axis='both', labelsize=10)
ax.set_xticks(range(1970, 2025, 5))
ax.set_xticklabels(range(1970, 2025, 5), rotation=45, ha='right')

ax.grid(axis='y', linestyle='--', linewidth=0.5, alpha=0.5)
ax.spines[['top', 'right']].set_visible(False)

# Legend (reversed so top area is first)
handles, labels = ax.get_legend_handles_labels()
ax.legend(handles[::-1], labels[::-1],
          loc='upper left', fontsize=10, framealpha=0.85,
          title='Pipe Material', title_fontsize=10)

ax.annotate('Source: PHMSA Annual Report Data (Form 7100.1-1)',
            xy=(0.99, 0.01), xycoords='axes fraction',
            ha='right', va='bottom', fontsize=8, color='#555555')

plt.tight_layout()
out_path = os.path.join(OUT, 'pipe_miles_by_type.png')
plt.savefig(out_path, dpi=150, bbox_inches='tight')
print(f'\nSaved → {out_path}')

# ── second plot: 1990–present ─────────────────────────────────────────────────

annual_90 = annual[annual['year'] >= 1990]
years_90 = annual_90['year'].values
stack_90 = np.array([annual_90[col].values for col in PIPE_TYPES])

fig2, ax2 = plt.subplots(figsize=(14, 7))

ax2.stackplot(
    years_90,
    stack_90,
    labels=[v[0] for v in PIPE_TYPES.values()],
    colors=[v[1] for v in PIPE_TYPES.values()],
    alpha=0.88,
)

ax2.set_xlim(years_90[0], years_90[-1])
ax2.set_ylim(0)
ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
ax2.set_xlabel('Year', fontsize=12)
ax2.set_ylabel('Miles of Distribution Pipe', fontsize=12)
ax2.set_title('U.S. Natural Gas Distribution Piping\nMiles by Material, 1990–2024',
              fontsize=15, fontweight='bold', pad=14)

ax2.tick_params(axis='both', labelsize=10)
ax2.set_xticks(range(1990, 2025, 5))
ax2.set_xticklabels(range(1990, 2025, 5), rotation=45, ha='right')

ax2.grid(axis='y', linestyle='--', linewidth=0.5, alpha=0.5)
ax2.spines[['top', 'right']].set_visible(False)

handles2, labels2 = ax2.get_legend_handles_labels()
ax2.legend(handles2[::-1], labels2[::-1],
           loc='upper left', fontsize=10, framealpha=0.85,
           title='Pipe Material', title_fontsize=10)

ax2.annotate('Source: PHMSA Annual Report Data (Form 7100.1-1)',
             xy=(0.99, 0.01), xycoords='axes fraction',
             ha='right', va='bottom', fontsize=8, color='#555555')

plt.tight_layout()
out_path2 = os.path.join(OUT, 'pipe_miles_by_type_1990_present.png')
plt.savefig(out_path2, dpi=150, bbox_inches='tight')
print(f'Saved → {out_path2}')
