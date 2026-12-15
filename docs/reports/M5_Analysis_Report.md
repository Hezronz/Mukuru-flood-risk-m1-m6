---
title: "Milestone 5 — Spatial Analysis & Modeling Report"
subtitle: "Buffering, overlay, raster algebra, terrain analysis, interpolation and hydrological modelling — Mukuru flood risk system"
date: "Generated 2026-12-15"
---

# 1. Summary

Milestone 5 turns the clean database of Milestone 4 into analysis. It produces **8 new
raster products**, a set of **nested flood-zone buffers** with exposure counts, terrain surfaces (aspect,
curvature, flow accumulation, wetness), **water-level scenario inundation maps** (+0.5 / +1 / +2 m), a weighted
hazard index, and a per-building table of risk inputs (`bld_risk_inputs`, 37,690 buildings) ready for
Milestone 6 decision rules.

| output | where |
|---|---|
| Analysis geodatabase | `data/processed/mukuru_analysis.gpkg` |
| Flood zones 50/100/300/500 m | layer `flood_zones` |
| Building risk inputs | layer `bld_risk_inputs` |
| Village & reach hydrology metrics | layers `adm_villages_metrics`, `hyd_reach_metrics` |
| New rasters | `data/processed/rasters/m5_*.tif`, `cop_aspect_*`, `cop_curv_*`, `flow_*`, `inund_scen_*` |

# 2. Buffering, overlay and spatial queries

Five concentric zones were built around the Ngong River centreline. Buildings and critical facilities were
overlaid onto the zones by their distance-to-river attribute; villages were overlaid by polygon intersection.

| zone_label | area_km2 | n_buildings | roof_area_m2 | n_low_lying | n_critical_facilities |
|---|---|---|---|---|---|
| 0–50 m | 0.64 | 2,323.00 | 106,716.00 | 1,646.00 | 9.00 |
| 50–100 m | 0.64 | 3,302.00 | 181,804.00 | 1,420.00 | 22.00 |
| 100–300 m | 2.61 | 9,005.00 | 686,905.00 | 2,283.00 | 56.00 |
| 300–500 m | 2.79 | 4,894.00 | 697,653.00 | 174.00 | 27.00 |

Reading: **2,323 buildings (6%) sit within 50 m of the river** and 5,625 within 100 m.
The 100–300 m band holds the most buildings (9,005) because the settlements spread
along the floodplain. 1,646 of the closest buildings are also below 3 m HAND —
the class the M4 report flags as most exposed.

Villages with the largest share of their area inside the 100–300 m zone:

| village | share_pct |
|---|---|
| Kariobangi | 96.80 |
| Mmm Compound | 95.80 |
| Unbilt | 91.70 |
| Mombasa | 88.00 |
| Uchumi | 59.70 |
| Wesnya | 55.50 |
| Kingstone | 48.20 |
| Diamond | 43.40 |
| Sinai | 41.20 |
| Jamaica | 40.30 |

# 3. Raster map algebra and classification

All products share the 30 m analysis grid (EPSG:32737) so they combine cell-by-cell.

| product | formula / rule | file |
|---|---|---|
| Flood class | HAND bands: 1 = <3 m, 2 = 3–6 m, 3 = 6–15 m, 4 = >15 m | `m5_flood_class_30m.tif` |
| Built-up pressure | WorldCover built-up share × (1 − NDVI) | `m5_builtup_pressure_30m.tif` |
| Standing water | MNDWI > 0 and NDVI < 0.3 at 10 m, fraction per 30 m cell | `m5_standing_water_10m.tif`, `m5_wet_fraction_30m.tif` |
| Land-cover groups | dominant WorldCover class per cell → vegetation/cropland/bare/built/water | `m5_landcover_group_30m.tif` |
| Exposure index | 0.40·HAND + 0.25·river proximity + 0.15·flatness + 0.20·built-up pressure (0–100) | `m5_exposure_index_30m.tif` |

HAND flood classes across the 37,690 buildings: class 1: 4,551, class 2: 4,774, class 3: 17,325, class 4: 10,049. The wide bands (3 m / 6 m / 15 m) follow the Milestone 4
accuracy finding that the DEM carries metre-level uncertainty — narrow classes would pretend to false precision.

![Flood zones and exposure](../../outputs/maps/M5_flood_zones_exposure.png)

![Hazard and terrain](../../outputs/maps/M5_hazard_terrain.png)

![Land cover and wetness](../../outputs/maps/M5_landcover_wetness.png)

# 4. Terrain analysis

Derived from the Copernicus DEM (chosen as primary in M4) on the same 30 m grid:

| surface | meaning | file |
|---|---|---|
| Slope | degrees, recomputed for consistency | `cop_slope_deg_30m.tif` |
| Aspect | downslope direction, 0° = N, 90° = E | `cop_aspect_deg_30m.tif` |
| Profile curvature | convex/concave along the slope (flow acceleration) | `cop_curv_profile_30m.tif` |
| Plan curvature | convergence/divergence of flow across the slope | `cop_curv_plan_30m.tif` |
| Flow direction | D8 steepest-descent code (0–7) | `flow_dir_d8_30m.tif` |
| Flow accumulation | upstream contributing area (log₁₀ of m²) | `flow_accum_30m.tif` |
| Wetness index | ln(upslope area / tan slope), TWI-like | `m5_twi_30m.tif` |

**Validation.** The mean log contributing area on the mapped river cells is **8.24** versus
**7.57** for the whole AOI — the drainage model concentrates flow along the Ngong River as it
should, which supports using it for the hazard index.

# 5. Spatial interpolation and hydrological modelling

**Water-level scenarios.** There is no river gauge in the AOI, so water levels are *modelled*, not measured.
For each assumed rise h ∈ {0.5, 1.0, 2.0} m, inundation depth = max(0, h − HAND): any cell closer to the
river surface than h is flooded to depth h − HAND. This is deliberately conservative and simple; the report
flags it as a proxy.

| scenario | buildings with depth > 0 |
|---|---|
| +0.5 m | 1,964 |
| +1.0 m | 2,972 (8%) |
| +2.0 m | 4,376 (12%) |

![Scenario inundation](../../outputs/maps/M5_scenario_inundation.png)

**Hazard index** (0–100) = 0.35·HAND score + 0.25·flow accumulation + 0.20·wetness + 0.20·wet fraction.
Weights are documented in `model_weights` and were chosen to favour the two strongest physical drivers
(height above river, convergence of upslope flow). A sensitivity check is part of Milestone 6.

**Hydrological metrics** were computed per village and per 100 m river reach (`adm_villages_metrics`,
`hyd_reach_metrics`): mean slope, mean wetness, mean hazard, mean built-up share, and — for each reach —
the upstream contributing area at its midpoint, a proxy for how much catchment drains to that point.

Villages ranking highest on the hazard index:

| village | mean_hazard | mean_twi | mean_builtup_pct | mean_slope_deg |
|---|---|---|---|---|
| Kariobangi | 64.90 | 12.49 | 100.00 | 1.37 |
| Mombasa | 63.80 | 12.26 | 99.60 | 0.89 |
| Riverside | 57.90 | 11.38 | 98.10 | 1.40 |
| Kingstone | 52.90 | 11.06 | 94.70 | 1.95 |
| Wesnya | 52.00 | 11.43 | 99.50 | 2.14 |
| Jamaica | 47.20 | 10.96 | 99.90 | 2.83 |
| Sinai | 46.40 | 10.73 | 99.20 | 3.06 |
| Diamond | 44.40 | 11.67 | 98.30 | 1.43 |
| Gateway | 41.60 | 11.71 | 93.10 | 1.49 |
| Milimani | 41.60 | 11.98 | 93.30 | 1.16 |

River reaches with the largest upstream catchment (largest potential flood wave):

| reach_id | chainage_from_m | upstream_area_km2 |
|---|---|---|
| 53 | 5,200 | 0.23 |
| 46 | 4,500 | 0.10 |
| 51 | 5,000 | 0.07 |
| 29 | 2,800 | 0.05 |
| 4 | 300 | 0.05 |
| 45 | 4,400 | 0.04 |
| 6 | 500 | 0.04 |
| 39 | 3,800 | 0.04 |

# 6. Limitations carried into Milestone 6

* Scenario inundation uses HAND as a proxy for water level; real floods depend on flow, blockages and
  rain intensity that are not in the data.
* Flow accumulation is D8 on a 30 m DEM — fine for settlement-scale patterns, not for street-level
  drainage.
* All weights are expert-chosen; Milestone 6 tests whether rankings survive weight perturbation.
