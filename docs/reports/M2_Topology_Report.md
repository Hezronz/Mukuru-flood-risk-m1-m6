---
title: "Milestone 2 — Topology Rules Report"
subtitle: "Mukuru Flood Risk Geodatabase"
date: "Generated 2026-12-08"
---

Topology rules were evaluated with shapely/GEOS predicates in EPSG:32737. Each violation is written as a point to the `topo_errors` feature class (rule, feature class, feature id, detail), so it can be inspected and fixed in QGIS. *error* = must be fixed before analysis; *warning* = acceptable or needs review.

# 1. Rule results

| rule_id | rule | feature_class | severity | features_checked | violations | status |
|---|---|---|---|---|---|---|
| T01 | Buildings must be valid polygons | bld_buildings | error | 37,853 | 0 | PASS |
| T02 | Buildings must not overlap (> 1 m²) | bld_buildings | error | 37,853 | 106 | FAIL |
| T03 | Buildings must not intersect the river centreline | bld_buildings | error | 37,853 | 0 | PASS |
| T04 | Buildings must lie inside the AOI | bld_buildings | error | 37,853 | 0 | PASS |
| T05 | Buildings must be larger than 4 m² (no slivers) | bld_buildings | warning | 37,853 | 490 | WARN |
| T06 | Villages must not overlap | adm_villages | error | 21 | 7 | FAIL |
| T07 | Land-use polygons must not overlap (> 10 m²) | lu_landuse | warning | 94 | 26 | WARN |
| T08 | River parts must form one connected network (gaps > 1 m) | hyd_river | error | 4 | 0 | PASS |
| T09 | River reaches must not self-intersect | hyd_river_reaches | error | 62 | 0 | PASS |
| T10 | Streams must connect to the river (≤ 5 m) | hyd_streams | warning | 2 | 0 | PASS |
| T11 | Road network should not have dangles (dead ends) | trn_nodes | warning | 3,561 | 1,049 | WARN |
| T12 | Road edges must not be duplicated | trn_road_edges | error | 4,081 | 0 | PASS |
| T13 | Road edges should connect to the main network | trn_road_edges | warning | 4,081 | 108 | WARN |
| T14 | Facilities must not be duplicated | fac_facilities | error | 414 | 3 | FAIL |
| T15 | Critical facilities should fall inside a building | fac_facilities | warning | 222 | 77 | WARN |

![Topology errors](../../outputs/maps/M2_topology_errors.png)


# 2. Road network topology

| metric | value |
|---|---|
| Edges (noded at every junction) | 4,081 |
| Nodes | 3,561 |
| Junction nodes (degree ≥ 3) | 2,022 |
| Pseudo nodes (degree 2) | 310 |
| Dangles (degree 1) | 1,229 |
| Connected components | 50 |
| Nodes in largest component | 3,408 (95.7%) |
| Total network length | 309.6 km |

# 3. Spatial relationships (DE-9IM)

Counts of features satisfying each topological predicate. Patterns follow the Dimensionally Extended 9-Intersection Model (interior, boundary, exterior).

| relationship | predicate | count | de9im_pattern |
|---|---|---|---|
| Building → Village | within | 13,433 | T*F**F*** |
| Building → Village | overlaps boundary | 452 | T*T****** |
| Building → Village | disjoint | 23,968 | FF*FF**** |
| Building → River corridor | within | 14,539 | T*F**F*** |
| Building → River corridor | overlaps boundary | 365 | T*T****** |
| Building → River corridor | disjoint | 22,949 | FF*FF**** |
| Building → River line | intersects (crosses) | 0 | T******** |
| Village → River line | crossed by river | 1 | T*T****** |
| Village → River line | touches river | 0 | FT*******, F**T*****, F***T**** |
| Village → River corridor | intersects | 14 | T******** |
| Road edge → River line | crosses | 7 | 0******** |
| Road edge → River line | touches (ends on river) | 0 | FT*******, F**T*****, F***T**** |
| Facility → Building | within | 265 | T*F**F*** |
| Facility → River corridor | within | 159 | T*F**F*** |
| Village ↔ Village | touches (shared boundary) | 0 | F***1**** |

# 4. Interpretation

* **T02 building overlaps** come mainly from OSM mapping of adjoining shacks and duplicated imports; they inflate footprint area and exposure counts and are resolved in Milestone 4 (cleaning).
* **T03 buildings crossing the river centreline** are physically real encroachments on the riverbed *or* positional error in the river line; they are the highest-exposure structures and are flagged for field verification.
* **T11/T13 dangles and disconnected edges** are expected in an informal settlement (dead-end alleys, unmapped links). They matter for evacuation routing in later milestones.
* **T15** critical facilities mapped as points next to (not inside) a footprint are linked by nearest-building search in Milestone 4.
