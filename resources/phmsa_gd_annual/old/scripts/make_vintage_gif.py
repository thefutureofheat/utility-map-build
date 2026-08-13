"""
Build an animated GIF of pipe vintage snapshots, 2010–2024.
Each frame = one year's bar chart of miles in service by installation decade.
"""

import os
import io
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


def load_xlsx(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = ws.iter_rows(min_row=3, values_only=True)
    headers = list(next(rows))
    h = {v: i for i, v in enumerate(headers) if v}
    totals = {col: 0.0 for col in DCD_COLS}
    for row in rows:
        for col in DCD_COLS:
            if col in h:
                val = row[h[col]]
                if isinstance(val, (int, float)) and val == val:
                    totals[col] += float(val)
    wb.close()
    return totals


def load_csv(path):
    df = pd.read_csv(path, low_memory=False, encoding='latin-1')
    totals = {}
    for col in DCD_COLS:
        totals[col] = pd.to_numeric(df[col], errors='coerce').fillna(0).sum() if col in df.columns else 0.0
    return totals


# ── load all years ─────────────────────────────────────────────────────────────

annual = {}
for yr in range(2010, 2017):
    p = os.path.join(DIR, f'annual_gas_distribution_{yr}.xlsx')
    if os.path.exists(p):
        annual[yr] = load_xlsx(p)
        print(f'Loaded xlsx {yr}')

for yr in range(2017, 2025):
    p = os.path.join(DIR, f'GD AR {yr}.csv')
    if os.path.exists(p):
        annual[yr] = load_csv(p)
        print(f'Loaded csv  {yr}')

years = sorted(annual.keys())
print('Years loaded:', years)

# Fixed y-axis max across all frames
y_max = max(
    max(d[col] for col in DCD_COLS)
    for d in annual.values()
) * 1.18


# ── render frames ─────────────────────────────────────────────────────────────

def render_frame(yr, data):
    values = [data[c] for c in DCD_COLS]

    fig, ax = plt.subplots(figsize=(10, 5.6))
    bars = ax.bar(DECADE_LABELS, values, color=DECADE_COLORS,
                  edgecolor='white', linewidth=0.5)

    for bar, val in zip(bars, values):
        if val > 8000:
            ax.text(bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + y_max * 0.012,
                    f'{val/1000:,.0f}k',
                    ha='center', va='bottom', fontsize=7.5)

    ax.set_ylim(0, y_max)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
    ax.set_ylabel('Miles of Pipe in Service', fontsize=10)
    ax.set_xlabel('Installation Decade', fontsize=10)
    ax.set_title(
        'U.S. Natural Gas Distribution Pipe in Service\nby Installation Decade',
        fontsize=12, fontweight='bold', pad=10,
    )
    ax.tick_params(axis='x', labelsize=8.5)
    ax.spines[['top', 'right']].set_visible(False)

    # Year stamp
    ax.text(0.97, 0.95, str(yr), transform=ax.transAxes,
            fontsize=28, fontweight='bold', ha='right', va='top',
            color='#333333', alpha=0.85)

    ax.annotate('Source: PHMSA Annual Report Data (Form 7100.1-1)',
                xy=(0.99, 0.01), xycoords='axes fraction',
                ha='right', va='bottom', fontsize=7.5, color='#777777')

    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=120, bbox_inches='tight')
    plt.close(fig)
    buf.seek(0)
    return Image.open(buf).convert('RGB')


frames = []
for yr in years:
    img = render_frame(yr, annual[yr])
    frames.append(img)
    print(f'  rendered {yr}')

# Hold last frame longer
pause_frames = [frames[-1]] * 6

out_gif = os.path.join(OUT, 'pipe_vintage_animation.gif')
frames[0].save(
    out_gif,
    save_all=True,
    append_images=frames[1:] + pause_frames,
    duration=700,       # ms per frame
    loop=0,
    optimize=False,
)
print(f'\nSaved → {out_gif}  ({len(frames)} frames)')
