"""
Primary analytical outputs: replacement vs. new additions for top-20 utilities.

Signals:
  R_hat[i,t]     — total miles replaced  (material anchor: cast iron + unpr steel + CP steel declines)
  A_hat[i,t]     — miles of new pipe added (plastic growth)
  expansion[i,t] — net system growth     (A_hat − R_hat)
  R_hat[i,t,v]   — replacement by vintage cohort (isotonic-smoothed vintage bins)
  r[i,v]         — mean annual replacement rate per cohort

Figures:
  fig1  aggregate_replacement_additions.png  — national stacked area: what's being removed + what's going in
  fig2  utility_r_vs_a_panel.png             — individual 4×5 panel: R vs A per utility per year
  fig3  utility_r_vs_a_scatter.png           — scatter: avg annual R vs A, labelled by utility
  fig4  aggregate_vintage_decomp.png         — stacked bar: which vintage cohorts are being retired each year
"""

import os, io
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import matplotlib.patches as mpatches
import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
RAW  = os.path.join(HERE, '..', '..', 'raw')
OUT  = os.path.join(HERE, '..', 'outputs')
DIR  = os.path.join(RAW, 'annual_gas_distribution_2010_present')

# ── constants ─────────────────────────────────────────────────────────────────

TOP20_IDS = {18484,4499,15007,792,18536,13710,31348,15359,2748,15518,
             15931,12408,12876,2596,4060,14210,15952,13730,32513,603}

# Material columns
MAT_COLS = {
    'cast_iron':  ['MMILES_CI', 'MMILES_RCI'],
    'unpr_steel': ['MMILES_STEEL_UNP_BARE', 'MMILES_STEEL_UNP_COATED'],
    'cp_steel':   ['MMILES_STEEL_CP_BARE',  'MMILES_STEEL_CP_COATED'],
    'plastic':    ['MMILES_PLASTIC'],
    'other':      ['MMILES_DI', 'MMILES_CU', 'MMILES_OTHER'],
}
ALL_MAT = [c for cols in MAT_COLS.values() for c in cols]

DCD_COLS = [
    'MMILES_BY_DCD_PRE1940',
    'MMILES_BY_DCD_1940_TO_1949',
    'MMILES_BY_DCD_1950_TO_1959',
    'MMILES_BY_DCD_1960_TO_1969',
    'MMILES_BY_DCD_1970_TO_1979',
    'MMILES_BY_DCD_1980_TO_1979',   # alias guard
    'MMILES_BY_DCD_1980_TO_1989',
    'MMILES_BY_DCD_1990_TO_1999',
    'MMILES_BY_DCD_2000_TO_2009',
    'MMILES_BY_DCD_2010_TO_2019',
    'MMILES_BY_DCD_2020_TO_2029',
    'MMILES_BY_DCD_UNK',
]

# Canonical vintage column names (drop the alias guard after loading)
VINTAGE_COLS = [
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

VINTAGE_LABELS = ['Pre-1940','1940s','1950s','1960s','1970s','1980s',
                  '1990s','2000s','2010s','2020s','Unknown']

# Past vintages only (no legitimate new additions; exclude Unknown and current decades)
PAST_VINTAGES = VINTAGE_COLS[:8]   # Pre-1940 → 2000s

# Colours
MAT_COLORS = {
    'cast_iron':  '#7B3F00',
    'unpr_steel': '#E65100',
    'cp_steel':   '#1565C0',
    'plastic':    '#2E7D32',
    'other':      '#9E9E9E',
}

VINTAGE_COLORS = [
    '#7B2D00','#B84800','#D97000','#E8A000','#C8C800',
    '#7DB030','#2E9E5A','#1A87A0','#2055B8','#4020C8','#AAAAAA',
]

# ── utility name lookup ───────────────────────────────────────────────────────

df_names = pd.read_csv(os.path.join(DIR, 'GD AR 2024.csv'),
                       low_memory=False, encoding='latin-1',
                       usecols=['OPERATOR_ID','OPERATOR_NAME'])
df_names = df_names[df_names['OPERATOR_ID'].isin(TOP20_IDS)].drop_duplicates('OPERATOR_ID')
ID_TO_NAME = dict(zip(df_names['OPERATOR_ID'], df_names['OPERATOR_NAME']))

def short(name):
    for old, new in [('NATURAL GAS','NG'),('GAS COMPANY','Gas Co.'),('COMPANY','Co.'),
                     ('CORPORATION','Corp.'),('INCORPORATED','Inc.'),
                     ('UTILITIES','Utils.'),(' AND ',' & '),(' OF ',' of ')]:
        name = name.replace(old, new)
    words = name.title().split()
    return ' '.join(words[:5])


# ── data loaders ─────────────────────────────────────────────────────────────

def _safe_sum(row, cols, h):
    total = 0.0
    for c in cols:
        if c in h:
            v = row[h[c]]
            if isinstance(v, (int, float)) and v == v:
                total += float(v)
    return total

def load_xlsx(path, yr):
    wb  = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws  = wb[wb.sheetnames[0]]
    it  = ws.iter_rows(min_row=3, values_only=True)
    hdrs = list(next(it))
    h   = {v: i for i, v in enumerate(hdrs) if v}
    rows = []
    for row in it:
        oid = row[h['OPERATOR_ID']] if 'OPERATOR_ID' in h else None
        if oid not in TOP20_IDS:
            continue
        r = {'OPERATOR_ID': oid, 'year': yr}
        for grp, cols in MAT_COLS.items():
            r[grp] = _safe_sum(row, cols, h)
        for col in VINTAGE_COLS:
            if col in h:
                v = row[h[col]]
                r[col] = float(v) if isinstance(v, (int, float)) and v == v else 0.0
            else:
                r[col] = 0.0
        rows.append(r)
    wb.close()
    return pd.DataFrame(rows)

def load_csv(path, yr):
    df = pd.read_csv(path, low_memory=False, encoding='latin-1')
    df = df[df['OPERATOR_ID'].isin(TOP20_IDS)].copy()
    rows = []
    for _, row in df.iterrows():
        r = {'OPERATOR_ID': row['OPERATOR_ID'], 'year': yr}
        for grp, cols in MAT_COLS.items():
            r[grp] = sum(pd.to_numeric(row.get(c, 0), errors='coerce') or 0 for c in cols)
        for col in VINTAGE_COLS:
            r[col] = pd.to_numeric(row.get(col, 0), errors='coerce') or 0.0
        rows.append(r)
    return pd.DataFrame(rows)


# ── load all years ─────────────────────────────────────────────────────────────

frames = []
for yr in range(2010, 2017):
    p = os.path.join(DIR, f'annual_gas_distribution_{yr}.xlsx')
    if os.path.exists(p):
        frames.append(load_xlsx(p, yr))
        print(f'Loaded xlsx {yr}')

for yr in range(2017, 2025):
    p = os.path.join(DIR, f'GD AR {yr}.csv')
    if os.path.exists(p):
        frames.append(load_csv(p, yr))
        print(f'Loaded csv  {yr}')

ALL_COLS = ['OPERATOR_ID','year'] + list(MAT_COLS.keys()) + VINTAGE_COLS
panel = (pd.concat(frames)[ALL_COLS]
         .groupby(['OPERATOR_ID','year'])[list(MAT_COLS.keys()) + VINTAGE_COLS]
         .sum()
         .reset_index()
         .sort_values(['OPERATOR_ID','year']))

panel['total'] = panel[list(MAT_COLS.keys())].sum(axis=1)
years = sorted(panel['year'].unique())
print(f'\nPanel: {len(panel)} rows, years {years[0]}–{years[-1]}')


# ── PAVA (non-increasing isotonic regression) ─────────────────────────────────

def pava_decreasing(y):
    """Return the largest non-increasing sequence ≤ y in L2 sense (PAVA)."""
    y = np.array(y, dtype=float)
    n = len(y)
    # Each block: (mean, weight, indices)
    blocks = [[y[i], 1, [i]] for i in range(n)]
    i = 0
    while i < len(blocks) - 1:
        if blocks[i][0] < blocks[i+1][0]:          # violation: block[i] < block[i+1]
            # merge i and i+1
            combined_w = blocks[i][1] + blocks[i+1][1]
            combined_m = (blocks[i][0]*blocks[i][1] + blocks[i+1][0]*blocks[i+1][1]) / combined_w
            combined_idx = blocks[i][2] + blocks[i+1][2]
            blocks[i] = [combined_m, combined_w, combined_idx]
            blocks.pop(i+1)
            if i > 0:
                i -= 1
        else:
            i += 1
    result = np.empty(n)
    for m, _, idx in blocks:
        for k in idx:
            result[k] = m
    return result


# ── compute primary outputs ───────────────────────────────────────────────────

records = []
for oid in sorted(TOP20_IDS):
    sub = panel[panel['OPERATOR_ID'] == oid].sort_values('year').copy()
    if len(sub) < 2:
        continue

    # --- Apply PAVA to each past-vintage series ---
    smoothed = {}
    for col in PAST_VINTAGES:
        smoothed[col] = pava_decreasing(sub[col].values)

    # --- Year-over-year estimates (need at least two years) ---
    yr_arr = sub['year'].values
    for t_idx in range(1, len(yr_arr)):
        yr   = yr_arr[t_idx]
        yr_p = yr_arr[t_idx - 1]

        # Material-based R_hat: sum of declines in legacy materials
        r_ci    = max(0.0, sub['cast_iron'].values[t_idx-1]  - sub['cast_iron'].values[t_idx])
        r_unpr  = max(0.0, sub['unpr_steel'].values[t_idx-1] - sub['unpr_steel'].values[t_idx])
        r_cp    = max(0.0, sub['cp_steel'].values[t_idx-1]   - sub['cp_steel'].values[t_idx])
        r_other = max(0.0, sub['other'].values[t_idx-1]      - sub['other'].values[t_idx])
        R_hat   = r_ci + r_unpr + r_cp + r_other

        # New additions: plastic growth
        A_hat = max(0.0, sub['plastic'].values[t_idx] - sub['plastic'].values[t_idx-1])

        # Net expansion
        expansion = sub['total'].values[t_idx] - sub['total'].values[t_idx-1]

        # Vintage decomposition: decrement from PAVA-smoothed series
        vint_replacement = {}
        for col in PAST_VINTAGES:
            vint_replacement[col] = max(0.0, smoothed[col][t_idx-1] - smoothed[col][t_idx])

        rec = {
            'OPERATOR_ID': oid,
            'year':        yr,
            'R_hat':       R_hat,
            'R_cast_iron': r_ci,
            'R_unpr_steel':r_unpr,
            'R_cp_steel':  r_cp,
            'R_other_mat': r_other,
            'A_hat':       A_hat,
            'expansion':   expansion,
        }
        for col in PAST_VINTAGES:
            rec[f'R_{col}'] = vint_replacement[col]
        records.append(rec)

results = pd.DataFrame(records)

# Replacement rates r[i,v]: mean(annual_replacement / opening_stock)
rates = []
for oid in sorted(TOP20_IDS):
    sub_r = results[results['OPERATOR_ID'] == oid]
    sub_p = panel[panel['OPERATOR_ID'] == oid].sort_values('year')
    for col in PAST_VINTAGES:
        rcol = f'R_{col}'
        if rcol not in sub_r.columns:
            continue
        for _, row in sub_r.iterrows():
            yr  = row['year']
            prev = sub_p[sub_p['year'] == yr - 1][col]
            if prev.empty or prev.values[0] < 10:
                continue
            rates.append({'OPERATOR_ID': oid, 'vintage': col,
                          'rate': row[rcol] / prev.values[0]})

rate_df = pd.DataFrame(rates)
mean_rates = (rate_df.groupby(['OPERATOR_ID','vintage'])['rate']
              .mean().reset_index().rename(columns={'rate':'r_mean'}))

# Print summary
print('\n=== Primary outputs (aggregate, top-20 utilities) ===')
agg = results.groupby('year')[['R_hat','A_hat','expansion']].sum()
print(agg.round(0).to_string())


# ── Figure 1: Aggregate replacement by material type + additions ──────────────

agg_mat = results.groupby('year')[
    ['R_cast_iron','R_unpr_steel','R_cp_steel','R_other_mat','A_hat','expansion']
].sum()

fig1, (ax_top, ax_bot) = plt.subplots(2, 1, figsize=(13, 9), sharex=True,
                                       gridspec_kw={'height_ratios': [3, 1.4]})

yr_vals = agg_mat.index.values

# Top panel — stacked replacement bars + additions line
bar_w = 0.45
bot = np.zeros(len(yr_vals))
for key, label, color in [
    ('R_cast_iron',  'Cast / Wrought Iron retired', MAT_COLORS['cast_iron']),
    ('R_unpr_steel', 'Unprotected Steel retired',   MAT_COLORS['unpr_steel']),
    ('R_cp_steel',   'CP Steel retired',             MAT_COLORS['cp_steel']),
    ('R_other_mat',  'Other material retired',       MAT_COLORS['other']),
]:
    vals = agg_mat[key].values
    ax_top.bar(yr_vals - bar_w/2, vals, bar_w, bottom=bot, color=color,
               label=label, zorder=3)
    bot += vals

ax_top.bar(yr_vals + bar_w/2, agg_mat['A_hat'].values, bar_w,
           color=MAT_COLORS['plastic'], label='New plastic pipe added', zorder=3)

ax_top.set_ylabel('Miles per year', fontsize=11)
ax_top.set_title('Top-20 U.S. Gas Distribution Utilities\nAnnual Pipe Replacement vs. New Additions',
                 fontsize=14, fontweight='bold', pad=10)
ax_top.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_: f'{x:,.0f}'))
ax_top.legend(fontsize=8.5, loc='upper right', framealpha=0.9)
ax_top.grid(axis='y', linestyle='--', linewidth=0.4, alpha=0.5, zorder=0)
ax_top.spines[['top','right']].set_visible(False)

# Bottom panel — net expansion
colors_exp = [('#2E7D32' if v >= 0 else '#C62828') for v in agg_mat['expansion'].values]
ax_bot.bar(yr_vals, agg_mat['expansion'].values, color=colors_exp, zorder=3)
ax_bot.axhline(0, color='black', linewidth=0.8)
ax_bot.set_ylabel('Net expansion\n(miles/yr)', fontsize=10)
ax_bot.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_: f'{x:+,.0f}'))
ax_bot.set_xticks(yr_vals)
ax_bot.set_xticklabels(yr_vals, rotation=45, ha='right', fontsize=9)
ax_bot.grid(axis='y', linestyle='--', linewidth=0.4, alpha=0.5, zorder=0)
ax_bot.spines[['top','right']].set_visible(False)

fig1.text(0.99, 0.01, 'Source: PHMSA Annual Report Data (Form 7100.1-1)',
          ha='right', fontsize=8, color='#666666')
plt.tight_layout()
out1 = os.path.join(OUT, 'aggregate_replacement_additions.png')
plt.savefig(out1, dpi=150, bbox_inches='tight')
plt.close()
print(f'\nSaved → {out1}')


# ── Figure 2: Individual utility panel — R vs A per year ─────────────────────

# Rank utilities by avg annual R_hat (descending)
avg_r = results.groupby('OPERATOR_ID')['R_hat'].mean().sort_values(ascending=False)
ordered_ids = list(avg_r.index)

fig2, axes = plt.subplots(4, 5, figsize=(22, 15))
axes_flat = axes.flatten()
bar_w2 = 0.38

for idx, oid in enumerate(ordered_ids):
    ax = axes_flat[idx]
    sub = results[results['OPERATOR_ID'] == oid].sort_values('year')
    yrs = sub['year'].values
    x   = np.arange(len(yrs))

    bars_r = ax.bar(x - bar_w2/2, sub['R_hat'].values, bar_w2,
                    color='#C62828', alpha=0.85, label='Replacement (R̂)')
    bars_a = ax.bar(x + bar_w2/2, sub['A_hat'].values, bar_w2,
                    color='#1565C0', alpha=0.85, label='New additions (Â)')

    ax.set_xticks(x)
    ax.set_xticklabels([str(y)[2:] for y in yrs], fontsize=6.5)
    ax.tick_params(axis='y', labelsize=7)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_: f'{x:,.0f}'))
    ax.spines[['top','right']].set_visible(False)
    ax.grid(axis='y', linestyle='--', linewidth=0.3, alpha=0.5)

    name = short(ID_TO_NAME.get(oid, str(oid)))
    rank = idx + 1
    avg_exp = sub['expansion'].mean()
    exp_str = f'net {avg_exp:+.0f} mi/yr'
    ax.set_title(f'#{rank}  {name}\n{exp_str}', fontsize=7.5,
                 fontweight='bold', pad=3, linespacing=1.4)

# Shared legend
handles = [mpatches.Patch(color='#C62828', label='Replacement (R̂)'),
           mpatches.Patch(color='#1565C0', label='New additions (Â)')]
fig2.legend(handles=handles, loc='lower right', fontsize=10,
            framealpha=0.9, bbox_to_anchor=(0.98, 0.02))

fig2.suptitle('Annual Pipe Replacement vs. New Additions — Top-20 Utilities (2011–2024)',
              fontsize=14, fontweight='bold', y=1.01)
fig2.text(0.5, -0.005, 'Year', ha='center', fontsize=10)
fig2.text(0.0, 0.5, 'Miles per year', va='center', rotation='vertical', fontsize=10)
fig2.text(0.99, 0.005, 'Source: PHMSA Annual Report Data',
          ha='right', fontsize=7.5, color='#666666')
plt.tight_layout()
out2 = os.path.join(OUT, 'utility_r_vs_a_panel.png')
plt.savefig(out2, dpi=150, bbox_inches='tight')
plt.close()
print(f'Saved → {out2}')


# ── Figure 3: Scatter — avg annual R vs A per utility ────────────────────────

avg_stats = results.groupby('OPERATOR_ID').agg(
    R_mean=('R_hat','mean'), A_mean=('A_hat','mean'),
    exp_mean=('expansion','mean'),
    total_miles=('R_hat', 'count')   # proxy; replace with actual stock
).reset_index()
# Get actual total miles from most recent year
recent_miles = (panel[panel['year']==2024]
                .set_index('OPERATOR_ID')['total'].to_dict())
avg_stats['stock'] = avg_stats['OPERATOR_ID'].map(recent_miles).fillna(5000)

fig3, ax = plt.subplots(figsize=(13, 9))

# Background quadrant shading
xlim = (0, avg_stats['A_mean'].max() * 1.25)
ylim = (0, avg_stats['R_mean'].max() * 1.30)
diag = np.linspace(0, max(xlim[1], ylim[1]), 200)
ax.plot(diag, diag, color='gray', linewidth=1, linestyle='--',
        alpha=0.6, label='R = A  (pure replacement, zero expansion)')
ax.fill_between(diag, diag, ylim[1], color='#FFEBEE', alpha=0.35, zorder=0)   # R > A → shrinking
ax.fill_between(diag, 0, diag,        color='#E8F5E9', alpha=0.35, zorder=0)  # A > R → growing

sizes = (avg_stats['stock'] / avg_stats['stock'].max()) * 1200 + 80

scatter = ax.scatter(avg_stats['A_mean'], avg_stats['R_mean'],
                     s=sizes, c=avg_stats['exp_mean'],
                     cmap='RdYlGn', vmin=-500, vmax=1500,
                     edgecolors='#333333', linewidths=0.6, zorder=5, alpha=0.9)

cbar = plt.colorbar(scatter, ax=ax, shrink=0.65, pad=0.02)
cbar.set_label('Avg net expansion (mi/yr)', fontsize=9)
cbar.ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_: f'{x:+,.0f}'))

for _, row in avg_stats.iterrows():
    name = short(ID_TO_NAME.get(row['OPERATOR_ID'], str(row['OPERATOR_ID'])))
    ax.annotate(name, (row['A_mean'], row['R_mean']),
                xytext=(6, 3), textcoords='offset points',
                fontsize=7.5, color='#222222', zorder=6)

ax.set_xlabel('Average annual new pipe added — Â  (miles/yr)', fontsize=11)
ax.set_ylabel('Average annual replacement — R̂  (miles/yr)', fontsize=11)
ax.set_title('Replacement vs. New Additions: Top-20 Gas Distribution Utilities\n'
             '2011–2024 annual averages  |  bubble size ∝ 2024 system size',
             fontsize=13, fontweight='bold', pad=10)
ax.set_xlim(left=0)
ax.set_ylim(bottom=0)
ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_: f'{x:,.0f}'))
ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_: f'{x:,.0f}'))
ax.text(xlim[1]*0.55, ylim[1]*0.88, 'Replacement > Additions\n(system shrinking)',
        fontsize=8, color='#C62828', ha='center')
ax.text(xlim[1]*0.75, ylim[1]*0.12, 'Additions > Replacement\n(system growing)',
        fontsize=8, color='#2E7D32', ha='center')
ax.legend(fontsize=9, loc='upper left')
ax.grid(linestyle='--', linewidth=0.4, alpha=0.4)
ax.spines[['top','right']].set_visible(False)
fig3.text(0.99, 0.01, 'Source: PHMSA Annual Report Data (Form 7100.1-1)',
          ha='right', fontsize=8, color='#666666')
plt.tight_layout()
out3 = os.path.join(OUT, 'utility_r_vs_a_scatter.png')
plt.savefig(out3, dpi=150, bbox_inches='tight')
plt.close()
print(f'Saved → {out3}')


# ── Figure 4: Aggregate vintage decomposition of replacement ──────────────────

vint_r_cols = [f'R_{c}' for c in PAST_VINTAGES]
agg_vint = results.groupby('year')[vint_r_cols].sum()

fig4, ax = plt.subplots(figsize=(13, 7))

bot = np.zeros(len(agg_vint))
yrs = agg_vint.index.values
for i, (col, label, color) in enumerate(zip(vint_r_cols, VINTAGE_LABELS[:8], VINTAGE_COLORS[:8])):
    vals = agg_vint[col].values
    ax.bar(yrs, vals, bottom=bot, color=color, label=label,
           edgecolor='white', linewidth=0.3, zorder=3)
    bot += vals

# Overlay total R_hat from material signal as a line for comparison
agg_r = results.groupby('year')['R_hat'].sum()
ax.plot(agg_r.index, agg_r.values, color='black', linewidth=2,
        linestyle='--', zorder=5, label='Total R̂ (material anchor)')

ax.set_xlim(yrs[0] - 0.6, yrs[-1] + 0.6)
ax.set_ylim(0)
ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x,_: f'{x:,.0f}'))
ax.set_xlabel('Year', fontsize=11)
ax.set_ylabel('Miles of pipe retired per year', fontsize=11)
ax.set_title('Vintage Decomposition of Annual Replacement — Top-20 Utilities\n'
             'Stacked bars = isotonic-smoothed vintage attribution  |  dashed = material-anchor total',
             fontsize=13, fontweight='bold', pad=10)
ax.set_xticks(yrs)
ax.set_xticklabels(yrs, rotation=45, ha='right', fontsize=9)
handles, labels = ax.get_legend_handles_labels()
ax.legend(handles[::-1], labels[::-1], fontsize=9, loc='upper right',
          framealpha=0.9, title='Installation decade', title_fontsize=9)
ax.grid(axis='y', linestyle='--', linewidth=0.4, alpha=0.5, zorder=0)
ax.spines[['top','right']].set_visible(False)
fig4.text(0.99, 0.01, 'Source: PHMSA Annual Report Data (Form 7100.1-1)',
          ha='right', fontsize=8, color='#666666')
plt.tight_layout()
out4 = os.path.join(OUT, 'aggregate_vintage_decomp.png')
plt.savefig(out4, dpi=150, bbox_inches='tight')
plt.close()
print(f'Saved → {out4}')

print('\nDone.')
