# Builds a state-year panel (50 states + DC, 1990-present) of:
#   - effective minimum wage (state rate vs. federal floor, whichever binds), from FRED
#   - per-capita personal income, from BEA SAINC1 (LineCode 3)
#
# Requires env vars: FRED_API_KEY, BEA_API_KEY
#
# Income measure note: this uses BEA per-capita personal income (mean, individual-level,
# includes non-wage income) as a single consistent series for the full 1990-present range.
# It is NOT median household income. A median-household-income series (e.g. Census ACS)
# only exists from 2005 onward and would require splicing to a second source for 1990-2004;
# that approach was dropped in favor of this single-source series for simplicity.

library(fredr)
library(httr)
library(jsonlite)
library(dplyr)
library(tidyr)
library(purrr)
library(stringr)

fred_key <- Sys.getenv("FRED_API_KEY")
bea_key  <- Sys.getenv("BEA_API_KEY")

if (identical(fred_key, "")) {
  stop("FRED_API_KEY environment variable is not set.")
}
if (identical(bea_key, "")) {
  stop("BEA_API_KEY environment variable is not set.")
}

fredr_set_key(fred_key)

START_YEAR <- 1990

# ---- state crosswalk: 50 states + DC -----------------------------------
state_xwalk <- tibble(
  state_name = c(state.name, "District of Columbia"),
  state      = c(state.abb,  "DC")
)

# ---- 1. Minimum wage panel (FRED) ---------------------------------------

federal_floor <- fredr(series_id = "STTMINWGFG") |>
  transmute(year = as.integer(format(date, "%Y")), fed_wage = value) |>
  filter(year >= START_YEAR)

fetch_state_wage <- function(st) {
  series_id <- paste0("STTMINWG", st)
  out <- tryCatch(
    fredr(series_id = series_id),
    error = function(e) NULL
  )
  if (is.null(out) || nrow(out) == 0) {
    return(tibble(state = st, year = integer(), state_wage = double()))
  }
  out |>
    transmute(state = st, year = as.integer(format(date, "%Y")), state_wage = value) |>
    filter(year >= START_YEAR)
}

state_wages <- map_dfr(state_xwalk$state, fetch_state_wage)

min_wage_years <- federal_floor$year

min_wage_panel <- state_xwalk |>
  select(state) |>
  crossing(year = min_wage_years) |>
  left_join(state_wages, by = c("state", "year")) |>
  left_join(federal_floor, by = "year") |>
  mutate(
    min_wage_effective = pmax(coalesce(state_wage, -Inf), fed_wage),
    min_wage_source = if_else(
      !is.na(state_wage) & state_wage >= fed_wage,
      "state", "federal_floor"
    )
  ) |>
  select(state, year, min_wage_effective, min_wage_source)

# ---- 2. Per-capita personal income panel (BEA SAINC1, LineCode 3) ------

bea_url <- "https://apps.bea.gov/api/data/"
bea_resp <- GET(bea_url, query = list(
  UserID       = bea_key,
  method       = "GetData",
  datasetname  = "Regional",
  TableName    = "SAINC1",
  LineCode     = 3,
  GeoFips      = "STATE",
  Year         = "ALL",
  ResultFormat = "JSON"
))

if (http_error(bea_resp)) {
  stop("BEA API request failed: HTTP ", status_code(bea_resp))
}

bea_json <- fromJSON(content(bea_resp, as = "text", encoding = "UTF-8"), simplifyVector = FALSE)

bea_error <- purrr::pluck(bea_json, "BEAAPI", "Results", "Error")
if (!is.null(bea_error)) {
  stop("BEA API returned an error: ", jsonlite::toJSON(bea_error, auto_unbox = TRUE))
}

bea_rows <- purrr::pluck(bea_json, "BEAAPI", "Results", "Data")

income_raw <- map_dfr(bea_rows, function(r) {
  tibble(
    state_name = r$GeoName,
    year       = as.integer(r$TimePeriod),
    income_per_capita = suppressWarnings(as.numeric(r$DataValue))
  )
})

income_panel <- income_raw |>
  mutate(state_name = str_trim(str_remove(state_name, "\\*$"))) |>
  inner_join(state_xwalk, by = "state_name") |>
  filter(year >= START_YEAR) |>
  select(state, year, income_per_capita)

# ---- 3. Merge into final panel ------------------------------------------

common_max_year <- min(max(min_wage_panel$year), max(income_panel$year))

panel <- state_xwalk |>
  select(state) |>
  crossing(year = START_YEAR:common_max_year) |>
  left_join(min_wage_panel, by = c("state", "year")) |>
  left_join(income_panel, by = c("state", "year")) |>
  arrange(state, year)

# ---- 4. Write output -----------------------------------------------------

# Relative to this script's folder, so run it from scripts/.
out_dir <- "../processed"
if (!dir.exists(out_dir)) dir.create(out_dir, recursive = TRUE)
out_path <- file.path(out_dir, "income_minwage_panel.csv")
write.csv(panel, out_path, row.names = FALSE)

# ---- 5. Console summary ---------------------------------------------------

n_states <- n_distinct(panel$state)
year_range <- range(panel$year)
share_federal_floor <- mean(panel$min_wage_source == "federal_floor", na.rm = TRUE)
n_missing_income <- sum(is.na(panel$income_per_capita))
n_missing_wage <- sum(is.na(panel$min_wage_effective))

cat("\n===== Panel build summary =====\n")
cat(sprintf("Year range: %d - %d\n", year_range[1], year_range[2]))
cat(sprintf("States: %d (50 states + DC)\n", n_states))
cat(sprintf("Rows: %d\n", nrow(panel)))
cat(sprintf("Share of state-years where federal floor binds: %.1f%%\n", 100 * share_federal_floor))
cat(sprintf("Missing min_wage_effective: %d rows\n", n_missing_wage))
cat(sprintf("Missing income_per_capita: %d rows\n", n_missing_income))
cat(sprintf("Output written to: %s\n", normalizePath(out_path)))
cat("Note: income_per_capita is BEA per-capita personal income (mean, individual-level),\n")
cat("      not median household income.\n")
