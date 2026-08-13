"""
Regional pipe vintage plots — snapshot (2024) + animated GIF (2010–2024).
Regions based on U.S. Census divisions, grouped into 5 macro-regions.
"""

import os, io
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import openpyxl
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
RAW  = os.path.join(HERE, '..', '..', 'raw')
OUT  = os.path.join(HERE, '..', 'outputs')
DIR  = os.path.join(RAW, 'annual_gas_distribution_2010_present')

# ── region definitions ────────────────────────────────────────────────────────

REGIONS = {
    'Northeast': ['CT', 'MA', 'ME', 'NH', 'NJ', 'NY', 'PA', 'RI', 'VT'],
    'Southeast': ['AL', 'AR', 'DE', 'FL', 'GA', 'KY', 'LA', 'MD', 'MS',
                  'NC', 'SC', 'TN', 'VA', 'WV', 'PR'],
    'Midwest':   ['IA', 'IL', 'IN', 'KS', 'MI', 'MN', 'MO', 'ND', 'NE',
                  'OH', 'SD', 'WI'],
    'Southwest': ['AZ', 'NM', 'OK', 'TX'],
    'West':      ['AK', 'CA', 'CO', 'HI', 'ID', 'MT', 'NV', 'OR', 'UT',
                  'WA', 'WY'],
}

STATE_TO_REGION = {st: reg for reg, states in REGIONS.items() for st in states}

REGION_ORDER  = ['Northeast', 'Southeast', 'Midwest', 'Southwest', 'West']
REGION_COLORS = {
    'Northeast': '#1565C0',
    'Southeast': '#2E7D32',
    'Midwest':   '#F57F17',
    'Southwest': '#B71C1C',
    'West':      '#6A1B9A',
}

DCD_COLS = [
    'MMILES_BY_DCD_PRE1940',
    'MMILES_BY_DCD_1940_TO_1949',
    'MMILES_BY_DCD_1950_TO_1959',
    'MMILES_BY_DCD_1960_TO_1969',
    'MMILES_BY_DCD_1970_TO_1979',
    'MMILES_BY_DCD_1980_TO_1989',
    'MMILES_BY_DCD_1990_TO_1999',
    'MMILES_BY_DCD_2000_TO_2009',
    'MMILES_BY_DCD_2010_TO_2019',
    'MMILES_BY_DCD_2020_TO_2029',
    'MMILES_BY_DCD_UNK',
]

DECADE_LABELS = [
    'Pre-1940', '1940s', '1950s', '1960s', '1970s',
    '1980s', '1990s', '2000s', '2010s', '2020s', 'Unknown',
]

DECADE_COLORS = [
    '#7B2D00', '#B84800', '#D97000', '#E8A000', '#C8C800',
    '#7DB030', '#2E9E5A', '#1A87A0', '#2055B8', '#4020C8', '#AAAAAA',
]


# ── loaders ───────────────────────────────────────────────────────────────────

def load_xlsx_regional(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = ws.iter_rows(min_row=3, values_only=True)
    headers = list(next(rows))
    h = {v: i for i, v in enumerate(headers) if v}
    state_col = h.get('OFFICE_ADDRESS_STATE') or h.get('HQ_ADDRESS_STATE')

    totals = {reg: {col: 0.0 for col in DCD_COLS} for reg in REGIONS}
    for row in rows:
        state = row[state_col] if state_col is not None else None
        region = STATE_TO_REGION.get(state)
        if region is None:
            continue
        for col in DCD_COLS:
            if col in h:
                val = row[h[col]]
                if isinstance(val, (int, float)) and val == val:
                    totals[region][col] += float(val)
    wb.close()
    return totals


def load_csv_regional(path):
    df = pd.read_csv(path, low_memory=False, encoding='latin-1')
    df['_region'] = df['OFFICE_ADDRESS_STATE'].map(STATE_TO_REGION)
    totals = {}
    for reg in REGIONS:
        sub = df[df['_region'] == reg]
        totals[reg] = {
            col: pd.to_numeric(sub[col], errors='coerce').fillna(0).sum()
            if col in sub.columns else 0.0
            for col in DCD_COLS
        }
    return totals


# ── load all years ─────────────────────────────────────────────────────────────

annual = {}
for yr in range(2010, 2017):
    p = os.path.join(DIR, f'annual_gas_distribution_{yr}.xlsx')
    if os.path.exists(p):
        annual[yr] = load_xlsx_regional(p)
        print(f'Loaded xlsx {yr}')

for yr in range(2017, 2025):
    p = os.path.join(DIR, f'GD AR {yr}.csv')
    if os.path.exists(p):
        annual[yr] = load_csv_regional(p)
        print(f'Loaded csv  {yr}')

years = sorted(annual.keys())
print('Years loaded:', years)

# Per-region y-axis max (fixed across all years for that region)
region_ymax = {}
for reg in REGION_ORDER:
    region_ymax[reg] = max(
        max(annual[yr][reg][col] for col in DCD_COLS)
        for yr in years
    ) * 1.20


# ── Plot 1: 2024 snapshot — one subplot per region ───────────────────────────

fig, axes = plt.subplots(2, 3, figsize=(18, 10))
axes = axes.flatten()

for ax, reg in zip(axes, REGION_ORDER):
    data = annual[2024][reg]
    vals = [data[c] for c in DCD_COLS]

    bars = ax.bar(DECADE_LABELS, vals, color=DECADE_COLORS,
                  edgecolor='white', linewidth=0.4)

    ymax = region_ymax[reg]
    for bar, val in zip(bars, vals):
        if val > ymax * 0.04:
            ax.text(bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + ymax * 0.015,
                    f'{val/1000:,.0f}k',
                    ha='center', va='bottom', fontsize=6.5)

    ax.set_ylim(0, ymax)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
    ax.set_title(reg, fontsize=13, fontweight='bold',
                 color=REGION_COLORS[reg], pad=6)
    ax.tick_params(axis='x', labelsize=7, rotation=45)
    ax.tick_params(axis='y', labelsize=8)
    ax.spines[['top', 'right']].set_visible(False)

# hide unused 6th subplot
axes[5].set_visible(False)

fig.suptitle('U.S. Natural Gas Distribution Pipe in Service by Installation Decade\n2024 Snapshot by Region',
             fontsize=15, fontweight='bold', y=1.01)
fig.text(0.5, -0.01, 'Installation Decade', ha='center', fontsize=11)
fig.text(-0.01, 0.5, 'Miles of Pipe in Service', va='center',
         rotation='vertical', fontsize=11)
fig.text(0.99, 0.01, 'Source: PHMSA Annual Report Data (Form 7100.1-1)',
         ha='right', fontsize=8, color='#777777')

plt.tight_layout()
out1 = os.path.join(OUT, 'pipe_vintage_regional_2024.png')
plt.savefig(out1, dpi=150, bbox_inches='tight')
plt.close()
print(f'\nSaved → {out1}')


# ── Plot 2: animated GIF — one frame per year, 5 subplots ────────────────────

def render_frame(yr):
    fig, axes = plt.subplots(2, 3, figsize=(18, 10))
    axes = axes.flatten()

    for ax, reg in zip(axes, REGION_ORDER):
        data = annual[yr][reg]
        vals = [data[c] for c in DCD_COLS]
        ymax = region_ymax[reg]

        bars = ax.bar(DECADE_LABELS, vals, color=DECADE_COLORS,
                      edgecolor='white', linewidth=0.4)

        for bar, val in zip(bars, vals):
            if val > ymax * 0.04:
                ax.text(bar.get_x() + bar.get_width() / 2,
                        bar.get_height() + ymax * 0.015,
                        f'{val/1000:,.0f}k',
                        ha='center', va='bottom', fontsize=6.5)

        ax.set_ylim(0, ymax)
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
        ax.set_title(reg, fontsize=13, fontweight='bold',
                     color=REGION_COLORS[reg], pad=6)
        ax.tick_params(axis='x', labelsize=7, rotation=45)
        ax.tick_params(axis='y', labelsize=8)
        ax.spines[['top', 'right']].set_visible(False)

    axes[5].set_visible(False)
    # Year stamp in the empty 6th panel area
    fig.text(0.84, 0.25, str(yr), fontsize=52, fontweight='bold',
             ha='center', va='center', color='#333333', alpha=0.80,
             transform=fig.transFigure)

    fig.suptitle('U.S. Natural Gas Distribution Pipe in Service by Installation Decade\nBy Region',
                 fontsize=14, fontweight='bold', y=1.01)
    fig.text(0.5, -0.01, 'Installation Decade', ha='center', fontsize=11)
    fig.text(-0.01, 0.5, 'Miles of Pipe in Service', va='center',
             rotation='vertical', fontsize=11)
    fig.text(0.99, 0.01, 'Source: PHMSA Annual Report Data (Form 7100.1-1)',
             ha='right', fontsize=8, color='#777777')

    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=100, bbox_inches='tight')
    plt.close(fig)
    buf.seek(0)
    return Image.open(buf).convert('RGB')


frames = []
for yr in years:
    img = render_frame(yr)
    frames.append(img)
    print(f'  rendered {yr}')

pause_frames = [frames[-1]] * 6

out_gif = os.path.join(OUT, 'pipe_vintage_regional_animation.gif')
frames[0].save(
    out_gif,
    save_all=True,
    append_images=frames[1:] + pause_frames,
    duration=700,
    loop=0,
    optimize=False,
)
print(f'\nSaved → {out_gif}  ({len(frames)} frames)')
