# Pipeline Architecture & Geographic Discovery

Leads Hunter separates **free broad discovery**, **semantic LLM qualification**, **selective technical enrichment**, and **deterministic scoring** so you get high-precision B2B leads at near-zero API cost.

```text
[1. Discovery]  OSM Overpass (free, mirror rotation) OR Google Places Quad-Tile (Pro SKU)
       │
       ▼  Deduplicate in SQLite (skip already triaged place_ids)
[2. Triage]     Priority-ordered batches of 25 -> Active LLM applies 0-100 fit rubric
       │        (Judges strictly by sector + name; NEVER assumes missing OSM URL = no site)
       ▼  Keep only fit >= fit_min (default 60)
[3. Enrich]     Optional Google IDs-Only (free) -> Place Details (Enterprise SKU, kept only)
       │        + SSRF-safe HTTP website audit (HTTPS, viewport, platforms, social, excerpt)
       │        + Optional PageSpeed Insights (mobile score 0-100)
       ▼
[4. Score]      Deterministic 0-100 engine (zero AI guesswork, explainable signal codes)
       │
       ▼
[5. Action]     Ranked export (MD/CSV/JSON) + Sector study + Evidence-only Dossier + Route
```

---

## Stage 1A: OpenStreetMap Overpass (Default, 100% Free)

### Single Lightweight Overpass QL Query
```overpassql
[out:json][timeout:90];
nwr(around:{radius_m},{lat},{lng})[name][~"^(shop|amenity|craft|office|healthcare|tourism|leisure)$"~"."];
out tags center;
```

### Production Lessons Built Into `engine/osm.py`
1. **Mirror Rotation + Progressive Backoff**:
   The primary `overpass-api.de` instance frequently returns `429` or `502/504 ("at capacity")` during peak hours. The engine automatically rotates across public mirrors with progressive waits:
   - `https://overpass-api.de/api/interpreter`
   - `https://maps.mail.ru/osm/tools/overpass/api/interpreter`
   - `https://overpass.private.coffee/api/interpreter`
   - `https://overpass.kumi.systems/api/interpreter`
2. **Polite Identification**:
   Set `LEADS_HUNTER_USER_AGENT="your-app/1.0 (contact@yourdomain.com)"` to respect Overpass and Nominatim usage policies.
3. **Aggressive Noise Removal**:
   Strips street furniture (`bench`, `parking`, `waste_basket`, `fountain`, `toilets`), public institutions (`school`, `university`, `hospital`, `townhall`, `police`, `courthouse`, `place_of_worship`), utilities (`atm`, `bank`, `fuel`, `post_office`), `shop=vacant`, and `disused=*`.
4. **Automatic Major Chain Filtering**:
   Elements carrying `brand:wikidata` (typically national/international franchises) are excluded by default. Pass `--include-chains` if your ICP targets franchises or multi-location enterprises.
5. **The OSM Website-Coverage Gotcha**:
   In smaller cities and many countries, OSM has very sparse `website` and `contact:instagram` tags (often <5% populated). Consequently:
   - Triage MUST ignore whether OSM lists a website.
   - Without Google Place Details or web verification, missing OSM websites are tagged `website_unverified` (`0` points) rather than falsely scoring `no_website` (`+45`).

---

## Stage 1B: Optional Google Places API (New) with Quad-Tile Coverage

Use `--source google` when OSM coverage in a town is too sparse or when you need near-complete urban density.

### Recursive Quad-Tile Algorithm (`engine/quadtree.py`)
Google Places Nearby Search returns at most **20 places per call**. A naive single-circle query silently truncates dense neighborhoods.
1. Cover the target circle `(lat, lng, radius_m)` with a square grid of circles of radius `TILE_M = 500 m` and cell spacing `step = TILE_M * sqrt(2)`.
2. Drop any grid cell whose closest point lies farther than `radius_m` from the center.
3. For every tile returning `>= 20` places whose child radius `r / sqrt(2) >= MIN_TILE_M (60 m)`, split into **4 overlapping quarter-circles** centered at `(±r/2, ±r/2)` with radius `r / sqrt(2)`.
4. Filter results by exact Haversine distance `<= radius_m` and deduplicate by `place_id`.
5. **Resumable State**: if quota or `--max-calls` halts a sweep, remaining tiles and counters are persisted in SQLite (`scans.progress_json`). Resume later with `sweep --resume <scan_id>` without repeating a single call.

### Pre-Sweep Cost Estimate
Dense urban centers average `~5` Nearby Search calls per initial 500m tile (`DENSE_FACTOR = 5`). Always run `estimate --radius <m> --source google` before starting a Google sweep.

### SKU Budget Discipline (`engine/places.py`)
| Call | Endpoint | Field Mask | Free Monthly Tier | When Used |
|---|---|---|---|---|
| Nearby Search | `places:searchNearby` | `places.id, displayName, formattedAddress, location, types, primaryType, businessStatus, googleMapsUri` | **5,000 / mo** (Pro SKU) | Only when `--source google` |
| OSM → Google ID Bridge | `places:searchText` | `places.id` | **Unlimited** (IDs-Only SKU) | First step of `--google-details` on `osm:` leads |
| Place Details | `places/{place_id}` | Pro + `websiteUri, rating, userRatingCount, regularOpeningHours, nationalPhoneNumber, reservable` | **1,000 / mo** (Enterprise SKU) | **ONLY** on qualified (`fit >= 60`) leads |
| PageSpeed Mobile | `runPagespeed` | `strategy=mobile&category=performance` | Free API quota | Only on live non-social websites |

### Excluded Primary Types Pitfall
Google Places API (New) rejects invalid Table A types (such as `place_of_worship`) with HTTP `400`. `engine/places.py` uses only verified Table A types (`church`, `mosque`, `synagogue`, `hindu_temple`, `school`, `hospital`, `bank`, `atm`, `gas_station`, `local_government_office`, etc.).
