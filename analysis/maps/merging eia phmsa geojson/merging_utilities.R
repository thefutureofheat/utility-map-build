# Purpose: Merge gas_territories.geojson with PHMSA data
#          (6/24/2026) and add EIA data
# Author: Kiera Murray
# Date: 6/18/2026

# set working directory for my device (inside resources folder)
setwd("~/Library/CloudStorage/GoogleDrive-kiera@thefutureofheat.com/Shared drives/Intern & Fellow Projects/Kiera/resources")

# load in gas_territories.geojson data
library(tidyverse)
library(sf)
geometries <- sf::st_read("energymap/data/base/gas_territories_with_location.geojson")
geometries <- sf::st_read("energymap/data/processed/gas_territories.geojson")

# load in PHMSA 2024 data
phmsa <- read.csv("Gas Distribution Infrastructure/annual_gas_distribution_2010_present/GD AR 2024.csv")

# merge by operator name and check for failed matches
geometries_small <- geometries %>% mutate(name = NAME) %>% mutate(geom = TRUE) %>% select(name, geom)
phmsa_small <- phmsa %>% mutate(name = OPERATOR_NAME) %>% mutate(phmsa = TRUE) %>% select(name, phmsa)
naive_merge <- phmsa_small %>% full_join(geometries_small, relationship = "many-to-many") %>% filter(name != "")
naive_merge_summary <- naive_merge %>% group_by(geom, phmsa) %>% summarize(n())
# 304 rows matched; 1045 rows missing phmsa data; 1329 rows missing geometry
# after dropping empty phmsa, 1184 rows missing geometry
mismatches <- naive_merge %>% filter(is.na(geom) | is.na(phmsa))

# merge by (operator name, state) and check for failed matches
geometries_small <- geometries %>% mutate(name = NAME) %>% mutate(state = LOCATION) %>% 
  mutate(geom = TRUE) %>% select(name, state, geom)
phmsa_small <- phmsa %>% mutate(name = OPERATOR_NAME) %>% mutate(state = STOP) %>% 
  mutate(phmsa = TRUE) %>% select(name, state, phmsa)
naive_merge <- phmsa_small %>% 
  full_join(geometries_small, relationship = "many-to-many", by = join_by(name, state)) %>% 
  filter(name != "")
naive_merge_summary <- naive_merge %>% group_by(geom, phmsa) %>% summarize(n())
# 247 rows matched; 1050 rows missing phmsa data; 1188 rows missing geometry (after dropping empty phmsa)
mismatches <- naive_merge %>% filter(is.na(geom) | is.na(phmsa))Can 

# tests for Noah 6/18/2026
test <- phmsa %>% filter(OPERATOR_NAME == "AERO ENERGY")
op <- phmsa %>% group_by(OPERATOR_TYPE) %>% summarize(n())
priv<- phmsa %>% filter(OPERATOR_TYPE == "Privately Owned")

# examine Claude's fuzzy merge
merged <- sf::st_read("energymap/data/processed/gas_territories_phmsa_2024.geojson") %>% 
  select(NAME, LOCATION, TYPE, match_type, phmsa_MMILES_TOTAL, phmsa_OPERATOR_NAME, phmsa_STOP, phmsa_OPERATOR_TYPE)
merge_summary <- merged %>% sf::st_drop_geometry() %>% 
  filter(!is.na(phmsa_MMILES_TOTAL)) %>% 
  distinct(phmsa_MMILES_TOTAL, phmsa_OPERATOR_NAME, .keep_all = TRUE) %>% 
  mutate(matched = ifelse(match_type == "phmsa_only", FALSE, TRUE)) %>% 
  group_by( matched) %>% summarise(n_companies = n(), total_mi = sum(phmsa_MMILES_TOTAL, na.rm = TRUE))
merge_summary <- merge_summary %>% mutate(pct_mi = 100*total_mi / sum(merge_summary$total_mi))

utilities <- merged %>% filter(str_detect(phmsa_OPERATOR_NAME, "CENTERPOINT"))
utilities <- merged %>% filter(phmsa_STOP == "NE")

utilitiesjson <- merged %>% filter(str_detect(NAME, "ENTERGY"))
utilitiesjson <- merged %>% filter(LOCATION == "TX")

priority <- merged %>% arrange(desc(phmsa_MMILES_TOTAL)) %>% 
  mutate(cum_sum = cumsum(phmsa_MMILES_TOTAL)) %>% 
  filter(!is.na(cum_sum)) %>% 
  mutate(cum_pct = cum_sum/max(cum_sum)) %>% 
  filter(phmsa_MMILES_TOTAL > 1000)

priority_phmsa <- merged %>% arrange(desc(phmsa_MMILES_TOTAL)) %>% 
  filter(match_type == "phmsa_only") %>% 
  filter(phmsa_MMILES_TOTAL > 1000)

utonly <- merged %>% filter(match_type == "no_match")




# Merge with EIA data
# examine Claude's fuzzy merge with EIA data
merged3 <- sf::st_read("all_ng_data/processed/eia176_geojson_merged.geojson")
results3 <- merged3 %>% sf::st_drop_geometry() %>% 
  select(Name, EIA_state, geo_NAME, geo_LOCATION, phmsa_OPERATOR_NAME, geo_phmsa_STOP, phmsa_MMILES_TOTAL) %>% 
  mutate(eia = !is.na(merged3$Name)) %>% 
  mutate(geo = !is.na(merged3$geo_NAME)) %>% 
  mutate(phmsa = !is.na(merged3$phmsa_OPERATOR_NAME))
results3_data_summary <- results3 %>% 
  group_by(phmsa, geo, eia) %>% summarise(n())
results3_mileage_summary <- results3 %>% 
  filter(!is.na(phmsa_MMILES_TOTAL)) %>% 
  distinct(phmsa_MMILES_TOTAL, phmsa_OPERATOR_NAME, .keep_all = TRUE) %>% 
  group_by(phmsa, geo, eia) %>% summarise(n_companies = n(), mileage = sum(phmsa_MMILES_TOTAL))
results3_mileage_summary <- results3_mileage_summary %>% 
  mutate(pct_mi = mileage/sum(results3_mileage_summary$mileage))

priority_m3 <- results3 %>% arrange(desc(phmsa_MMILES_TOTAL)) %>% 
  mutate(cum_sum = cumsum(phmsa_MMILES_TOTAL)) %>% 
  filter(!is.na(cum_sum)) %>% 
  mutate(cum_pct = cum_sum/max(cum_sum)) %>% 
  filter(phmsa_MMILES_TOTAL > 1000) %>% 
  filter(eia == FALSE)


eias <- results3 %>% filter(str_detect(Name, "QUESTAR"))
eias <- results3 %>% filter(str_detect(geo_NAME, "QUESTAR"))
eias <- results3 %>% filter(str_detect(phmsa_OPERATOR_NAME, "ATMOS"))
namestring <- "KINDER"
eias <- results3 %>% filter(str_detect(Name,namestring) | str_detect(geo_NAME,namestring) | str_detect(phmsa_OPERATOR_NAME,namestring))


geos <- results3 %>% filter(geo==TRUE) %>% 
  filter(phmsa+geo+eia < 3)



sales <- merged3 %>% sf::st_drop_geometry() %>% 
  mutate(eia = !is.na(merged3$Name)) %>% 
  mutate(geo = !is.na(merged3$geo_NAME)) %>% 
  mutate(phmsa = !is.na(merged3$phmsa_OPERATOR_NAME)) %>% 
  filter(eia == TRUE) %>% 
  select(Name, EIA_state, Commercial.Sales..VL., Electric.Power.Sales..VL., Industrial.Sales..VL., Other.Sales..VL., Residential.Sales..VL., Vehicle.Fuel.Sales..VL., 
         Commercial.Sales..CS., Electric.Power.Sales..CS., Industrial.Sales..CS., Other.Sales..CS., Residential.Sales..CS., Vehicle.Fuel.Sales..CS., geo, phmsa) %>% 
  mutate(across(where(is.numeric), ~replace_na(., 0))) %>% 
  mutate(totalsales_vol = Commercial.Sales..VL. + Electric.Power.Sales..VL. + Industrial.Sales..VL. + Other.Sales..VL. + Residential.Sales..VL. + Vehicle.Fuel.Sales..VL.) %>% 
  mutate(totalsales_cost = Commercial.Sales..CS. + Electric.Power.Sales..CS. + Industrial.Sales..CS. + Other.Sales..CS. + Residential.Sales..CS. + Vehicle.Fuel.Sales..CS.)
  
salescost <- sales %>% 
  arrange(desc(totalsales_cost)) %>% 
  mutate(cum_sum = cumsum(totalsales_cost)) %>% 
  filter(!is.na(cum_sum)) %>% 
  mutate(cum_pct = cum_sum/max(cum_sum)) %>% 
  filter(totalsales_cost > 100000000) %>% 
  filter(!(geo & phmsa))

salesvol <- sales %>% 
  arrange(desc(totalsales_vol)) %>% 
  mutate(cum_sum = cumsum(totalsales_vol)) %>% 
  filter(!is.na(cum_sum)) %>% 
  mutate(cum_pct = cum_sum/max(cum_sum)) %>% 
  filter(totalsales_vol > 10000000) %>% 
  filter(!(geo | phmsa)) 
  
plottingdat <- merged3 <- sf::st_read("all_ng_data/processed/eia176_phmsa_for_mapping.geojson")




eia176 <- read.csv("all_ng_data/processed/all_data_176_labeled.csv")
unique(eia176$YEAR) # 28 unique years, 1997-2024

fullphmsa <- read.csv("all_ng_data/processed/phmsa_all_years.csv")

phmsatimeseries <- sf::st_read("all_ng_data/processed/phmsa_timeseries.json")

eiacheck <- eia176 %>% filter(YEAR == 2010) %>% 
  filter(LINE >= 1010 & LINE <= 1060) %>% filter(ATYPE == "VL") %>% 
  group_by(ID, Name) %>% summarise(total_sales = sum(VALUE)) %>% 
  arrange(desc(total_sales))
eiacheck$cum_sum <- cumsum(eiacheck$total_sales)
eiacheck$cum_pct <- eiacheck$cum_sum/max(eiacheck$cum_sum)
eiacheckpct <- eiacheck %>% filter(cum_pct < 0.95)
# in 2024, cutoff = 3,080,267 MMcf
# in 2010, cutoff = 3,128,983 MMcf
# in 1997, cutoff = 3,521,794 MMcf



incidents <- readRDS("incident_master.rds")
inc <- incidents %>% filter(inc_year == 2025)






