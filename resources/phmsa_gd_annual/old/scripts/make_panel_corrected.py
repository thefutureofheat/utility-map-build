"""
Regenerate utility_r_vs_a_panel with M&A / reclassification artifacts removed.

Exclusion sets (from full audit of |d_total| and |d_cp| across all top-20 utilities):
  BAD_R  — years where R_hat is inflated by a divestiture or reclassification
  BAD_A  — years where A_hat is inflated by an acquisition
  BAD_BOTH — years where both bars are contaminated (large d_total in either direction)

Excluded bars are shown as hatched grey outlines so removals are visible.
"""

import os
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

TOP20 = {18484,4499,15007,792,18536,13710,31348,15359,2748,15518,
         15931,12408,12876,2596,4060,14210,15952,13730,32513,603}

# ── Exclusion sets (from full audit) ─────────────────────────────────────────
# R contaminated: d_total < -2000 (divestiture) or large d_cp with small d_total (reclassification)
BAD_R = {
    (31348, 2015),   # Atmos: CP reclassification (-5,100 CP, -1,378 total)
    (15518, 2017),   # Piedmont: Duke acquisition cleanup (-8,568 total)
    (15952, 2017),   # PSE&G: reclassification (-4,807 total)
    (12876, 2017),   # Enbridge UT: divestiture (-3,522 total)
    (18536, 2017),   # Southwest Gas: divestiture (-927 total)
    (15359, 2017),   # Black Hills: post-SourceGas cleanup (-912 total)
    (18484, 2018),   # SoCal Gas: massive reclassification (-17,924 total)
    (4499,  2020),   # CenterPoint: large divestiture (-12,877 total)
    (15931, 2019),   # PSCo: divestiture (-7,624 total)
    (18484, 2020),   # SoCal Gas: round-trip recovery — R is 0 but total inflated
    (12876, 2020),   # Enbridge UT: oscillation divestiture (-3,531 total)
    (603,   2022),   # Summit: divestiture (-4,089 total)
}

# A contaminated: d_total > +2000 (acquisition inflates plastic additions)
BAD_A = {
    (13730, 2011),   # Northern Indiana: start-of-window acquisition (+2,701)
    (31348, 2014),   # Atmos: acquisition (+2,335 total)
    (15359, 2016),   # Black Hills: SourceGas acquisition (+16,509 total)
    (12876, 2019),   # Enbridge UT: oscillation acquisition (+4,233 total)
    (15931, 2021),   # PSCo: round-trip recovery (+8,109 total)
    (12876, 2021),   # Enbridge UT: oscillation acquisition (+4,351 total)
    (4499,  2022),   # CenterPoint: acquisition (+5,128 total)
    (603,   2022),   # Summit: 2022 also has offsetting A issues
    (15518, 2023),   # Piedmont: post-Duke recovery (+9,856 total)
    (4499,  2023),   # CenterPoint: large acquisition (+13,209 total)
}

MAT = {'cast_iron':  ['MMILES_CI','MMILES_RCI'],
       'unpr_steel': ['MMILES_STEEL_UNP_BARE','MMILES_STEEL_UNP_COATED'],
       'cp_steel':   ['MMILES_STEEL_CP_BARE',  'MMILES_STEEL_CP_COATED'],
       'plastic':    ['MMILES_PLASTIC'],
       'other':      ['MMILES_DI','MMILES_CU','MMILES_OTHER']}

NAMES = dict(zip(
    pd.read_csv(os.path.join(DIR,'GD AR 2024.csv'), usecols=['OPERATOR_ID','OPERATOR_NAME'],
                encoding='latin-1').query('OPERATOR_ID in @TOP20')
      .drop_duplicates('OPERATOR_ID')['OPERATOR_ID'],
    pd.read_csv(os.path.join(DIR,'GD AR 2024.csv'), usecols=['OPERATOR_ID','OPERATOR_NAME'],
                encoding='latin-1').query('OPERATOR_ID in @TOP20')
      .drop_duplicates('OPERATOR_ID')['OPERATOR_NAME']))

def short(name):
    for old, new in [('NATURAL GAS','NG'),('GAS COMPANY','Gas Co.'),('COMPANY','Co.'),
                     ('CORPORATION','Corp.'),('INCORPORATED','Inc.'),
                     ('UTILITIES','Utils.'),(' AND ',' & '),(' OF ',' of ')]:
        name = name.replace(old, new)
    return ' '.join(name.title().split()[:5])


# ── load panel ────────────────────────────────────────────────────────────────

rows = []
for yr in range(2010, 2017):
    wb = openpyxl.load_workbook(os.path.join(DIR, f'annual_gas_distribution_{yr}.xlsx'),
                                read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]; it = ws.iter_rows(min_row=3, values_only=True)
    hdrs = list(next(it)); h = {v:i for i,v in enumerate(hdrs) if v}
    for row in it:
        oid = row[h.get('OPERATOR_ID',-1)] if 'OPERATOR_ID' in h else None
        if oid not in TOP20: continue
        r = {'OPERATOR_ID': oid, 'year': yr}
        for grp, cols in MAT.items():
            r[grp] = sum(float(row[h[c]]) for c in cols
                         if c in h and isinstance(row[h[c]],(int,float)) and row[h[c]]==row[h[c]])
        rows.append(r)
    wb.close()

for yr in range(2017, 2025):
    df = pd.read_csv(os.path.join(DIR, f'GD AR {yr}.csv'), low_memory=False, encoding='latin-1')
    df = df[df['OPERATOR_ID'].isin(TOP20)]
    for _, row in df.iterrows():
        r = {'OPERATOR_ID': row['OPERATOR_ID'], 'year': yr}
        for grp, cols in MAT.items():
            r[grp] = sum(pd.to_numeric(row.get(c,0), errors='coerce') or 0 for c in cols)
        rows.append(r)

panel = (pd.DataFrame(rows)
         .groupby(['OPERATOR_ID','year'])[list(MAT)].sum()
         .reset_index().sort_values(['OPERATOR_ID','year']))
panel['total'] = panel[list(MAT)].sum(axis=1)


# ── compute R_hat and A_hat ────────────────────────────────────────────────────
# R = max(0, prev_material - curr_material)  — decrease in legacy materials
# A = max(0, curr_plastic  - prev_plastic)   — increase in plastic

records = []
for oid in sorted(TOP20):
    sub = panel[panel['OPERATOR_ID']==oid].sort_values('year').reset_index(drop=True)
    for t in range(1, len(sub)):
        yr       = int(sub.loc[t, 'year'])
        flag_r   = (oid, yr) in BAD_R
        flag_a   = (oid, yr) in BAD_A

        R_raw = sum(max(0.0, sub.loc[t-1, g] - sub.loc[t, g])
                    for g in ['cast_iron','unpr_steel','cp_steel','other'])
        A_raw = max(0.0, sub.loc[t, 'plastic'] - sub.loc[t-1, 'plastic'])

        records.append({
            'OPERATOR_ID': oid,
            'year':        yr,
            'R_hat':       np.nan if flag_r else R_raw,
            'A_hat':       np.nan if flag_a else A_raw,
            'R_raw':       R_raw,
            'A_raw':       A_raw,
            'flag_r':      flag_r,
            'flag_a':      flag_a,
            'expansion':   float(sub.loc[t,'total'] - sub.loc[t-1,'total']),
        })

results = pd.DataFrame(records)

# Order by mean clean R_hat descending
avg_r = (results.dropna(subset=['R_hat'])
         .groupby('OPERATOR_ID')['R_hat'].mean()
         .sort_values(ascending=False))
ordered_ids = list(avg_r.index)
for oid in TOP20:
    if oid not in ordered_ids:
        ordered_ids.append(oid)


# ── figure ─────────────────────────────────────────────────────────────────────

fig, axes = plt.subplots(4, 5, figsize=(22, 15))
axes_flat = axes.flatten()
bar_w = 0.38

for idx, oid in enumerate(ordered_ids):
    ax   = axes_flat[idx]
    sub  = results[results['OPERATOR_ID']==oid].sort_values('year').reset_index(drop=True)
    yrs  = sub['year'].values
    x    = np.arange(len(yrs))

    # Y-axis scaled to largest clean (non-flagged) bar
    clean_r_vals = sub.loc[~sub['flag_r'], 'R_raw']
    clean_a_vals = sub.loc[~sub['flag_a'], 'A_raw']
    clean_max = max(
        clean_r_vals.max() if len(clean_r_vals) else 0,
        clean_a_vals.max() if len(clean_a_vals) else 0,
    )
    ax.set_ylim(0, clean_max * 1.25 if clean_max > 0 else 1)

    for i in range(len(yrs)):
        # R bar
        if sub.loc[i,'flag_r']:
            ax.bar(x[i] - bar_w/2, min(sub.loc[i,'R_raw'], ax.get_ylim()[1]), bar_w,
                   color='none', edgecolor='#C62828', linewidth=0.7,
                   hatch='////', alpha=0.5, zorder=3)
        else:
            ax.bar(x[i] - bar_w/2, sub.loc[i,'R_raw'], bar_w,
                   color='#C62828', alpha=0.85, zorder=3)

        # A bar
        if sub.loc[i,'flag_a']:
            ax.bar(x[i] + bar_w/2, min(sub.loc[i,'A_raw'], ax.get_ylim()[1]), bar_w,
                   color='none', edgecolor='#1565C0', linewidth=0.7,
                   hatch='////', alpha=0.5, zorder=3)
        else:
            ax.bar(x[i] + bar_w/2, sub.loc[i,'A_raw'], bar_w,
                   color='#1565C0', alpha=0.85, zorder=3)

    ax.set_xticks(x)
    ax.set_xticklabels([str(y)[2:] for y in yrs], fontsize=6.5)
    ax.tick_params(axis='y', labelsize=7)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v,_: f'{v:,.0f}'))
    ax.spines[['top','right']].set_visible(False)
    ax.grid(axis='y', linestyle='--', linewidth=0.3, alpha=0.5)

    clean_r = sub['R_hat'].dropna()
    clean_a = sub['A_hat'].dropna()
    ratio   = clean_a.sum() / clean_r.sum() if clean_r.sum() > 0 else float('nan')
    clean_exp = sub.loc[~sub['flag_r'] & ~sub['flag_a'], 'expansion']
    avg_exp = clean_exp.mean() if len(clean_exp) else float('nan')
    n_excl  = sub['flag_r'].sum() + sub['flag_a'].sum()

    name = short(NAMES.get(oid, str(oid)))
    title = f'#{idx+1}  {name}\nÂ/R̂ = {ratio:.1f}×  |  net {avg_exp:+.0f} mi/yr'
    if n_excl:
        title += f'  [{n_excl} yr excl.]'
    ax.set_title(title, fontsize=7.5, fontweight='bold', pad=3, linespacing=1.4)

# Legend
red_solid  = mpatches.Patch(color='#C62828', alpha=0.85,  label='Retirement R̂')
blue_solid = mpatches.Patch(color='#1565C0', alpha=0.85,  label='New additions Â')
red_hatch  = mpatches.Patch(facecolor='none', edgecolor='#C62828',
                             hatch='////', label='R̂ excluded (divestiture / reclassification)')
blue_hatch = mpatches.Patch(facecolor='none', edgecolor='#1565C0',
                             hatch='////', label='Â excluded (acquisition)')
fig.legend(handles=[red_solid, blue_solid, red_hatch, blue_hatch],
           loc='lower right', fontsize=9.5, framealpha=0.92,
           bbox_to_anchor=(0.98, 0.02))

fig.suptitle(
    'Annual Pipe Retirement vs. New Additions — Top-20 Utilities (2011–2024)\n'
    'Hatched bars = years excluded due to confirmed M&A or reporting reclassification',
    fontsize=13, fontweight='bold', y=1.01)
fig.text(0.5,  -0.005, 'Year', ha='center', fontsize=10)
fig.text(0.0,   0.5,   'Miles per year', va='center', rotation='vertical', fontsize=10)
fig.text(0.99,  0.005, 'Source: PHMSA Annual Report Data (Form 7100.1-1)',
         ha='right', fontsize=7.5, color='#666666')

plt.tight_layout()
out = os.path.join(OUT, 'utility_r_vs_a_panel_corrected.png')
plt.savefig(out, dpi=150, bbox_inches='tight')
plt.close()
print(f'Saved → {out}')


# ── scatter: avg annual R̂ vs Â per utility (clean years only) ────────────────

avg_stats = []
recent_miles = (panel[panel['year']==2024]
                .set_index('OPERATOR_ID')['total'].to_dict())

for oid in TOP20:
    sub = results[results['OPERATOR_ID']==oid]
    clean_r = sub.loc[~sub['flag_r'], 'R_raw']
    clean_a = sub.loc[~sub['flag_a'], 'A_raw']
    clean_both = sub.loc[~sub['flag_r'] & ~sub['flag_a']]
    avg_stats.append({
        'OPERATOR_ID': oid,
        'R_mean':    clean_r.mean() if len(clean_r) else 0,
        'A_mean':    clean_a.mean() if len(clean_a) else 0,
        'exp_mean':  clean_both['expansion'].mean() if len(clean_both) else 0,
        'stock':     recent_miles.get(oid, 5000),
        'n_clean_r': len(clean_r),
        'n_clean_a': len(clean_a),
    })

avg_df = pd.DataFrame(avg_stats)
avg_df['name'] = avg_df['OPERATOR_ID'].map(NAMES)

fig2, ax2 = plt.subplots(figsize=(13, 9))

# Diagonal R = A
xy_max = max(avg_df['A_mean'].max(), avg_df['R_mean'].max()) * 1.25
diag = np.linspace(0, xy_max, 200)
ax2.plot(diag, diag, color='gray', linewidth=1, linestyle='--', alpha=0.6,
         label='R̂ = Â  (zero net expansion)')
ax2.fill_between(diag, diag, xy_max, color='#FFEBEE', alpha=0.3, zorder=0)
ax2.fill_between(diag, 0,    diag,   color='#E8F5E9', alpha=0.3, zorder=0)

sizes = (avg_df['stock'] / avg_df['stock'].max()) * 1200 + 80
sc = ax2.scatter(avg_df['A_mean'], avg_df['R_mean'],
                 s=sizes,
                 c=avg_df['exp_mean'], cmap='RdYlGn', vmin=-500, vmax=1500,
                 edgecolors='#333333', linewidths=0.6, zorder=5, alpha=0.9)

cbar = plt.colorbar(sc, ax=ax2, shrink=0.65, pad=0.02)
cbar.set_label('Avg net expansion (mi/yr, clean years)', fontsize=9)
cbar.ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v,_: f'{v:+,.0f}'))

for _, row in avg_df.iterrows():
    ax2.annotate(short(row['name']), (row['A_mean'], row['R_mean']),
                 xytext=(6, 3), textcoords='offset points',
                 fontsize=7.5, color='#222222', zorder=6)

ax2.set_xlabel('Average annual new additions — Â  (miles/yr, clean years)', fontsize=11)
ax2.set_ylabel('Average annual retirement — R̂  (miles/yr, clean years)',   fontsize=11)
ax2.set_title('Retirement vs. New Additions: Top-20 Gas Distribution Utilities\n'
              '2011–2024 clean-year averages  |  bubble size ∝ 2024 system size',
              fontsize=13, fontweight='bold', pad=10)
ax2.set_xlim(0, xy_max)
ax2.set_ylim(0, xy_max)
ax2.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v,_: f'{v:,.0f}'))
ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v,_: f'{v:,.0f}'))
ax2.text(xy_max*0.60, xy_max*0.88, 'Retirement > Additions\n(system shrinking)',
         fontsize=8.5, color='#C62828', ha='center')
ax2.text(xy_max*0.78, xy_max*0.12, 'Additions > Retirement\n(system growing)',
         fontsize=8.5, color='#2E7D32', ha='center')
ax2.legend(fontsize=9, loc='upper left')
ax2.grid(linestyle='--', linewidth=0.4, alpha=0.4)
ax2.spines[['top','right']].set_visible(False)
fig2.text(0.99, 0.01, 'Source: PHMSA Annual Report Data (Form 7100.1-1)',
          ha='right', fontsize=8, color='#666666')

plt.tight_layout()
out2 = os.path.join(OUT, 'utility_r_vs_a_scatter.png')
plt.savefig(out2, dpi=150, bbox_inches='tight')
plt.close()
print(f'Saved → {out2}')
