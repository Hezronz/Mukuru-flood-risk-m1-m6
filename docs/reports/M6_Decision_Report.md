---
title: "Milestone 6 — Spatial Decision System & Network Intelligence Report"
subtitle: "Complete GIS decision-support system — Mukuru flood risk"
date: "Generated 2026-12-15"
---

# 1. Summary

Milestone 6 converts the Milestone-5 analysis into a decision-support system stored in
`data/processed/mukuru_decision_system.gpkg`. It contains scored buildings, ranked villages with
recommendations, flooded-road flags under three flood scenarios, a gazetteer (place-name lookup),
the rule definitions, model weights, a sensitivity check and SQL views. A web map
(`outputs/maps/mukuru_decision_map.html`) and a QGIS project (`mukuru_decision_system.qgs`)
complete the demonstrable system.

# 2. Network intelligence

The road network (4 075 edges, 3 555 nodes) was analysed as a graph with real edge lengths.
Distances are **network distances along roads**, not straight lines.

| n_edges | n_nodes | n_components | pct_edges_flooded_1m | pct_edges_flooded_2m |
|---|---|---|---|---|
| 4,075 | 3,555 | 50 | 1.62 | 3.02 |

1.6% of road segments fall inside the +1 m scenario and
3.0% inside +2 m — these are flagged per edge
(`flooded_p05m/p10m/p20m`) so planners can see which routes remain open in each scenario.

**Accessibility.** Each village was linked to its nearest school and nearest health facility by
road distance (21 villages). Median distance to nearest critical facility:
**227 m**. Facilities serving the most villages:

| amenity | name | n_villages |
|---|---|---|
| school | polystar educational centre | 2 |
| school | Mara Children's Centre | 2 |
| hospital | Proposed Health Centre | 1 |
| school | Neema Rehab Community School | 1 |
| school | Maria Goretti Nursery School | 1 |
| school | Rodrise Academy | 1 |
| school | Winster Academy | 1 |
| school | New light leaners centre | 1 |

# 3. Geocoding / spatial referencing

Every named place is in the `gazetteer` table: name, feature type, sub-label, and coordinates in
EPSG:4326 — e.g. a school can be referenced as "polystar educational centre, facility, 36.8806°E -1.3198°N". The same names label the maps
and reports, so a printed map and the database always agree.

# 4. Spatial decision rules

| rule_id | rule_name | applies_to | meaning | action |
|---|---|---|---|---|
| R1 | building_inundated_1m | bld_buildings | building inside +1 m scenario flood | evacuate / raise floor in event |
| R2 | building_inundated_2m | bld_buildings | building inside +2 m scenario flood | relocation candidate |
| R3 | facility_at_risk | fac_facilities | school/clinic/hospital exposed | protect or relocate facility |
| R4 | village_priority | adm_villages | high risk and poor access to help | priority intervention village |
| R5 | road_cut_by_flood | trn_road_edges | road segment inside +1 m scenario | flag on evacuation/access map |

# 5. Spatial intelligence model — risk index

Each of the 37,690 buildings gets a **risk index 0–100**:

| component | weight |
|---|---|
| hazard | 0.45 |
| exposure | 0.25 |
| inundation | 0.20 |
| access | 0.10 |

Component scores: hazard index and exposure index come from Milestone 5 rasters sampled at the
building; inundation score = deepest scenario depth (0–2 m → 0–100); access score = road-network
distance to the nearest critical facility (farther = riskier). Buildings are classed
low / moderate / high / very high at 30 / 55 / 75.

| risk class | buildings |
|---|---|
| low | 13,906 |
| moderate | 19,029 |
| high | 3,186 |
| very high | 1,569 |

**1,569 buildings (4.2%) score ≥ 75** and **2,972 (7.9%)
are inside the +1 m inundation scenario**.

**Sensitivity check.** Village rankings were recomputed 200 times with all weights randomly
perturbed ±20 %. Mean Spearman ρ = **0.995** (worst 0.979)
— the ranking is stable, so the index is not an artefact of one weight choice.

# 6. Village rankings and recommendations

| rank | village | mean risk | % inundated @+1 m | access score | crit. facilities at risk | recommendation |
|---|---|---|---|---|---|---|
| 1 | Mombasa | 67.9 | 89.9 | 92.0 | 3 | High hazard: targeted drainage and household preparedness; Large inundated share at +1 m — review relocation/vertical solutions; Critical facilities exposed — protect or relocate |
| 2 | Kariobangi | 59.3 | 43.8 | 82.9 | 0 | Large inundated share at +1 m — review relocation/vertical solutions |
| 3 | Riverside | 56.6 | 35.4 | 97.2 | 2 | Large inundated share at +1 m — review relocation/vertical solutions; Critical facilities exposed — protect or relocate |
| 4 | Kingstone | 43.1 | 3.8 | 97.4 | 2 | Critical facilities exposed — protect or relocate |
| 5 | Wesnya | 42.3 | 1.4 | 88.3 | 0 | Monitor — risk below intervention threshold |
| 6 | Jamaica | 39.8 | 2.2 | 96.0 | 0 | Monitor — risk below intervention threshold |
| 7 | Sinai | 38.4 | 1.7 | 97.6 | 0 | Monitor — risk below intervention threshold |
| 8 | Diamond | 33.9 | 0.0 | 96.6 | 0 | Monitor — risk below intervention threshold |

Full table: `v_priority_villages` view in the decision geodatabase.

![Priority map](../../outputs/maps/M6_priority_villages.png)

![Roads under scenarios](../../outputs/maps/M6_roads_flooded.png)

![Risk model](../../outputs/maps/M6_risk_model.png)

# 7. Decision maps and system demonstration

* **Web map** `outputs/maps/mukuru_decision_map.html`: village risk shading, high-risk buildings,
  critical facilities coloured by inundation status, flooded roads, and a +1 m inundation overlay.
* **QGIS project** `mukuru_decision_system.qgs`: opens the decision GeoPackage layers directly.
* **Demonstration script**: (1) open the web map → show Mombasa village ranked #1 with 90% of
  buildings inundated at +1 m; (2) toggle facility layer → 3 critical facilities red; (3) open
  `v_high_risk_buildings` → pick any building and read its score components; (4) show
  `M6_roads_flooded.png` → which routes stay open at +2 m.

# 8. Honest limitations

* Inundation is a HAND-based proxy, not a hydraulic model; depths are indicative only.
* Risk weights are expert-chosen (stability tested, not statistically fitted — no event outcome data).
* Access distances assume the OSM road network is complete and passable when dry.
* Population exposure is proxied by building counts; no population data was available.
