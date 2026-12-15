---
title: "Milestone 4 — Data Quality Assessment Report"
subtitle: "Spatial accuracy, validation, cleaning and database integrity — Mukuru flood risk system"
date: "Generated 2026-12-08"
---

# 1. Summary

This assessment follows the **ISO 19157** data quality elements. The clean database is
`data/processed/mukuru_clean.gpkg`. It contains every feature class, the domain tables, relates, SQL views, QA tables
and four raster coverages.

| ISO 19157 element | measure | result |
|---|---|---|
| Logical consistency (topology) | error-severity rules failing | 3 before → **0** after cleaning |
| Logical consistency (relations) | orphan foreign keys | **0** across 8 relates |
| Positional accuracy (georeferencing) | check-point RMSE | 5.05 m |
| Positional accuracy (OSM vs S2) | best-correlation offset | ΔE -4 m, ΔN +8 m (< 1 S2 pixel) |
| Vertical accuracy (DEM vs DEM) | RMSE / NMAD / LE90 | 5.04 / 3.16 / 7.19 m |
| Thematic accuracy (WorldCover vs OSM) | overall accuracy, κ | 94.9%, κ = 0.54 |
| Completeness (OSM buildings) | WorldCover built-up cells with ≥ 1 OSM building | 68.1% |
| Temporal quality | source epochs | SRTM 2000, Copernicus DEM 2011–15, WorldCover 2021, S2 2025, OSM 2026 |

# 2. Logical consistency: topology before and after cleaning

| rule_id | rule | severity | violations_before | status_before | violations_after | status_after |
|---|---|---|---|---|---|---|
| T01 | Buildings must be valid polygons | error | 0 | PASS | 0 | PASS |
| T02 | Buildings must not overlap (> 1 m²) | error | 106 | FAIL | 0 | PASS |
| T03 | Buildings must not intersect the river centreline | error | 0 | PASS | 0 | PASS |
| T04 | Buildings must lie inside the AOI | error | 0 | PASS | 0 | PASS |
| T05 | Buildings must be larger than 4 m² (no slivers) | warning | 490 | WARN | 410 | WARN |
| T06 | Villages must not overlap | error | 7 | FAIL | 0 | PASS |
| T07 | Land-use polygons must not overlap (> 10 m²) | warning | 26 | WARN | 26 | WARN |
| T08 | River parts must form one connected network (gaps > 1 m) | error | 0 | PASS | 0 | PASS |
| T09 | River reaches must not self-intersect | error | 0 | PASS | 0 | PASS |
| T10 | Streams must connect to the river (≤ 5 m) | warning | 0 | PASS | 0 | PASS |
| T11 | Road network should not have dangles (dead ends) | warning | 1,049 | WARN | 1,049 | WARN |
| T12 | Road edges must not be duplicated | error | 0 | PASS | 0 | PASS |
| T13 | Road edges should connect to the main network | warning | 108 | WARN | 107 | WARN |
| T14 | Facilities must not be duplicated | error | 3 | FAIL | 0 | PASS |
| T15 | Critical facilities should fall inside a building | warning | 77 | WARN | 15 | WARN |

![Cleaning example](../../outputs/maps/M4_cleaning_before_after.png)

The remaining *warnings* are accepted and documented, not errors:
* **T05:** footprints of 2–4 m² (kiosks, latrines) are kept and flagged `qa_small`.
* **T07:** land-use overlaps are legitimate in OSM (e.g. a construction site inside a residential zone) and are flagged `qa_overlap`.
* **T11/T13:** dead ends and isolated road fragments are real alleys and road pieces cut off by the AOI clip.
* **T15:** critical facilities mapped as points next to the building. These are linked through `bldg_link = 'nearest ≤ 10 m'` and keep their original geometry.

# 3. Validation and cleaning log

| step | layer | action | features | detail |
|---|---|---|---|---|
| 1 | bld_buildings | make_valid() on invalid polygons | 0 |  |
| 2 | bld_buildings | delete exact duplicate geometries | 2 |  |
| 3 | bld_buildings | delete near-duplicate (overlap > 50 % of smaller footprint) | 85 |  |
| 4 | bld_buildings | trim partial overlap from the smaller footprint (difference) | 19 |  |
| 5 | bld_buildings | delete slivers < 2 m² (digitising noise) | 76 |  |
| 6 | bld_buildings | flag 2-4 m² footprints (qa_small = 1), kept: kiosks/latrines are real | 410 |  |
| 7 | bld_buildings | levels outside 1-30 set to NULL | 1 |  |
| 8 | bld_buildings | duplicate osm_id check | 0 | multipolygon parts share an osm_id; bldg_id stays the PK |
| 9 | adm_villages | resolve overlaps: larger village minus smaller (difference) | 7 |  |
| 10 | lu_landuse | flag overlapping land-use polygons (qa_overlap = 1) | 47 |  |
| 11 | hyd_river_segments | split multi-part river into typed segments | 4 |  |
| 12 | trn_road_edges | snap undershoot dangles within 2 m to the nearest edge | 1 | 1 within 1 m, 1 within 2 m |
| 13 | trn_road_edges | trim dangling overshoot edges < 2 m | 8 |  |
| 14 | trn_road_edges | normalise surface to domain paved / unpaved / unknown | 642 |  |
| 15 | fac_facilities | delete duplicate facility points (same amenity within 1 m) | 3 |  |
| 16 | fac_facilities | trim / collapse whitespace in names, empty -> NULL | 407 |  |
| 17 | fac_facilities | link facility to nearest building ≤ 10 m when not inside one (bldg_link) | 125 | attribute relate only, geometry unchanged |
| 18 | bld_buildings | attribute join M3 raster values on bldg_id (1:1) | 37,690 | elev_cop_m, har_m, slope_deg, ndvi, wc_class |

Feature counts:

| feature_class | before | after |
|---|---|---|
| bld_buildings | 37,853 | 37,690 |
| adm_villages | 21 | 21 |
| fac_facilities | 414 | 411 |
| trn_road_edges | 4,081 | 4,075 |
| trn_nodes | 3,561 | 3,555 |

Cleaning principles:
* No geometry is moved except to resolve a rule violation.
* Overlaps are resolved by deterministic rules (smaller footprint loses; a smaller village keeps the shared area).
* Primary keys (`bldg_id`, `fac_id`, ...) are kept stable, so M2/M3 tables still join 1:1.
* Every action is written to `qa_cleaning_log` inside the database.

# 4. Positional accuracy

**Georeferencing.** See the Transformation Report §2. The 2nd-order polynomial reaches a check-point RMSE close to the
simulated digitising noise. The 3rd-order model over-fits.

**OSM vs Sentinel-2.** OSM footprints were rasterised at 2 m and shifted in 2 m steps (±20 m). Each shifted copy was
aggregated to the 10 m S2 grid and correlated with NDBI. The best agreement is at **ΔE -4 m, ΔN +8 m**
(r = 0.352 vs 0.320 unshifted). The relative offset is below one Sentinel-2 pixel and within the
Sentinel-2 geolocation tolerance, so **no shift is applied**. The correlation is weak because informal roofs (iron sheet,
mixed materials) have very variable spectra.

**Vertical (DEM vs DEM).** There is no ground survey, so Copernicus GLO-30 and SRTM are compared with each other. The
statistics describe their *relative* agreement: if the errors are independent,
\( \sigma_{diff}^2 = \sigma_1^2 + \sigma_2^2 \).

| stratum | n | mean | sd | rmse | nmad | le90 |
|---|---|---|---|---|---|---|
| all cells | 20,944 | 2.44 | 4.41 | 5.04 | 3.16 | 7.19 |
| built-up ≥ 2/3 (WorldCover) | 16,752 | 2.56 | 3.74 | 4.53 | 3.05 | 7.04 |
| non-built ≥ 2/3 (WorldCover) | 3,591 | 2.05 | 6.70 | 7.01 | 3.64 | 8.45 |

**Hydrological consistency.** The river must flow downhill, so every rise along the OSM centreline is an error in the
DEM, the centreline or both:

| dem | samples | uphill_steps_pct | max_rise_m | drop_total_m |
|---|---|---|---|---|
| Copernicus GLO-30 | 613 | 9.48 | 3.16 | 24.86 |
| SRTM (Terrain Tiles) | 613 | 13.24 | 20.34 | 28.13 |

Copernicus is clearly more consistent (fewer and much smaller uphill steps). It is therefore the **primary DEM for
Milestones 5–6**, and SRTM is kept as a check.

![Accuracy](../../outputs/maps/M4_accuracy_assessment.png)

# 5. Thematic accuracy and completeness

Reference pixels (10 m) come from OSM. *Built* means at least 50% of the pixel is covered by an OSM footprint. *Non-built*
means the pixel has no footprint and lies inside an OSM grass or meadow polygon. The test is WorldCover class 50.

| | WC built-up | WC other | producer's accuracy |
|---|---|---|---|
| OSM built | 47,012 | 592 | 98.8% |
| OSM non-built | 2,008 | 1,705 | 45.9% |
| user's accuracy | 95.9% | 74.2% | **OA 94.9%, κ 0.54** |

WorldCover detects built-up land very reliably but over-predicts it on small grass patches between buildings (mixed
pixels). So WorldCover built-up is suitable as a density covariate, but not for mapping individual open spaces.

**Completeness.** 11,413 of 16,752 WorldCover built-up 30 m cells (68.1%) contain at least
one OSM building. The rest are mostly industrial yards, roads and rail land. OSM building coverage of the settlements
is high, but attribute completeness is low:

| feature_class | field | features | populated | populated_pct | informative_pct |
|---|---|---|---|---|---|
| bld_buildings | osm_id | 37,690 | 37,690 | 100.0 | 100.0 |
| bld_buildings | bldg_type | 37,690 | 37,690 | 100.0 | 1.7 |
| bld_buildings | levels | 37,690 | 159 | 0.4 | 0.4 |
| bld_buildings | village_id | 37,690 | 13,703 | 36.4 | 36.4 |
| bld_buildings | landuse_id | 37,690 | 15,135 | 40.2 | 40.2 |
| bld_buildings | har_m | 37,690 | 37,690 | 100.0 | 100.0 |
| trn_road_edges | osm_id | 4,075 | 4,075 | 100.0 | 100.0 |
| trn_road_edges | name | 4,075 | 796 | 19.5 | 19.5 |
| trn_road_edges | road_class | 4,075 | 4,075 | 100.0 | 100.0 |
| trn_road_edges | surface | 4,075 | 642 | 15.8 | 15.8 |
| fac_facilities | osm_id | 411 | 411 | 100.0 | 100.0 |
| fac_facilities | name | 411 | 407 | 99.0 | 99.0 |
| fac_facilities | amenity | 411 | 411 | 100.0 | 100.0 |
| fac_facilities | village_id | 411 | 212 | 51.6 | 51.6 |
| fac_facilities | bldg_id | 411 | 388 | 94.4 | 94.4 |
| adm_villages | name | 21 | 21 | 100.0 | 100.0 |
| lu_landuse | name | 94 | 44 | 46.8 | 46.8 |
| lu_landuse | lu_class | 94 | 94 | 100.0 | 100.0 |

Only 0.4% of buildings have `levels`, and 98% are tagged just `building=yes`. Building height and use therefore cannot
come from OSM. Milestone 5 must use proxies (footprint area, DSM, WorldCover).

# 6. Attribute database design: joins and relates

**Joins** (attributes of one table copied onto another by a key):

| target | join table | key | type |
|---|---|---|---|
| bld_buildings | dom_building_type | bldg_type = code | attribute join (lookup) |
| trn_road_edges | dom_road_class | road_class = code | attribute join (lookup) |
| fac_facilities | dom_amenity | amenity = code | attribute join (lookup) |
| bld_buildings | M3 bld_buildings_raster_attrs | bldg_id | attribute join (1:1, raster values) |
| adm_villages | v_village_exposure | village_id | attribute join (1:1 summary) |
| bld_buildings | adm_villages | representative point within polygon | spatial join (M:1) |
| bld_buildings | hyd_river_reaches | nearest reach | spatial join (nearest) |

**Relates** (1:M, the data stay in separate tables). They are stored with the **GeoPackage Related Tables Extension
(OGC 18-000)**: one mapping table per relationship, registered in `gpkgext_relations`, so QGIS/GDAL show them as
relations. Referential integrity was tested with an anti-join for orphan foreign keys:

| relate | origin | destination | cardinality | linked_rows | fk_null | orphan_fk | status |
|---|---|---|---|---|---|---|---|
| rel_village_buildings | adm_villages.village_id | bld_buildings.village_id | 1:M | 13,703 | 23,987 | 0 | PASS |
| rel_village_facilities | adm_villages.village_id | fac_facilities.village_id | 1:M | 212 | 199 | 0 | PASS |
| rel_reach_buildings | hyd_river_reaches.reach_id | bld_buildings.reach_id | 1:M | 37,690 | 0 | 0 | PASS |
| rel_landuse_buildings | lu_landuse.landuse_id | bld_buildings.landuse_id | 1:M | 15,135 | 22,555 | 0 | PASS |
| rel_building_facilities | bld_buildings.bldg_id | fac_facilities.bldg_id | 1:M | 388 | 23 | 0 | PASS |
| rel_edge_buildings | trn_road_edges.edge_id | bld_buildings.nearest_edge_id | 1:M | 37,690 | 0 | 0 | PASS |
| rel_node_edges_from | trn_nodes.node_id | trn_road_edges.from_node | 1:M | 4,075 | 0 | 0 | PASS |
| rel_node_edges_to | trn_nodes.node_id | trn_road_edges.to_node | 1:M | 4,075 | 0 | 0 | PASS |

`fk_null` are features that legitimately have no parent, e.g. buildings outside any named village (the villages cover
only part of the AOI).

**SQL views** (saved in the GeoPackage, always up to date):

| view | purpose |
|---|---|
| `v_village_exposure` | buildings, corridor and low-lying counts per village |
| `v_reach_exposure` | exposure per 100 m river reach |
| `v_critical_facilities_at_risk` | schools/clinics within 300 m or < 3 m above river |
| `v_buildings_described` | buildings with domain labels, land use and village names |

Example query result, `v_village_exposure` (top 10 by low-lying buildings):

| village_id | name | area_ha | n_buildings | n_in_corridor | n_low_lying | mean_har_m | roof_area_m2 |
|---|---|---|---|---|---|---|---|
| 11 | Mombasa | 5.36 | 682 | 675 | 679 | 0.28 | 32,780.00 |
| 13 | Riverside | 3.84 | 568 | 568 | 482 | 1.44 | 25,400.00 |
| 20 | Kariobangi | 1.63 | 251 | 247 | 235 | 1.34 | 11,037.00 |
| 6 | Kingstone | 9.43 | 971 | 957 | 193 | 3.94 | 42,072.00 |
| 18 | Wesnya | 9.15 | 1,092 | 1,092 | 134 | 5.36 | 54,963.00 |
| 5 | Jamaica | 6.09 | 849 | 849 | 114 | 5.87 | 38,759.00 |
| 14 | Sinai | 5.33 | 743 | 743 | 65 | 6.05 | 29,998.00 |
| 15 | Sisal | 25.66 | 1,540 | 973 | 26 | 9.02 | 80,338.00 |
| 1 | Diamond | 12.66 | 849 | 323 | 0 | 8.82 | 58,621.00 |
| 4 | Gateway | 13.97 | 985 | 0 | 0 | 8.49 | 65,394.00 |

`v_critical_facilities_at_risk` returns **89** schools, hospitals and clinics.

# 7. Clean database contents

| group | content |
|---|---|
| Feature classes | `adm_aoi`, `adm_villages`, `lu_landuse`, `hyd_river`, `hyd_river_segments`, `hyd_river_reaches`, `hyd_streams`, `hyd_river_corridor`, `hyd_crossings`, `bld_buildings`, `fac_facilities`, `trn_road_edges`, `trn_nodes`, `topo_errors` |
| Domains | `dom_building_type`, `dom_road_class`, `dom_amenity`, `dom_landuse`, `dom_waterway`, `dom_surface` |
| Relates | `rel_village_buildings`, `rel_village_facilities`, `rel_reach_buildings`, `rel_landuse_buildings`, `rel_building_facilities`, `rel_edge_buildings`, `rel_node_edges_from`, `rel_node_edges_to` + `gpkgext_relations` |
| Views | `v_village_exposure`, `v_reach_exposure`, `v_critical_facilities_at_risk`, `v_buildings_described` |
| QA tables | `qa_cleaning_log`, `qa_topology_before_after`, `qa_feature_counts`, `qa_attribute_completeness`, `qa_fk_integrity`, `topo_rules`, `meta_joins`, `meta_relates` |
| Raster coverages | `rst_cop_dem_30m`, `rst_height_above_river_30m`, `rst_worldcover_10m`, `rst_s2_ndvi_10m` |

# 8. Residual issues and fitness for use

* Both DEMs are surface models with metre-level relative disagreement. Flood depth estimates therefore carry metre-level
  uncertainty, and HAND-based classes should use wide bands (e.g. < 3 m, 3–6 m).
* There is no independent ground truth (GNSS survey) for absolute accuracy. A field GNSS campaign of 20–30 points
  would close this gap.
* OSM attribute completeness is low (building use and levels), while footprint completeness is high.
* Epochs differ (2000–2026), and informal housing changes quickly. Sentinel-2 2025 is closest to OSM 2026.
* The data are **fit for** settlement-scale exposure mapping (buildings, villages, 100 m reaches). They are **not fit
  for** parcel-level flood depth or engineering design.
