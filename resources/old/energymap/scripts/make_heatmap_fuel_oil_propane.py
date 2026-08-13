"""
Generate a PNG choropleth heatmap of % households using fuel oil or propane (bottled gas)
per county, based on ACS 5-year estimates (B25040).

Output: outputs/maps/fuel_oil_propane_pct.png
"""

import json
import os
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.colors import Normalize
from matplotlib.cm import ScalarMappable
import numpy as np

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# ── Load data ──────────────────────────────────────────────────────────────────
print("Loading data...")

with open(f"{BASE}/data/cache/heating_fuel.json") as f:
    heating = json.load(f)

counties = gpd.read_file(f"{BASE}/data/base/counties.geojson")

# FIPS key column
counties["fips"] = counties["GEOID"]

# Attach fuel oil + propane pct
def fuel_oil_propane_pct(fips):
    d = heating.get(fips)
    if not d:
        return None
    return round(d["pct_fuel_oil"] + d["pct_bottled_gas"], 1)

counties["pct"] = counties["fips"].apply(fuel_oil_propane_pct)

# Drop Alaska, Hawaii, territories for a clean continental map
# Keep only states 01–56 (excludes territories), then drop AK (02) and HI (15)
EXCLUDE_STATE = {"02", "15", "60", "66", "69", "72", "78"}
counties = counties[~counties["STATEFP"].isin(EXCLUDE_STATE)]

print(f"Counties with data: {counties['pct'].notna().sum()} / {len(counties)}")

# ── Project to Albers Equal Area (CONUS) ───────────────────────────────────────
counties = counties.to_crs("ESRI:102003")

# ── Plot ────────────────────────────────────────────────────────────────────────
print("Rendering map...")

fig, ax = plt.subplots(1, 1, figsize=(18, 11))
fig.patch.set_facecolor("white")
ax.set_facecolor("white")

# Color map: white (0%) → deep red (high %)
cmap = plt.cm.YlOrRd
vmin, vmax = 0, counties["pct"].quantile(0.98)  # cap at 98th pct to avoid extreme skew

counties.plot(
    column="pct",
    ax=ax,
    cmap=cmap,
    vmin=vmin,
    vmax=vmax,
    linewidth=0.15,
    edgecolor="#888888",
    missing_kwds={"color": "#dddddd", "label": "No data"},
)

# Colorbar
sm = ScalarMappable(cmap=cmap, norm=Normalize(vmin=vmin, vmax=vmax))
sm.set_array([])
cbar = fig.colorbar(sm, ax=ax, orientation="horizontal", fraction=0.025, pad=0.02,
                    shrink=0.45, aspect=30)
cbar.ax.tick_params(colors="black", labelsize=14)
cbar.outline.set_edgecolor("black")
cbar.set_label("% Households (fuel oil + propane)", color="black", fontsize=16)

# ── Labels ──────────────────────────────────────────────────────────────────────
ax.text(
    0.5, 0.01,
    "Source: ACS 2022 5-Year Estimates, Table B25040 (B25040_003E + B25040_005E)",
    transform=ax.transAxes, ha="center", fontsize=12, color="#444444"
)

ax.axis("off")

# ── Save ────────────────────────────────────────────────────────────────────────
import os
os.makedirs(f"{BASE}/outputs/maps", exist_ok=True)
out = f"{BASE}/outputs/maps/fuel_oil_propane_pct_white.png"
plt.tight_layout()
plt.savefig(out, dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
print(f"Saved: {out}")
