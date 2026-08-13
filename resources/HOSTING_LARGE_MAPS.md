# Hosting Large Maps: GitHub + Cloudflare

**Purpose:** Host a web map whose tile data is too large for Git, and serve those tiles so
the browser loads only what's on screen ("dynamic loading") instead of downloading
everything up front.

**Reference implementation:** `old/Heating Fuel Mapping/` in this folder — a MapLibre GL map of
census-tract heating fuel shares, live at
[noahraus.github.io/heating-fuel-map](https://noahraus.github.io/heating-fuel-map/). Every
step below is grounded in that project's actual files (`build/build_tiles.sh`,
`docs/index.html`, `docs/data/`). Paths and code are copied from the working code, not
invented — reuse them as a template for new maps.

**Last updated:** 2026-07-15

---

## 1. Why split GitHub and Cloudflare

GitHub is great for versioned text (the app, small per-year data) but a poor fit for large
binary tiles:

| Limit | Value |
|---|---|
| GitHub hard per-file limit | 100 MB (push rejected above this) |
| GitHub Pages published site | ≤ 1 GB total, 100 GB/month soft bandwidth cap |

The tract tile archives in the reference project are **121 MB and 130 MB** — over the
per-file limit. So the project splits responsibilities exactly along the GitHub size
boundary:

```
┌─────────────────────────────────────────┐      ┌────────────────────────────────────┐
│  GitHub Pages  (serves docs/)            │ HTTP │  Cloudflare R2  (object storage)     │
│  docs/index.html      MapLibre app       │ range│  tracts_2010.pmtiles   (121 MB)      │
│  docs/data/manifest.json                 │ ────▶│  tracts_2020.pmtiles   (130 MB)      │
│  docs/data/2010.json … 2024.json         │ reqs │                                      │
│  (APP + small data — versioned, free)    │      │  (big tiles — cheap, zero egress)    │
└─────────────────────────────────────────┘      └────────────────────────────────────┘
              ▲                                                  ▲
              └──────────── user's browser (MapLibre GL JS) ─────┘
```

- **App + small data** (`docs/`, a few MB of HTML + per-year JSON) → **GitHub Pages**.
- **Large tiles** (`docs/tiles/*.pmtiles`) → **Cloudflare R2**. These are **gitignored** —
  see `Heating Fuel Mapping/.gitignore`:
  ```
  # PMTiles live in Cloudflare R2, not the repo
  docs/tiles/
  ```
- **Dynamic loading** is a property of the **PMTiles** format + **HTTP range requests**: the
  browser requests only the byte ranges for tiles in the current viewport/zoom.

**Why Cloudflare R2:** zero egress fees. Map serving is bandwidth-heavy; on S3/GCS egress is
the painful line item. R2 is S3-API compatible, so standard tooling works.

---

## 2. Build the tiles (PMTiles via tippecanoe)

`Heating Fuel Mapping/build/build_tiles.sh` converts full-resolution GeoJSON (produced by
`build/prepare_data.R`, gitignored under `build/geojson/`) into PMTiles archives. Install:

```bash
brew install tippecanoe        # also: brew install pmtiles  (for inspection)
```

The exact invocation used by the project:

```bash
tippecanoe \
  --output=docs/tiles/tracts_2020.pmtiles \
  --force \
  --layer=tracts \
  --minimum-zoom=2 \
  --maximum-zoom=12 \
  --coalesce-densest-as-needed \
  --extend-zooms-if-still-dropping \
  --no-tile-size-limit \
  --quiet \
  build/geojson/tracts_2020.geojson
```

- `--layer=tracts` sets the **source-layer name** the client references (see §4).
- `z2–z12` — tippecanoe simplifies per zoom automatically; no pre-simplification needed.
- `--coalesce-densest-as-needed` + `--extend-zooms-if-still-dropping` keep dense areas
  intact instead of dropping features.

> **Critical — do NOT use `--promote-id` / `--use-attribute-for-id`.** tippecanoe coerces
> string IDs to integers, which **drops leading zeros from FIPS GEOIDs** (e.g. `01001…`
> becomes `1001…`). The project keeps `GEOID` as an ordinary tile **property** and promotes
> it to the feature id **client-side** instead (see §4). This is the single most important
> non-obvious detail in the whole pipeline. The rationale is documented inline in
> `build_tiles.sh`.

Inspect the result before uploading:

```bash
pmtiles show docs/tiles/tracts_2020.pmtiles   # confirms zoom range + layer name "tracts"
```

---

## 3. Host the tiles on Cloudflare R2

### 3.1 Upload

Create a bucket (R2 → Create bucket), then upload the archives. The project uploads
`docs/tiles/*.pmtiles` manually via the dashboard; for scripting, the S3-compatible endpoint
works too:

```bash
aws s3 cp docs/tiles/tracts_2020.pmtiles \
  s3://<bucket>/tracts_2020.pmtiles \
  --endpoint-url https://<ACCOUNT_ID>.r2.cloudflarestorage.com
```

(Create an R2 API token under R2 → Manage API Tokens; keep keys in the shell env, never in
the repo.)

### 3.2 Expose publicly

The reference project uses R2's **public `r2.dev` subdomain** — the client's `TILES_BASE` is
literally:

```js
const TILES_BASE = "https://pub-8c4e828b62a74733980cdceabef9a6ea.r2.dev";
```

Enable it under R2 → bucket → **Settings → Public access → Allow Access (r2.dev)**.

> **Recommended upgrade for production traffic:** the `r2.dev` subdomain is rate-limited and
> not meant for production. Connect a **custom domain** (R2 → Settings → Public access →
> Connect a custom domain, e.g. `data.yourmap.org`) to route through Cloudflare's CDN with
> your own TLS and caching, then point `TILES_BASE` at it. The client code needs no other
> change.

### 3.3 CORS — required, configured in the dashboard (not in the repo)

The app is served from `github.io` but fetches tiles from `r2.dev` — a **cross-origin**
request using **range headers**. Both must be allowed or tiles fail silently. This lives in
the R2 dashboard (R2 → bucket → Settings → CORS policy), which is why there's no CORS file
in the repo:

```json
[
  {
    "AllowedOrigins": ["https://noahraus.github.io"],
    "AllowedMethods": ["GET", "HEAD"],
    "AllowedHeaders": ["Range", "If-Match", "If-None-Match"],
    "ExposeHeaders": ["ETag", "Content-Length", "Content-Range", "Accept-Ranges"],
    "MaxAgeSeconds": 3600
  }
]
```

`Range` in `AllowedHeaders` and `Content-Range`/`Accept-Ranges` in `ExposeHeaders` are what
make partial/dynamic loading work. List every origin the app is served from (the GitHub
Pages domain plus any custom domain).

---

## 4. The client (docs/index.html)

The frontend loads MapLibre GL + PMTiles from unpkg, registers the `pmtiles://` protocol, and
adds each vintage as a vector source pointed at R2. This is the actual code:

```js
// Libraries (loaded in <head>)
//   https://unpkg.com/maplibre-gl@4/dist/maplibre-gl.js
//   https://unpkg.com/pmtiles@3/dist/pmtiles.js

// Register the pmtiles:// protocol so MapLibre can range-read the archive
const protocol = new pmtiles.Protocol();
maplibregl.addProtocol('pmtiles', protocol.tile.bind(protocol));

const TILES_BASE = "https://pub-8c4e828b62a74733980cdceabef9a6ea.r2.dev";

// Add the vector source + fill layer
map.addSource(`tracts-${v}`, {
  type:      'vector',
  url:       `pmtiles://${TILES_BASE}/tracts_${v}.pmtiles`,
  promoteId: { tracts: 'GEOID' }   // <-- promotes the GEOID *string* property to feature id,
});                                 //     preserving leading zeros (see §2)

map.addLayer({
  id:     `fill-${v}`,
  type:   'fill',
  source: `tracts-${v}`,
  'source-layer': 'tracts',        // must match tippecanoe --layer=tracts
  paint:  { 'fill-color': '#d0d0d0', 'fill-opacity': 0.82 }
});
```

The `pmtiles://` URL is what makes MapLibre issue range requests for only the tiles in view —
that is the dynamic loading, with no tile server involved.

**Basemap note:** the basemap is external CARTO raster tiles and OpenMapTiles glyphs loaded
directly by the client — it is *not* on R2. Only the project's own vector tiles live on R2.

### Joining data to tiles — colors via a `match` expression (not setFeatureState)

The tiles carry only geometry + `GEOID`. Per-year attributes live in small JSON files on
GitHub Pages. The client fetches `data/manifest.json` (year list + which tract vintage each
year uses), then the selected year's file, e.g. `data/2024.json`:

```json
{"meta":{"year":2024,"vintage":"2020","total_hh":128445883},
 "01001020100":{"g":0.4538,"e":0.5462,"f":0,"o":0,"n":736,
                "nm":"Census Tract 201; Autauga County; Alabama",
                "cg":"#C23C81","ce":"#1F998A","cf":"#170C3A","co":"#26172A"}, ...}
```

Colors are **precomputed server-side** (the `cg`/`ce`/`cf`/`co` hex fields) and applied by
building a MapLibre **`match` expression on `fill-color`**, keyed on the feature id:

```js
// ['match', ['to-string', ['id']], geoid1, color1, geoid2, color2, ..., fallback]
// Evaluated at render time for every feature, so tiles that stream in *after* the
// year is selected still get the right color — no race condition, no per-feature JS.
```

> The project uses this render-time `match` expression, **not** `map.setFeatureState()`.
> (A stale comment in `build_tiles.sh` mentions `setFeatureState`; the shipped client code in
> `docs/index.html` uses the `match`-expression approach — follow the code.) `['to-string',
> ['id']]` coerces the promoted GEOID id back to a string before matching, which is why
> preserving the string GEOID in §2 matters.

---

## 5. Deploy the app on GitHub Pages

The project serves from the **`docs/` folder** on the default branch:

1. Push the repo.
2. **Settings → Pages → Source: Deploy from a branch**, choose `main` / **`/docs`**.
3. Live at `https://<user>.github.io/<repo>/` (here: `noahraus.github.io/heating-fuel-map`).

Because `docs/tiles/` is gitignored, the push contains only the app and per-year JSON — the
heavy tiles never enter Git history.

---

## 6. Full reproduce / update workflow

From `Heating Fuel Mapping/README.md`:

```bash
# 1. Pull ACS data, export full-res GeoJSON + per-year data JSONs
Rscript build/prepare_data.R

# 2. Build PMTiles (~10 min per vintage)
bash build/build_tiles.sh

# 3. Upload docs/tiles/*.pmtiles to Cloudflare R2
#    (or any static host that supports HTTP range requests)

# 4. Confirm TILES_BASE in docs/index.html points at your R2 bucket
#    const TILES_BASE = "https://<your-bucket>.r2.dev";

# 5. Push docs/ to GitHub; Pages redeploys automatically
git push
```

**Adding a new ACS year** (geometry unchanged): edit `YEARS_2020_TRACTS` in
`build/prepare_data.R`, rerun it (only the new year is fetched; others are cached), and push
`docs/data/`. **No tile rebuild or re-upload** is needed unless the tract vintage changes —
this is the payoff of separating geometry (tiles on R2) from attributes (JSON on GitHub).

---

## 7. Verification checklist

- [ ] `pmtiles show file.pmtiles` reports zoom range z2–z12 and layer name `tracts`.
- [ ] Tile reachable: `curl -I https://<bucket>.r2.dev/tracts_2020.pmtiles` → `200`,
      `accept-ranges: bytes`.
- [ ] Range works: `curl -H "Range: bytes=0-99" -I <url>` → **`206 Partial Content`**.
- [ ] No CORS errors in the browser console when the Pages app loads tiles from R2.
- [ ] `promoteId` layer name and `--layer` / `source-layer` all say `tracts`.
- [ ] Choropleth colors appear (confirms the `match` expression is joining GEOID → JSON).
- [ ] GEOIDs keep leading zeros (spot-check an Alabama `01…` tract is colored).

---

## 8. Cost and limit summary

| | Free tier | Role in this project |
|---|---|---|
| GitHub Pages | Free (public repo) | `docs/` app + per-year JSON |
| Cloudflare R2 storage | 10 GB free, then ~$0.015/GB-mo | the two `.pmtiles` archives (~250 MB total) |
| Cloudflare R2 egress | **$0** | reason to use R2 over S3/GCS |
| Cloudflare R2 operations | 1M Class A + 10M Class B/mo free | range reads (CDN caching keeps you well under) |

---

## 9. When this stack is *not* the right choice

- **Need server-side filtering / auth / per-user data:** static object storage can't do it —
  use a tile server (Martin, tileserver-gl) or a Cloudflare Worker in front of R2.
- **Data is small (< ~25 MB total):** skip R2 — commit the PMTiles/GeoJSON to the repo and
  serve from GitHub Pages directly (as the project already does for `docs/data/`).
- **Frequent in-place tile edits:** re-uploading same-named archives fights CDN caches;
  version the filename (`tracts_2020_v2.pmtiles`) and bump `TILES_BASE` references instead.
