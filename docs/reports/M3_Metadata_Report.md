---
title: "Milestone 3 — Metadata Report"
subtitle: "Raster data & spatial data acquisition — Mukuru / Ngong River flood risk system"
date: "Generated 2026-12-08"
---

# 1. Purpose and standard

Milestone 3 adds continuous spatial fields (elevation, multispectral imagery, land cover) to the discrete vector model of
Milestone 2 and documents every dataset with **ISO 19115-1 core metadata**, encoded as **ISO 19139 XML** (one file per
dataset in `metadata/`, plus `metadata/catalog.json` and `catalog.csv`). Every raster also carries band descriptions and
source tags inside the GeoTIFF, so metadata travels with the data into QGIS/ArcGIS.

| ISO 19115 package | elements used | value / where stored |
|---|---|---|
| Identification | Title, abstract, keywords, topic category, citation date | title / abstract / keywords |
| Extent | Geographic bounding box (WGS84) | 36.855–36.905 E, -1.33–-1.3 N |
| Reference system | CRS identifier | EPSG:32737 (projected, m); acquisition EPSG:4326 |
| Spatial representation | grid (raster) / vector, resolution | 10 m and 30 m grids; vector GPKG |
| Content | Band descriptions, units, NoData, classes | GeoTIFF band descriptions + tags |
| Data quality | Positional / thematic / completeness statements | per-dataset quality statement |
| Lineage | Source URL, processing steps | per-dataset lineage statement + acquisition_log.json |
| Distribution | Format, path | GeoTIFF (deflate), OGC GeoPackage 1.3 |
| Constraints | Licence / attribution | per source (see §4) |
| Metadata | fileIdentifier (UUIDv5), dateStamp, standard | ISO 19115-1 / ISO 19139 XML |

# 2. Dataset catalogue

| dataset | title | type | res_m | reference date | ISO XML |
|---|---|---|---|---|---|
| cop_dem_30m | Copernicus GLO-30 DSM resampled to 30 m analysis grid | grid | 30 | 2021-04-22 | metadata/cop_dem_30m.xml |
| cop_slope_deg_30m | Slope (degrees) from Copernicus DEM | grid | 30 | 2026-12-08 | metadata/cop_slope_deg_30m.xml |
| cop_hillshade_30m | Hillshade from Copernicus DEM | grid | 30 | 2026-12-08 | metadata/cop_hillshade_30m.xml |
| dem_diff_cop_minus_srtm_30m | DEM difference: Copernicus minus SRTM (Terrain Tiles) | grid | 30 | 2026-12-08 | metadata/dem_diff_cop_minus_srtm_30m.xml |
| height_above_river_30m | Height above nearest river cell (HAND-like) | grid | 30 | 2026-12-08 | metadata/height_above_river_30m.xml |
| s2_l2a_reflectance_10m | Sentinel-2 L2A surface reflectance S2A_37MBU_20250107_0_L2A | grid | 10 | 2025-01-07 | metadata/s2_l2a_reflectance_10m.xml |
| s2_scl_10m | Sentinel-2 scene classification layer | grid | 10 | 2025-01-07 | metadata/s2_scl_10m.xml |
| s2_ndvi_10m | Sentinel-2 NDVI (10 m) | grid | 10 | 2025-01-07 | metadata/s2_ndvi_10m.xml |
| s2_ndwi_10m | Sentinel-2 NDWI (10 m) | grid | 10 | 2025-01-07 | metadata/s2_ndwi_10m.xml |
| s2_mndwi_10m | Sentinel-2 MNDWI (10 m) | grid | 10 | 2025-01-07 | metadata/s2_mndwi_10m.xml |
| s2_ndbi_10m | Sentinel-2 NDBI (10 m) | grid | 10 | 2025-01-07 | metadata/s2_ndbi_10m.xml |
| s2_ndvi_30m | Mean NDVI aggregated to 30 m | grid | 30 | 2025-01-07 | metadata/s2_ndvi_30m.xml |
| worldcover_10m | ESA WorldCover 2021 v200 land cover (10 m) | grid | 10 | 2021-12-31 | metadata/worldcover_10m.xml |
| worldcover_builtup_pct_30m | WorldCover built-up share per 30 m cell | grid | 30 | 2021-12-31 | metadata/worldcover_builtup_pct_30m.xml |
| bld_buildings_raster_attrs | Buildings with raster attributes | vector |  | 2026-12-08 | metadata/bld_buildings_raster_attrs.xml |
| adm_villages_stats | Village zonal statistics | vector |  | 2026-12-08 | metadata/adm_villages_stats.xml |
| dig_water_bodies | Digitised water bodies | vector |  | 2026-12-08 | metadata/dig_water_bodies.xml |
| dig_green_space | Digitised green space | vector |  | 2026-12-08 | metadata/dig_green_space.xml |
| dig_open_land | Digitised open (non-built) land | vector |  | 2026-12-08 | metadata/dig_open_land.xml |
| dig_river_transects | River cross-section transects | vector |  | 2026-12-08 | metadata/dig_river_transects.xml |
| dig_gcp_candidates | Ground control point candidates | vector |  | 2026-12-08 | metadata/dig_gcp_candidates.xml |

# 3. Raster properties (measured from the files)

All rasters share one CRS (EPSG:32737) and two nested, pixel-aligned grids anchored at **261300 E,
9856230 N**: 10 m (561 × 336 px) for imagery/land cover and 30 m
(187 × 112 px, identical to the Milestone 1 grid) for terrain. One 30 m cell contains exactly
3 × 3 10 m cells, so aggregation is exact. AOI in UTM: 261,323–266,886 E, 9,852,891–9,856,214 N.

| dataset | bands | dtype | res_m | size_px | nodata | min | max | mean | valid_pct |
|---|---|---|---|---|---|---|---|---|---|
| cop_dem_30m.tif | 1 | float32 | 30.000 | 187×112 | -9,999.000 | 1,597.179 | 1,660.872 | 1,630.808 | 100.000 |
| dem_diff_cop_minus_srtm_30m.tif | 1 | float32 | 30.000 | 187×112 | -9,999.000 | -37.860 | 58.119 | 2.440 | 100.000 |
| cop_slope_deg_30m.tif | 1 | float32 | 30.000 | 187×112 | -9,999.000 | 0.004 | 18.876 | 2.139 | 100.000 |
| cop_hillshade_30m.tif | 1 | uint8 | 30.000 | 187×112 | 0.000 | 128.000 | 220.000 | 179.618 | 100.000 |
| height_above_river_30m.tif | 1 | float32 | 30.000 | 187×112 | -9,999.000 | -9.797 | 35.958 | 14.056 | 100.000 |
| s2_l2a_reflectance_10m.tif | 5 | float32 | 10.000 | 561×336 | -9,999.000 | 0.006 | 1.546 | 0.096 | 100.000 |
| s2_scl_10m.tif | 1 | uint8 | 10.000 | 561×336 | 0.000 | 2.000 | 7.000 | 4.845 | 100.000 |
| s2_ndvi_10m.tif | 1 | float32 | 10.000 | 561×336 | -9,999.000 | -0.167 | 0.884 | 0.227 | 100.000 |
| s2_ndwi_10m.tif | 1 | float32 | 10.000 | 561×336 | -9,999.000 | -0.815 | 0.384 | -0.281 | 100.000 |
| s2_mndwi_10m.tif | 1 | float32 | 10.000 | 561×336 | -9,999.000 | -0.884 | 0.401 | -0.360 | 100.000 |
| s2_ndbi_10m.tif | 1 | float32 | 10.000 | 561×336 | -9,999.000 | -0.507 | 0.653 | 0.083 | 100.000 |
| worldcover_10m.tif | 1 | uint8 | 10.000 | 561×336 | 0.000 | 10.000 | 80.000 | 46.313 | 100.000 |
| worldcover_builtup_pct_30m.tif | 1 | float32 | 30.000 | 187×112 | -9,999.000 | 0.000 | 100.000 | 80.438 | 100.000 |
| s2_ndvi_30m.tif | 1 | float32 | 30.000 | 187×112 | -9,999.000 | -0.051 | 0.871 | 0.227 | 100.000 |

Band descriptions:

| dataset | band_desc |
|---|---|
| cop_dem_30m.tif | Copernicus GLO-30 DSM, EGM2008 height (m) |
| dem_diff_cop_minus_srtm_30m.tif | Copernicus GLO-30 minus AWS Terrain Tiles (SRTM) (m) |
| cop_slope_deg_30m.tif | Slope from Copernicus DEM (degrees) |
| cop_hillshade_30m.tif | Hillshade az 315 alt 45 |
| height_above_river_30m.tif | Height above nearest Ngong River cell (m), HAND-like |
| s2_l2a_reflectance_10m.tif | B02 blue; B03 green; B04 red; B08 NIR; B11 SWIR1 (20->10 m) |
| s2_scl_10m.tif | Sentinel-2 scene classification |
| s2_ndvi_10m.tif | NDVI |
| s2_ndwi_10m.tif | NDWI |
| s2_mndwi_10m.tif | MNDWI |
| s2_ndbi_10m.tif | NDBI |
| worldcover_10m.tif | ESA WorldCover 2021 class |
| worldcover_builtup_pct_30m.tif | WorldCover built-up share of 30 m cell (%) |
| s2_ndvi_30m.tif | Mean NDVI aggregated 10->30 m |

# 4. Source descriptions

**Copernicus DEM GLO-30** — TanDEM-X derived digital *surface* model, 1 arc-second, EGM2008 heights. Clipped window
194×122 px. Range on the AOI grid
1597.2–1660.9 m. Mean difference to the
Milestone-1 SRTM DEM +2.44 m (σ 4.41 m) — detailed accuracy assessment follows in Milestone 4.

**Sentinel-2 L2A** — scene `S2A_37MBU_20250107_0_L2A`, acquired 2025-01-07T08:00:21 UTC, MGRS tile 37MBU,
processing baseline 05.11, cloud cover 0.016% (selected from
14 scenes with < 5% cloud, 2024–2025). Reflectance = DN × 0.0001; Earth Search reports
`boa_offset_applied = true`, so the baseline ≥ 04.00 offset of −1000 DN was **not** applied a second time (checking this
prevented NDVI values > 1 in a first run). Cloud/shadow pixels in AOI after SCL masking: 0.00%.

**ESA WorldCover 2021 v200** — 10 m, 11 classes. Class shares in the AOI:

| code | class | % of AOI |
|---|---|---|
| 10 | Tree cover | 3.08 |
| 20 | Shrubland | 3.18 |
| 30 | Grassland | 8.56 |
| 40 | Cropland | 1.33 |
| 50 | Built-up | 80.44 |
| 60 | Bare / sparse | 3.36 |
| 80 | Permanent water | 0.04 |

**OpenStreetMap** and **AWS Terrain Tiles** were acquired in Milestone 1 and are re-documented here.

| source | licence / attribution |
|---|---|
| cop | Copernicus DEM licence (free, attribution): © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA |
| s2 | Copernicus Sentinel data 2025 (free, full and open; attribution required) |
| wc | CC BY 4.0 — © ESA WorldCover project 2021 / contains modified Copernicus Sentinel data (2021) |
| osm | ODbL 1.0 — © OpenStreetMap contributors |
| srtm | AWS Terrain Tiles (Mapzen/Tilezen; SRTM, public domain) — attribution per Tilezen docs |
| derived | Derived product of this project (inherits the most restrictive source licence) |

![Sentinel-2 composites](../../outputs/maps/M3_sentinel2_composites.png)

![Spectral indices](../../outputs/maps/M3_spectral_indices.png)

![WorldCover](../../outputs/maps/M3_worldcover_landcover.png)

![Terrain](../../outputs/maps/M3_terrain_integration.png)

# 5. Digitised and created vector data (`mukuru_integrated.gpkg`)

| layer | geometry | features | fields |
|---|---|---|---|
| bld_buildings_raster_attrs | Polygon | 37,853 | bldg_id, osm_id, bldg_type, levels, area_m2, village_id, landuse_id, reach_id, nearest_edge_id, dist_road_m, dist_river_m, in_corridor, elev_cop_m, har_m, slope_deg, ndvi, wc_class, low_lying |
| adm_villages_stats | Polygon | 21 | village_id, name, osm_id, area_ha, har_mean_m, har_min_m, pct_area_har_lt3m, builtup_pct_wc, n_buildings, n_low_lying |
| dig_water_bodies | Polygon | 59 | water_id, source, method, area_m2 |
| dig_green_space | Polygon | 280 | green_id, source, method, area_m2 |
| dig_open_land | Polygon | 106 | open_id, source, method, area_m2 |
| dig_river_transects | LineString | 62 | transect_id, reach_id, chainage_m, z_channel_m, z_min_m, valley_offset_m, z_left_bank_m, z_right_bank_m, profile, relief_m |
| dig_gcp_candidates | Point | 62 | gcp_id, node_id, degree, source |

* **Raster-to-vector digitisation** (`rasterio.features.shapes`, 8-connected boundary tracing, Douglas–Peucker
  simplification at half a pixel) turns the classified rasters into editable polygons: water (59
  polygons, 3.4 ha), green space (280 polygons,
  281.1 ha) and open land (106 polygons).
* **Constructed geometry**: 62 river cross-sections (one per 100 m reach, 300 m each bank, DEM sampled every
  10 m). Median bank-to-valley relief 6.2 m; median offset between the OSM centreline and the DEM
  valley floor 30 m — a first sign of the DSM/centreline mismatch quantified in M4.
* **GCP candidates**: 62 well-distributed road junctions (one per 600 m cell) digitised from the
  M2 network for the M4 georeferencing experiment.

![Digitised layers](../../outputs/maps/M3_digitised_layers.png)

# 6. Raster–vector integration

Raster values were attached to vector features (point sampling at building representative points; zonal statistics over
village polygons with `all_touched`). 5,536 of 37,853 buildings (14.6%) stand on
land less than 3 m above the nearest river cell. Villages with the largest low-lying share:

| name | area_ha | har_mean_m | pct_area_har_lt3m | n_buildings | n_low_lying | builtup_pct_wc |
|---|---|---|---|---|---|---|
| Mombasa | 5.36 | 0.44 | 97.60 | 683 | 680 | 99.60 |
| Kariobangi | 1.63 | 1.43 | 89.30 | 251 | 235 | 100.00 |
| Riverside | 3.84 | 1.44 | 87.30 | 570 | 483 | 98.10 |
| Kingstone | 9.43 | 3.07 | 42.50 | 976 | 195 | 94.70 |
| Wesnya | 9.15 | 4.38 | 27.90 | 1,081 | 134 | 99.50 |
| Sinai | 5.33 | 5.29 | 22.90 | 743 | 65 | 99.20 |
| Jamaica | 6.09 | 5.58 | 22.50 | 849 | 114 | 99.90 |
| Sisal | 26.00 | 9.41 | 5.20 | 1,544 | 27 | 74.70 |

![Village low-lying share](../../outputs/maps/M3_village_low_lying.png)

# 7. Limitations

* Both DEMs are surface models at ~30 m; in dense Mukuru they partly measure rooftops, so the HAND-like surface is a
  relative indicator. Negative values (min -9.8 m) are artefacts of this.
* The river is ~5–15 m wide, below the 10 m Sentinel-2 pixel in most places, so MNDWI water polygons capture ponds,
  wet ground and the wider channel sections rather than the full river.
* WorldCover (2021) and Sentinel-2 (2025) are from different years than OSM edits; temporal mismatch is
  assessed in M4.
