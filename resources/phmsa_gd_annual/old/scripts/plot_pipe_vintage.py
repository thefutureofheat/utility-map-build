"""
Pipe vintage analysis using MMILES_BY_DCD_* columns (2017–2024).

Plot 1: 2024 snapshot — miles in service by installation decade (stacked bar)
Plot 2: Cohort tracking — each installation decade's miles over 2017–2024
Plot 3: Inferred replacement — year-over-year cohort shrinkage summed to annual miles replaced
"""

import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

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

DECADE_LABELS = {
    'MMILES_BY_DCD_PRE1940':      'Pre-1940',
    'MMILES_BY_DCD_1940_TO_1949': '1940s',
    'MMILES_BY_DCD_1950_TO_1959': '1950s',
    'MMILES_BY_DCD_1960_TO_1969': '1960s',
    'MMILES_BY_DCD_1970_TO_1979': '1970s',
    'MMILES_BY_DCD_1980_TO_1989': '1980s',
    'MMILES_BY_DCD_1990_TO_1999': '1990s',
    'MMILES_BY_DCD_2000_TO_2009': '2000s',
    'MMILES_BY_DCD_2010_TO_2019': '2010s',
    'MMILES_BY_DCD_2020_TO_2029': '2020s',
    'MMILES_BY_DCD_UNK':          'Unknown',
}

# Colors from old (warm) to new (cool) + unknown (grey)
DECADE_COLORS = [
    '#7B2D00',  # Pre-1940  — very dark brown
    '#B84800',  # 1940s     — dark burnt orange
    '#D97000',  # 1950s     — amber
    '#E8A000',  # 1960s     — golden
    '#C8C800',  # 1970s     — yellow-green
    '#7DB030',  # 1980s     — medium green
    '#2E9E5A',  # 1990s     — teal-green
    '#1A87A0',  # 2000s     — teal-blue
    '#2055B8',  # 2010s     — medium blue
    '#4020C8',  # 2020s     — indigo
    '#AAAAAA',  # Unknown   — grey
]

# ── load CSV files ─────────────────────────────────────────────────────────────

frames = []
for yr in range(2017, 2025):
    p = os.path.join(DIR, f'GD AR {yr}.csv')
    if not os.path.exists(p):
        continue
    df = pd.read_csv(p, low_memory=False, encoding='latin-1')
    df['REPORT_YEAR'] = pd.to_numeric(df['REPORT_YEAR'], errors='coerce')
    row = {'year': yr}
    for col in DCD_COLS:
        row[col] = pd.to_numeric(df[col], errors='coerce').fillna(0).sum() if col in df.columns else 0.0
    frames.append(row)

annual = pd.DataFrame(frames).sort_values('year').reset_index(drop=True)
print("Loaded years:", annual['year'].tolist())
print(annual[['year'] + DCD_COLS].to_string(index=False))


# ══════════════════════════════════════════════════════════════════════════════
# Plot 1 — 2024 snapshot: miles in service by installation decade
# ══════════════════════════════════════════════════════════════════════════════

snap = annual[annual['year'] == 2024].iloc[0]
values = [snap[c] for c in DCD_COLS]
labels = [DECADE_LABELS[c] for c in DCD_COLS]

fig1, ax1 = plt.subplots(figsize=(11, 6))
bars = ax1.bar(labels, values, color=DECADE_COLORS, edgecolor='white', linewidth=0.5)

for bar, val in zip(bars, values):
    if val > 5000:
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 2000,
                 f'{val/1000:,.0f}k', ha='center', va='bottom', fontsize=8.5)

ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
ax1.set_ylabel('Miles of Pipe in Service', fontsize=11)
ax1.set_xlabel('Installation Decade', fontsize=11)
ax1.set_title('U.S. Natural Gas Distribution Pipe in Service by Installation Decade\n2024 Snapshot',
              fontsize=13, fontweight='bold', pad=12)
ax1.spines[['top', 'right']].set_visible(False)
ax1.tick_params(axis='x', labelsize=9.5)
ax1.annotate('Source: PHMSA Annual Report Data (Form 7100.1-1)',
             xy=(0.99, 0.01), xycoords='axes fraction',
             ha='right', va='bottom', fontsize=8, color='#555555')

plt.tight_layout()
out1 = os.path.join(OUT, 'pipe_vintage_2024_snapshot.png')
plt.savefig(out1, dpi=150, bbox_inches='tight')
print(f'\nSaved → {out1}')


# ══════════════════════════════════════════════════════════════════════════════
# Plot 2 — cohort tracking: each decade's miles over 2017–2024
# ══════════════════════════════════════════════════════════════════════════════

years = annual['year'].values

fig2, ax2 = plt.subplots(figsize=(12, 6))

for col, color, label in zip(DCD_COLS, DECADE_COLORS, [DECADE_LABELS[c] for c in DCD_COLS]):
    vals = annual[col].values
    if vals.max() < 1000:   # skip near-zero cohorts for clarity
        continue
    ax2.plot(years, vals, marker='o', markersize=4, linewidth=2,
             color=color, label=label)

ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
ax2.set_xlabel('Report Year', fontsize=11)
ax2.set_ylabel('Miles of Pipe in Service', fontsize=11)
ax2.set_title('Miles of Pipe in Service by Installation Decade Cohort\n2017–2024',
              fontsize=13, fontweight='bold', pad=12)
ax2.set_xticks(years)
ax2.grid(axis='y', linestyle='--', linewidth=0.5, alpha=0.5)
ax2.spines[['top', 'right']].set_visible(False)
ax2.legend(loc='upper right', fontsize=9, framealpha=0.85, title='Install Decade', title_fontsize=9)
ax2.annotate('Source: PHMSA Annual Report Data (Form 7100.1-1)',
             xy=(0.99, 0.01), xycoords='axes fraction',
             ha='right', va='bottom', fontsize=8, color='#555555')

plt.tight_layout()
out2 = os.path.join(OUT, 'pipe_vintage_cohort_tracking.png')
plt.savefig(out2, dpi=150, bbox_inches='tight')
print(f'Saved → {out2}')


# ══════════════════════════════════════════════════════════════════════════════
# Plot 3 — inferred replacement: sum of cohort shrinkage by year
#
# Method: for each OLD cohort (pre-2020s), if miles in year N < year N-1,
#         the difference is inferred replacement. New pipe added to the
#         current-decade bucket is not counted as replacement.
# ══════════════════════════════════════════════════════════════════════════════

# Cohorts that can only shrink (old pipe being replaced); exclude 2020s (new installs)
old_cohorts = [c for c in DCD_COLS if c not in ('MMILES_BY_DCD_2010_TO_2019',
                                                  'MMILES_BY_DCD_2020_TO_2029',
                                                  'MMILES_BY_DCD_UNK')]
# Also exclude 2010s since they are still growing/stable and mix installs + replacements
# Keep them separate in the breakdown

replacement_rows = []
for i in range(1, len(annual)):
    prev = annual.iloc[i-1]
    curr = annual.iloc[i]
    yr   = int(curr['year'])
    row  = {'year': yr}
    total = 0.0
    for col in old_cohorts:
        delta = prev[col] - curr[col]   # positive = shrinkage = replacement
        row[col] = max(delta, 0.0)
        total   += max(delta, 0.0)
    row['total_replaced'] = total
    replacement_rows.append(row)

rep = pd.DataFrame(replacement_rows)
print('\nInferred annual replacement (miles):')
print(rep[['year', 'total_replaced']].to_string(index=False))

# Stacked bar by cohort
rep_years  = rep['year'].values
stack_vals = np.array([rep[col].values for col in old_cohorts])
old_labels = [DECADE_LABELS[c] for c in old_cohorts]
old_colors = [DECADE_COLORS[DCD_COLS.index(c)] for c in old_cohorts]

fig3, ax3 = plt.subplots(figsize=(12, 6))

bottoms = np.zeros(len(rep_years))
for vals, color, label in zip(stack_vals, old_colors, old_labels):
    ax3.bar(rep_years, vals, bottom=bottoms, color=color, label=label,
            edgecolor='white', linewidth=0.4, width=0.7)
    bottoms += vals

# Total line
ax3.plot(rep_years, rep['total_replaced'].values, color='black',
         linewidth=1.5, linestyle='--', marker='D', markersize=5,
         zorder=5, label='Total replaced')

ax3.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{x/1000:,.0f}k'))
ax3.set_xlabel('Year', fontsize=11)
ax3.set_ylabel('Miles Replaced (inferred)', fontsize=11)
ax3.set_title('Inferred Annual Miles of Distribution Pipe Replaced\nby Installation Decade of Replaced Pipe, 2018–2024',
              fontsize=13, fontweight='bold', pad=12)
ax3.set_xticks(rep_years)
ax3.grid(axis='y', linestyle='--', linewidth=0.5, alpha=0.5)
ax3.spines[['top', 'right']].set_visible(False)

handles, lbls = ax3.get_legend_handles_labels()
ax3.legend(handles[::-1], lbls[::-1],
           loc='upper left', fontsize=9, framealpha=0.85,
           title='Install Decade of\nReplaced Pipe', title_fontsize=9)
ax3.annotate('Note: Inferred from year-over-year cohort shrinkage. Excludes unknown-vintage pipe.',
             xy=(0.01, 0.01), xycoords='axes fraction',
             ha='left', va='bottom', fontsize=7.5, color='#555555')
ax3.annotate('Source: PHMSA Annual Report Data (Form 7100.1-1)',
             xy=(0.99, 0.01), xycoords='axes fraction',
             ha='right', va='bottom', fontsize=8, color='#555555')

plt.tight_layout()
out3 = os.path.join(OUT, 'pipe_replacement_inferred.png')
plt.savefig(out3, dpi=150, bbox_inches='tight')
print(f'Saved → {out3}')
