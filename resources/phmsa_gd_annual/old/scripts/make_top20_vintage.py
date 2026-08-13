"""
Pipe vintage plots for the 20 largest U.S. gas distribution utilities
(ranked by total line miles in 2024), 2010–2024.
Outputs:
  pipe_vintage_top20_2024.png        — static 2024 snapshot (4×5 grid)
  pipe_vintage_top20_animation.gif   — animated 2010–2024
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
    'Pre-\n1940', "40s", "50s", "60s", "70s",
    "80s", "90s", "00s", "10s", "20s", "Unk",
]

DECADE_COLORS = [
    '#7B2D00', '#B84800', '#D97000', '#E8A000', '#C8C800',
    '#7DB030', '#2E9E5A', '#1A87A0', '#2055B8', '#4020C8', '#AAAAAA',
]


# ── identify top-20 operators from 2024 CSV ───────────────────────────────────

df24 = pd.read_csv(os.path.join(DIR, 'GD AR 2024.csv'), low_memory=False, encoding='latin-1')
df24['MMILES_TOTAL'] = pd.to_numeric(df24['MMILES_TOTAL'], errors='coerce').fillna(0)
top20 = (
    df24.groupby(['OPERATOR_ID', 'OPERATOR_NAME'])['MMILES_TOTAL']
    .sum()
    .nlargest(20)
    .reset_index()
)
top20_ids = set(top20['OPERATOR_ID'])
id_to_name = dict(zip(top20['OPERATOR_ID'], top20['OPERATOR_NAME']))

print("Top 20 utilities by 2024 line miles:")
for _, row in top20.iterrows():
    print(f"  {row['OPERATOR_ID']:>6}  {row['MMILES_TOTAL']:>9,.0f}  {row['OPERATOR_NAME']}")


# ── helper: clean name for display ───────────────────────────────────────────

def short_name(name):
    replacements = {
        'NATURAL GAS': 'NG', 'GAS COMPANY': 'Gas Co.',
        'GAS CO.': 'Gas Co.', 'COMPANY': 'Co.',
        'CORPORATION': 'Corp.', 'INCORPORATED': 'Inc.',
        'UTILITIES': 'Utils.', 'UTILITY': 'Util.',
        ' AND ': ' & ', ' OF ': ' of ',
    }
    s = name.title()
    for old, new in replacements.items():
        s = s.replace(old.title(), new)
    return s


# ── loaders ───────────────────────────────────────────────────────────────────

def load_xlsx_top20(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows_iter = ws.iter_rows(min_row=3, values_only=True)
    headers = list(next(rows_iter))
    h = {v: i for i, v in enumerate(headers) if v}
    op_col = h.get('OPERATOR_ID')

    data = {oid: {col: 0.0 for col in DCD_COLS} for oid in top20_ids}
    for row in rows_iter:
        oid = row[op_col] if op_col is not None else None
        if oid not in top20_ids:
            continue
        for col in DCD_COLS:
            if col in h:
                val = row[h[col]]
                if isinstance(val, (int, float)) and val == val:
                    data[oid][col] += float(val)
    wb.close()
    return data


def load_csv_top20(path):
    df = pd.read_csv(path, low_memory=False, encoding='latin-1')
    df = df[df['OPERATOR_ID'].isin(top20_ids)]
    data = {}
    for oid in top20_ids:
        sub = df[df['OPERATOR_ID'] == oid]
        data[oid] = {
            col: pd.to_numeric(sub[col], errors='coerce').fillna(0).sum()
            if col in sub.columns else 0.0
            for col in DCD_COLS
        }
    return data


# ── load all years ─────────────────────────────────────────────────────────────

annual = {}
for yr in range(2010, 2017):
    p = os.path.join(DIR, f'annual_gas_distribution_{yr}.xlsx')
    if os.path.exists(p):
        annual[yr] = load_xlsx_top20(p)
        print(f'Loaded xlsx {yr}')

for yr in range(2017, 2025):
    p = os.path.join(DIR, f'GD AR {yr}.csv')
    if os.path.exists(p):
        annual[yr] = load_csv_top20(p)
        print(f'Loaded csv  {yr}')

years = sorted(annual.keys())
print('Years loaded:', years)

# Order utilities by 2024 total miles (descending) — same as top20 list
ordered_ids = list(top20['OPERATOR_ID'])

# Fixed y-axis per operator across all years
op_ymax = {}
for oid in ordered_ids:
    op_ymax[oid] = max(
        max(annual[yr][oid][col] for col in DCD_COLS)
        for yr in years if oid in annual[yr]
    ) * 1.25


# ── shared plot builder ───────────────────────────────────────────────────────

def make_frame(yr, save_path=None):
    fig, axes = plt.subplots(4, 5, figsize=(22, 16))
    axes_flat = axes.flatten()

    for idx, oid in enumerate(ordered_ids):
        ax = axes_flat[idx]
        data = annual[yr].get(oid, {col: 0.0 for col in DCD_COLS})
        vals = [data[c] for c in DCD_COLS]
        ymax = op_ymax[oid]

        bars = ax.bar(range(len(DECADE_LABELS)), vals,
                      color=DECADE_COLORS, edgecolor='white', linewidth=0.3)

        for bar, val in zip(bars, vals):
            if val > ymax * 0.08:
                ax.text(bar.get_x() + bar.get_width() / 2,
                        bar.get_height() + ymax * 0.02,
                        f'{val/1000:.0f}k',
                        ha='center', va='bottom', fontsize=5.5,
                        fontweight='bold')

        ax.set_ylim(0, ymax)
        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f'{x/1000:.0f}k'))
        rank = idx + 1
        total = sum(vals)
        ax.set_title(
            f'#{rank}  {short_name(id_to_name[oid])}\n{total/1000:,.0f}k mi',
            fontsize=7, fontweight='bold', pad=3, linespacing=1.4)
        ax.set_xticks(range(len(DECADE_LABELS)))
        ax.set_xticklabels(DECADE_LABELS, fontsize=5.5)
        ax.tick_params(axis='y', labelsize=6)
        ax.spines[['top', 'right']].set_visible(False)

    fig.suptitle(
        f'Top 20 U.S. Gas Distribution Utilities — Pipe in Service by Installation Decade\n{yr}',
        fontsize=14, fontweight='bold', y=1.01)
    fig.text(0.5, -0.005, 'Installation Decade', ha='center', fontsize=10)
    fig.text(0.0, 0.5, 'Miles of Pipe in Service', va='center',
             rotation='vertical', fontsize=10)
    fig.text(0.99, 0.005,
             'Source: PHMSA Annual Report Data (Form 7100.1-1)',
             ha='right', fontsize=7.5, color='#777777')
    plt.tight_layout()

    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return None
    else:
        buf = io.BytesIO()
        plt.savefig(buf, format='png', dpi=100, bbox_inches='tight')
        plt.close(fig)
        buf.seek(0)
        return Image.open(buf).convert('RGB')


# ── 2024 static snapshot ──────────────────────────────────────────────────────

out_snap = os.path.join(OUT, 'pipe_vintage_top20_2024.png')
make_frame(2024, save_path=out_snap)
print(f'\nSaved → {out_snap}')


# ── animated GIF 2010–2024 ────────────────────────────────────────────────────

frames = []
for yr in years:
    img = make_frame(yr)
    frames.append(img)
    print(f'  rendered {yr}')

pause = [frames[-1]] * 6

out_gif = os.path.join(OUT, 'pipe_vintage_top20_animation.gif')
frames[0].save(
    out_gif,
    save_all=True,
    append_images=frames[1:] + pause,
    duration=700,
    loop=0,
    optimize=False,
)
print(f'Saved → {out_gif}  ({len(frames)} frames)')
