---
title: "Milestones 5 & 6 — Strategy and Implementation Plan"
subtitle: "Spatial Analysis & Modeling Systems, then Spatial Decision System & Network Intelligence"
date: "Planned — Weeks 9–14"
---

# 1. What the project is

The system maps flood risk in the Mukuru informal settlements along the Ngong River in Nairobi.
The question it answers: *where is flood risk highest, who and what is exposed, and where should
money and effort be spent first?*

The work is split into six milestones. Milestones 1–4 are already done. This document explains
what they produced, and how Milestones 5 and 6 will turn the data into analysis and finally into
decision support.

# 2. What is already done (Milestones 1–4)

## Milestone 1 — Spatial Representation & Coordinate Foundations

This milestone answered "how do we describe the geography on a computer?"

* The study area (the AOI) was drawn as a box covering the Mukuru settlements, about
  5.6 km × 3.3 km (18.5 km²).
* Two coordinate systems were chosen: **WGS 84 (EPSG:4326)** for storing and sharing data
  (GPS, web maps) and **UTM zone 37S (EPSG:32737)** for all calculations, because distances in
  degrees are not meaningful. All analysis happens in metres.
* A common grid was set: **30 m pixels** for terrain data, 10 m for satellite imagery.
* Data sources were chosen and downloaded: OpenStreetMap (roads, buildings, rivers, facilities),
  a digital elevation model (DEM), and satellite imagery.

## Milestone 2 — Vector Data Modelling & Spatial Structure

This milestone turned raw OpenStreetMap lines and polygons into a proper database.

* Features were organised into clear classes: buildings, villages, land use, river and streams,
  road network, facilities, and crossings.
* The road network was converted into a proper graph: lines (edges) joined at points (nodes).
  This matters in Milestone 6 for routing.
* The river was split into 100 m "reaches" so exposure can be measured along the river.
* **15 topology rules** were defined and checked (e.g. buildings must not overlap, must lie
  inside the study area, facilities should sit inside a building).

## Milestone 3 — Raster Data & Spatial Data Acquisition

This milestone added continuous fields (rasters) on top of the vector database.

* Terrain products from a Copernicus DEM at 30 m: elevation, slope, hillshade,
  a Copernicus-vs-SRTM difference layer, and **height above river (HAND)** — how high each
  pixel sits above the nearest river cell. HAND is the main hazard layer for Milestone 5.
* Satellite products from Sentinel-2 (10 m): NDVI (vegetation), NDWI/MNDWI (water), NDBI
  (built-up), plus a scene classification layer.
* ESA WorldCover land cover (10 m) and a built-up percentage per 30 m cell.
* Missing details were digitised by hand: water bodies, green space, open land, river
  cross-sections, and candidate ground control points.
* Every dataset was documented with ISO 19115 metadata (one XML file per dataset).
* Raster values were summarised onto every building (elevation, HAND, slope, NDVI, land cover),
  so 37 690 buildings now carry terrain attributes.

## Milestone 4 — Spatial Transformation & Data Quality

This milestone cleaned and verified everything before analysis.

* The scanned map was georeferenced using ground control points (RMSE ≈ 5 m).
* Datum differences (old Arc 1960 vs modern WGS 84) were resolved.
* Database cleaning fixed all *error-level* problems: overlapping buildings (106), overlapping
  villages (7), duplicate facilities (3). Remaining warnings are documented and accepted.
* Accuracy was assessed: DEMs agree to ~5 m RMSE; WorldCover detects built-up areas with
  94.9% overall accuracy; Copernicus DEM is the better DEM and was chosen as the primary one.
* The result is **`data/processed/mukuru_clean.gpkg`** — a clean database containing all
  feature classes, domain tables, relations, SQL views (`v_village_exposure`,
  `v_reach_exposure`, `v_critical_facilities_at_risk`, `v_buildings_described`), QA tables and
  four raster coverages. **Milestones 5–6 build directly on this file.**

# 3. Raw material available for Milestones 5–6

| What we have | Where | Why it matters |
|---|---|---|
| 37 690 buildings with terrain attributes (elevation, HAND, slope, NDVI, land cover, nearest road, reach) | `mukuru_clean.gpkg`, `bld_buildings` | Building-level risk scoring |
| River centreline + 100 m reaches + 300 m corridor | `hyd_river_segments`, `hyd_river_reaches`, `hyd_river_corridor` | Hazard zones and exposure counts |
| Road network as graph (edges + nodes) | `trn_road_edges`, `trn_nodes` | Routing and accessibility in M6 |
| 411 facilities incl. schools, clinics | `fac_facilities` | Critical exposure and travel-time analysis |
| 21 named villages | `adm_villages`, plus `v_village_exposure` view | Per-settlement summaries and rankings |
| DEM + slope + hillshade at 30 m | `data/processed/rasters/cop_*.tif` | Terrain analysis in M5 |
| HAND raster | `height_above_river_30m.tif` | Main hazard input; basis of flood classes |
| Sentinel-2 indices + WorldCover | `s2_*.tif`, `worldcover_*.tif` | Land-surface classification and covariates |

Known limits to respect (from the M4 report):
* No river gauge data → water levels must be *simulated* as scenarios, not measured.
* No building heights → use proxies (footprint area, levels field where present — only 0.4%
  populated).
* DEM is a surface model with ~5 m relative uncertainty → use wide risk bands.
* Data are fit for settlement-scale mapping, not engineering-grade flood depth.

# 4. Milestone 5 — Spatial Analysis & Modeling Systems (Weeks 9–12)

Goal: compute spatial relationships and produce analytical insight — maps and datasets that
explain *where* risk concentrates and *why*.

## 4.1 Buffering, overlay and spatial queries

**Plan.** Create multi-distance river buffers (50 m, 100 m, 300 m, 500 m) as new polygon layers
and overlay them with buildings, villages, facilities and land cover. The clean database
already has the 300 m corridor; M5 generalises this to a set of nested zones.

**Spatial queries to run:**
* "Buildings within X m of the river" → counts and lists per village and per reach
  (extends `v_village_exposure` and `v_reach_exposure`).
* "Facilities inside each flood band" → feeds `v_critical_facilities_at_risk`.
* "Buildings above/below a HAND threshold" → population and roof-area exposure.
* Overlay of flood bands × WorldCover built-up % → settlement density inside hazard zones.

**Outputs:** new layers (`flood_zone_50/100/300/500m`), query result tables, maps
(exposure-by-distance maps, facility exposure map).

## 4.2 Raster map algebra and classification

**Plan.** Use the existing rasters as inputs to simple arithmetic and reclassification —
no new downloads needed.

* **Reclassify HAND** into flood-exposure classes. Following the M4 guidance on wide bands:
  `< 3 m` (likely inundated in moderate events), `3–6 m` (possible in severe events),
  `6–15 m` (low), `> 15 m` (minimal). Save as `flood_class_30m.tif`.
* **Map algebra examples:**
  * `built_up_pressure = worldcover_builtup_pct_30m × (1 − ndvi_30m)` — dense, bare built-up land.
  * `drainage_stress = impervious_share / (slope + 1)` — flat, paved areas drain worst.
  * Combine with distance-to-river: `exposure_index_raster = f(flood_class, dist_river, built_up)`.
* **Classify satellite indices:** NDVI thresholds for vegetation health, NDWI/MNDWI for
  standing water detection (wet-season proxy), SCL to mask clouds/shadows before statistics.
* Classify WorldCover classes of interest (built-up 50, bare/sparse 60, cropland 40,
  grassland 30, water 80) into hazard-relevant groups.

**Outputs:** classified rasters, index rasters, legend tables, raster maps in
`outputs/maps/M5_*.png`.

## 4.3 Terrain analysis

**Plan.** Derive a full terrain suite from `cop_dem_30m.tif` (all at 30 m on the same grid):

* **Slope** — already exists; regenerate in the same script for consistency.
* **Aspect** — which way slopes face (affects sun, wind, drainage shading).
* **Curvature** — profile (flow acceleration) and plan (flow convergence) curvature; both
  feed flow routing.
* **Flow direction & flow accumulation** — run the DEM through a simple D8 algorithm
  (whitebox/tau-dem style, or a small custom implementation) to get where water would run and
  how much drains through each cell. Small study area = fast computation.
* **Wetness proxy** — slope × contributing area (a simple TWI-like index); flat low-lying
  cells score highest.
* Validate hydrologically: the Ngong River should appear as the main drainage line; check that
  flow accumulation aligns with the mapped river (a nice M5 check using existing data).

**Outputs:** aspect/curvature/flow accumulation/TWI rasters, a drainage-pattern map, and a
short note on whether the DEM supports drainage modelling.

## 4.4 Spatial interpolation (IDW)

There is no measured flood-level data, so interpolation is used for *proxy* surfaces:

* **Building height proxy:** interpolate a height estimate across the AOI. Inputs can be
  footprint area and the 0.4% of buildings with real `levels`, or footprint area alone as a
  volume proxy — clearly labelled as an estimate.
* **River water-level scenario surfaces:** sample the DEM at the river centreline, add a
  scenario rise (+0.5 m, +1 m, +2 m — informed by typical Ngong flood reports and HAND bands),
  and interpolate the water surface across the floodplain. This produces a simple
  "where would water reach" surface for each scenario.
* Interpolate facility/service demand if needed later; IDW is sufficient — Kriging is
  optional and only worth it if point data quality justifies it.

**Outputs:** interpolated surfaces (`idw_*.tif`), scenario inundation rasters for each water
level, maps of depth zones per scenario.

## 4.5 Environmental / hydrological modelling

Keep it honest and achievable with the data we have:

* **HAND-based flood hazard model** — the core product. Combine flood class, flow
  accumulation and wetness into a continuous hazard raster `hazard_30m.tif` (e.g.
  weighted sum, weights documented).
* **Scenario inundation** — for each water-level rise, cells below that level near the river
  are "inundated"; count buildings and population-proxies inside.
* **Simple hydrological metrics** per reach and per village: drainage density, share of
  upstream area that is built-up (impervious runoff proxy — WorldCover + S2 indices),
  mean HAND, mean slope.
* If time allows, a lightweight **curve-number-style runoff proxy**: impervious fraction ×
  rainfall scenario → relative runoff per village. Rainfall totals can be a documented
  assumption (e.g. typical long-rains totals for Nairobi), not downloaded data.

**Outputs:** hazard raster, scenario maps, per-village/per-reach hydrology table
(`hydro_metrics.gpkg` or CSV), short methods note.

## 4.6 Milestone 5 deliverables checklist

* Spatial analysis outputs: buffer/overlay layers, classified and index rasters, terrain
  suite, interpolation surfaces, hazard raster — maps in `outputs/maps/M5_*.png`.
* Analytical interpretation report: `docs/reports/M5_Analysis_Report.md` (+ PDF/DOCX via the
  existing `reporting.py` pipeline) explaining *what the maps show* in plain language — which
  villages and reaches dominate exposure, which facilities are in the deepest bands.
* Derived spatial indicators: per-building `risk_inputs` table (HAND class, slope class,
  distance to river, built-up %, drainage metrics) ready for Milestone 6 scoring.

# 5. Milestone 6 — Spatial Decision System & Network Intelligence (Weeks 13–14)

Goal: turn the analysis into decisions — a system someone can open and ask "where do we act
first?"

## 5.1 Network analysis (routing, allocation, accessibility)

The road network is already a graph (edges + nodes, road classes, surfaces). Use it for:

* **Nearest-facility routing:** shortest path (on the road network, not straight-line) from
  each village centroid or building cluster to the nearest hospital/clinic and school.
* **Service allocation:** which parts of the settlement each facility actually serves given
  the road network (a simple catchment allocation, e.g. by travel distance threshold).
* **Accessibility index per village:** mean travel distance to critical services; combine
  with flood exposure → "high-risk AND hard to reach help" = priority.
* **Evacuation/access routes:** which road edges stay usable under each flood scenario
  (edges inside inundated cells get flagged `flooded = 1`); produces a "roads still open"
  layer per scenario — very demo-friendly.

Tools: implement Dijkstra on the edge/node graph (small network — 4 075 edges, so plain Python
is fine), or use `osmnx`/`igraph`/`networkx` if already acceptable.

## 5.2 Geocoding / spatial referencing

We already have coordinates everywhere; "geocoding" here means attaching human-readable
locations:

* Every building, facility and village already has a `village_id` / place name via the
  village polygons — formalise this as a **gazetteer**: point → settlement name lookup.
* Address-style references for the report: e.g. "School X, Mombasa village, 120 m from river,
  HAND class 2".
* Keep a small `gazetteer` table (name, type, coordinates) exported for the web map and QGIS.

## 5.3 Spatial decision rules (index / binary / regression)

Build a **flood risk score** per building (and rolled up to village and reach):

* **Binary rules first (transparent, defensible):**
  * `inundation_risk = 1` if building centroid falls in HAND class < 3 m or scenario zone.
  * `facility_at_risk = 1` if school/clinic inside corridor or HAND < 3 m.
  * `access_blocked = 1` if all nearest road edges are flooded in a scenario.
* **Weighted index model:** combine normalised inputs — HAND class, distance to river,
  slope, built-up %, drainage metrics — into `risk_index` (0–100). Weights are chosen and
  documented (e.g. analytic hierarchy style, or simple expert weights), with a sensitivity
  check (do rankings change if weights shift ±20%?).
* **Regression (optional stretch):** if village-level exposure data or event anecdotes are
  available, fit a simple logistic/linear model of "village affected in past floods" on the
  same indicators — but only if honest data exists; otherwise document why the index model
  was chosen instead.
* Every score keeps its inputs stored, so any building's score can be explained
  ("high because: 1.2 m above river, inside 100 m zone, on a flat paved cell").

**Outputs:** `bld_risk_scores` table, `v_risk_rankings` view, rule definitions table
(`risk_rules`), model documentation.

## 5.4 Integrated GIS visualization system

Extend what exists into a decision-support interface:

* **Interactive web map** (build on `outputs/maps/mukuru_interactive_map.html` / folium):
  risk-class choropleth per building or per village, flood scenario toggle (+0.5/+1/+2 m),
  facility markers coloured by risk, popups with the score explanation, village rankings
  panel.
* **QGIS project file** (`mukuru_decision_system.qgs`) with saved styles, the clean GPKG,
  rasters and rule labels — the "open it and present it" deliverable for the defence.
* **Decision maps** (static PNGs for the report):
  * priority intervention map (villages ranked by risk × population-proxy × access),
  * facility evacuation/exposure map per scenario,
  * roads-open-under-flood map.
* **Recommendation table:** per village — suggested intervention type (drainage clearing,
  riparian buffer, early-warning point, facility relocation) tied to the dominant risk driver.

## 5.5 Milestone 6 deliverables checklist

* Complete GIS decision-support system: clean GPKG + risk tables/views + web map + QGIS
  project.
* Spatial intelligence model: documented rules/index with sensitivity check.
* Decision maps and recommendations: the maps above + recommendation table in the report.
* System demonstration: a scripted walkthrough (open map → pick scenario → show priority
  villages → explain one building's score) for the oral defence.

# 6. Suggested file/script layout

| Script | Milestone | Purpose |
|---|---|---|
| `src/m5_buffers_overlay.py` | M5 | multi-distance buffers, overlay queries, exposure tables |
| `src/m5_raster_analysis.py` | M5 | HAND classes, map algebra indices, index classification |
| `src/m5_terrain.py` | M5 | slope/aspect/curvature/flow accumulation/TWI |
| `src/m5_interpolation_model.py` | M5 | IDW surfaces, scenario inundation, hazard raster |
| `src/m5_docs.py` | M5 | M5 maps + analysis report (same pattern as `m4_docs.py`) |
| `src/m6_network.py` | M6 | routing, service allocation, flooded-road flags |
| `src/m6_decision_model.py` | M6 | gazetteer, binary rules, risk index, rankings |
| `src/m6_viz.py` | M6 | interactive map, QGIS project, decision maps |
| `src/m6_docs.py` | M6 | final report + demonstration notes |

All scripts read from `mukuru_clean.gpkg` and write new outputs — nothing in M1–4 is
discarded, matching the pattern already used (`--offline` rebuilds stay possible).

# 7. Risks and honest limitations

* **No measured water levels.** Scenario inundation is a modelled proxy. The report must say
  this clearly and use conservative, documented assumptions.
* **No building heights.** Exposure uses footprints and counts, not people — population is
  proxied by building count/roof area unless a density source is added.
* **DEM uncertainty (~5 m).** HAND bands are wide; the model should not pretend to
  metre-level precision.
* **Temporal mismatch.** Layers come from 2000–2026; informal settlement changes fast —
  recommend a short statement on currency in the final report.
* **Index weights are judgement-based.** Mitigate with documented weights and a sensitivity
  check rather than claiming statistical precision.
