---
title: "Milestone 3 — Data Acquisition Workflow"
subtitle: "Mukuru / Ngong River flood risk system"
date: "Generated 2026-12-08"
---

# 1. Overview

![Workflow](../../outputs/maps/M3_acquisition_workflow.png)

All acquisition is scripted and reproducible (`python src/m3_raster_data.py`). Instead of downloading full tiles
(a Copernicus tile is ~1° × 1°, a Sentinel-2 band ~100–200 MB), the workflow performs **HTTP range requests against
cloud-optimised GeoTIFFs (COGs)** through GDAL's `/vsicurl/` driver and reads only the window covering the AOI plus a
0.002° margin. Each raw clip is saved in its **native CRS and resolution** in `data/raw/`, hashed (SHA-256) and logged
in `data/raw/acquisition_log.json`; harmonisation happens in a separate step so raw data are never altered.
Set `M3_REFETCH=1` to force re-download; otherwise the cached raw clips are reused.

# 2. Repositories and items

| item | repository | raw file | native CRS | sha256 (16) |
|---|---|---|---|---|
| copernicus_dem | Copernicus DEM GLO-30 (AWS Open Data, s3://copernicus-dem-30m) | cop_dem_glo30.tif | EPSG:4326 | 0b3905c28f08a49c |
| esa_worldcover | ESA WorldCover 10 m 2021 v200 (AWS Open Data, s3://esa-worldcover) | esa_worldcover_2021.tif | EPSG:4326 | 5651d5286325a564 |
| osm_vectors | OpenStreetMap via Overpass API (Milestone 1) | osm_raw.gpkg | EPSG:4326 | 8c7f2a58d17dbb98 |
| srtm_terrain_tiles | AWS Terrain Tiles (Milestone 1) | dem_wgs84.tif | EPSG:4326 | 414b502ac82a8f7f |

# 3. Step-by-step

**Step 1 — Discover.**
* Copernicus DEM and WorldCover use deterministic tile naming: the AOI (1.30–1.33° S, 36.86–36.91° E) falls in
  Copernicus tile `S02_00_E036_00` (1° tiles named by their north-west corner latitude band) and WorldCover tile
  `S03E036` (3° tiles named by south-west corner).
* Sentinel-2 is searched through the **STAC API** `https://earth-search.aws.element84.com/v1/search`:

```json
{
 "collections": [
  "sentinel-2-l2a"
 ],
 "bbox": [
  36.855,
  -1.33,
  36.905,
  -1.3
 ],
 "datetime": "2024-01-01T00:00:00Z/2025-12-31T23:59:59Z",
 "query": {
  "eo:cloud_cover": {
   "lt": 5
  },
  "s2:nodata_pixel_percentage": {
   "lt": 5
  }
 },
 "limit": 100
}
```

  14 scenes matched; the lowest-cloud scene **S2A_37MBU_20250107_0_L2A** (0.016% cloud) was selected.

**Step 2 — Acquire (windowed COG read).** For each asset: open `/vsicurl/<href>`, transform the AOI bbox into the
asset CRS, compute the pixel window, read only that window, write a deflate-compressed GeoTIFF with the source URL in its tags.

| band | file | native res | scale | offset | sha256 (16) |
|---|---|---|---|---|---|
| blue | s2_blue.tif | 10 m | 0.00 | 0 | 30a03a4c3e2a7132 |
| green | s2_green.tif | 10 m | 0.00 | 0 | dbacf440b9447d99 |
| red | s2_red.tif | 10 m | 0.00 | 0 | 5785b0ed0fb89a18 |
| nir | s2_nir.tif | 10 m | 0.00 | 0 | ce45766e0b12f167 |
| swir16 | s2_swir16.tif | 20 m | 0.00 | 0 | d5219557be944bd5 |
| scl | s2_scl.tif | 20 m | 1.00 | 0 | 919909de8385f88d |

**Step 3 — Harmonise.** Reproject everything to EPSG:32737 onto two nested pixel-aligned grids.

| source | native | target | resampling | reason |
|---|---|---|---|---|
| Copernicus DEM | 1″ EPSG:4326 | 30 m | bilinear | continuous field |
| SRTM Terrain Tiles | ~30 m EPSG:3857 tiles | 30 m | bilinear | continuous field |
| S2 B02/B03/B04/B08 | 10 m EPSG:32737 | 10 m | nearest (same grid phase) | no resampling of values |
| S2 B11 | 20 m EPSG:32737 | 10 m | bilinear | continuous reflectance |
| S2 SCL | 20 m EPSG:32737 | 10 m | nearest | categorical |
| WorldCover | 0.0000833° EPSG:4326 | 10 m | nearest | categorical — never average class codes |
| WorldCover built-up % | 10 m | 30 m | 3×3 block mean of binary mask | exact nested aggregation |

**Step 4 — Derive.** NDVI, NDWI, MNDWI, NDBI (cloud-masked with SCL classes 3, 8, 9, 10); slope, hillshade and the
DEM difference from Copernicus; a HAND-like *height above river* surface using a downstream-monotonic river profile.

**Step 5 — Digitise / create.** Threshold → raster-to-vector polygons (water, green space, open land); perpendicular
river transects with DEM profiles; GCP candidates from network junctions. For manual heads-up digitising in QGIS, load
`s2_l2a_reflectance_10m.tif` (bands 3-2-1), create a GeoPackage layer in EPSG:32737 and enable snapping (1 m) to
`trn_road_edges` and `bld_buildings`.

**Step 6 — Integrate.** Sample rasters at building points; zonal statistics per village; write
`data/processed/mukuru_integrated.gpkg`.

**Step 7 — Document.** Write ISO 19115/19139 XML per dataset, the catalogue and this workflow.

# 4. Equivalent manual workflow (QGIS / web portals)

| data | portal | manual steps |
|---|---|---|
| Copernicus DEM | Copernicus Data Space Browser or OpenTopography | search AOI → GLO-30 → download → *Clip raster by extent* → *Warp* to EPSG:32737, 30 m, bilinear |
| Sentinel-2 | Copernicus Browser / USGS EarthExplorer | filter L2A, cloud < 5% → download SAFE → load B02–B08, B11 → *Build virtual raster* → clip → *Raster calculator* for indices |
| WorldCover | esa-worldcover.org viewer / Zenodo | download tile S03E036 → clip → *Warp* nearest neighbour |
| OSM | QuickOSM plugin | as in Milestone 1 |

# 5. Validation checks performed by the script

* CRS of every output = EPSG:32737; all 30 m rasters share the Milestone-1 transform; all 10 m rasters nest exactly.
* NoData declared on every raster (−9999 float, 0 for categorical/uint8) — see the Metadata Report §3 for valid-pixel %.
* Index value ranges inside [−1, 1]; scene-level cloud fraction recorded; SHA-256 for every raw file.
