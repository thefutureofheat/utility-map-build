# RECS 2020 Ducting Analysis
# Computes share of single-family homes with ducted heating AND cooling,
# broken out by delivered-fuel homes nationally and in the Northeast.
#
# Source: EIA Residential Energy Consumption Survey (RECS) 2020
# https://www.eia.gov/consumption/residential/data/2020/index.php?view=microdata

library(dplyr)

# ── 1. Load data ──────────────────────────────────────────────────────────────
url <- "https://www.eia.gov/consumption/residential/data/2020/csv/recs2020_public_v7.csv"
message("Downloading RECS 2020 microdata...")
recs <- read.csv(url)
message(sprintf("Loaded %d rows × %d columns", nrow(recs), ncol(recs)))

# ── 2. Variable reference ─────────────────────────────────────────────────────
# TYPEHUQ   : housing unit type
#               2 = Single-family detached
#               3 = Single-family attached
# EQUIPM    : primary heating equipment
#               3 = Central forced-air furnace  (ducted heating)
#               4 = Heat pump                   (ducted heating + cooling)
# ACEQUIPM_PUB : primary cooling equipment
#               1  = Central air conditioner    (ducted cooling)
#              -2  = N/A (no cooling; heat pump handles both when EQUIPM=4)
# FUELHEAT  : primary heating fuel
#               2 = Propane/LPG                 (delivered fuel)
#               3 = Fuel oil / kerosene         (delivered fuel)
# REGIONC   : census region (character: "NORTHEAST", "MIDWEST", "SOUTH", "WEST")
# NWEIGHT   : household weight (number of U.S. homes represented)

# ── 3. Flag variables ─────────────────────────────────────────────────────────
recs <- recs |>
  mutate(
    is_sf        = TYPEHUQ %in% c(2, 3),

    # "Ducted heating AND cooling":
    #   - Central furnace (3) + central AC (1), OR
    #   - Heat pump (4) + central AC (1) [HP is the AC], OR
    #   - Heat pump (4) + no separate AC listed (-2) [HP handles both]
    ducted = (EQUIPM == 3 & ACEQUIPM_PUB == 1) |
             (EQUIPM == 4 & ACEQUIPM_PUB %in% c(1, -2)),

    # Delivered fuels = propane (2) or fuel oil/kerosene (3)
    is_delivered = FUELHEAT %in% c(2, 3),

    is_northeast = REGIONC == "NORTHEAST"
  )

# ── 4. Compute weighted statistics ───────────────────────────────────────────
sf <- recs |> filter(is_sf)

# X: % of all U.S. single-family homes with ducted heating AND cooling
x_stat <- sf |>
  summarise(pct = weighted.mean(ducted, NWEIGHT) * 100)

# Y: % of delivered-fuel single-family homes with ducted heating AND cooling
y_stat <- sf |>
  filter(is_delivered) |>
  summarise(pct = weighted.mean(ducted, NWEIGHT) * 100)

# Z: % of Northeast delivered-fuel single-family homes WITHOUT ducted H+C
z_stat <- sf |>
  filter(is_delivered, is_northeast) |>
  summarise(pct = weighted.mean(!ducted, NWEIGHT) * 100)

# ── 5. Print results ──────────────────────────────────────────────────────────
cat("\n─────────────────────────────────────────────────────────\n")
cat("RECS 2020 — Ducted Heating & Cooling in Single-Family Homes\n")
cat("─────────────────────────────────────────────────────────\n\n")

cat(sprintf("X  All U.S. SF homes with ducted H+C:               %4.1f%%\n", x_stat$pct))
cat(sprintf("Y  Delivered-fuel SF homes with ducted H+C:         %4.1f%%\n", y_stat$pct))
cat(sprintf("Z  NE delivered-fuel SF homes WITHOUT ducted H+C:   %4.1f%%\n", z_stat$pct))

cat("\nParagraph fill-in:\n")
cat(sprintf(
  "  '...while %.0f%% of U.S. single-family homes have ducted heating\n",
  x_stat$pct))
cat(sprintf(
  "   and cooling, only %.0f%% of homes that use delivered fuels have ducting.\n",
  y_stat$pct))
cat(sprintf(
  "   In the Northeast, %.0f%% of homes with delivered fuels do not have\n",
  z_stat$pct))
cat(  "   centralized ducting...'\n")

# ── 6. Supporting breakdown: NE delivered-fuel heating equipment ──────────────
cat("\n─────────────────────────────────────────────────────────\n")
cat("Supporting breakdown: heating equipment in NE delivered-fuel SF homes\n")
cat("─────────────────────────────────────────────────────────\n")
cat("  EQUIPM codes: 2=steam/hot-water radiators, 3=central forced-air,\n")
cat("                4=heat pump, 7=room heater, 99=other\n\n")

ne_del_breakdown <- sf |>
  filter(is_delivered, is_northeast) |>
  group_by(EQUIPM) |>
  summarise(weighted_n = sum(NWEIGHT), .groups = "drop") |>
  mutate(pct = weighted_n / sum(weighted_n) * 100) |>
  arrange(desc(pct))

print(ne_del_breakdown, n = Inf)
