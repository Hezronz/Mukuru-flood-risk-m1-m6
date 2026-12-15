---
title: "Mukuru Flood Risk Spatial Intelligence System"
subtitle: "Milestone 1 — Spatial Representation & Coordinate Foundations"
date: "Weeks 1–2"
geometry: margin=2cm
fontsize: 10pt
---

# 1. Problem statement

The Mukuru informal settlements (Mukuru kwa Njenga, kwa Reuben, Viwandani and Kayaba/Fuata Nyayo) sit on the
floodplain of the **Ngong River** in Nairobi's Eastlands/Industrial Area. Dense, unplanned housing is built up to the
riverbank, drainage is blocked by solid waste, and the river is fed by large impervious industrial catchments. Every
long-rains season (March–May) and short-rains season (October–December) the river overtops its banks and floods
homes, schools and clinics.

The goal of this six-milestone project is an end-to-end **GIS-based flood risk decision-support system** that
answers: *Where in Mukuru is flood risk highest, who and what is exposed, and where should interventions
(drainage, relocation, early warning, riparian restoration) be prioritised?*

Milestone 1 formalises the geography of the problem into a computational representation: the study area, the
coordinate reference system, the vector/raster data model and the system architecture.

# 2. Study area definition and spatial scope

| Property | Value |
|---|---|
| Location | Mukuru settlements along the Ngong River, Embakasi South / Makadara, Nairobi City County, Kenya |
| AOI bounding box (WGS 84) | 36.855° E – 36.905° E, 1.330° S – 1.300° S |
| AOI bounding box (UTM 37S) | E 261 320 – 266 889 m, N 9 852 891 – 9 856 214 m |
| AOI size | ≈ 5.6 km × 3.3 km = **18.47 km²** |
| Ngong River length inside AOI | **6.43 km** (flows WSW → ENE, toward the Nairobi River) |
| Elevation range (DEM) | 1 557 – 1 677 m a.s.l. |
| River analysis corridor | 300 m either side of the centreline = **3.57 km²** |
| Buildings mapped (OSM) | **37 853** footprints, median 51.7 m² |
| Buildings within 300 m of river | **14 731 (39 %)**; within 100 m: 5 633 |
| Named settlement villages | 21 (e.g. Jamaica, Sinai, Wesnya, Mombasa, Diamond, Gateway, Kingstone, Riverside) |
| Facilities | 139 schools, 82 hospitals/clinics, 113 places of worship, 65 community centres, 13 police posts |

**Spatial scope decisions**

* **Extent.** The AOI covers the full Mukuru reach of the Ngong River from the Mombasa Road/Kayaba end in the
  west to the Outer Ring Road/Embakasi end in the east, plus the inland villages to the south. It is large enough to
  contain the floodplain and local drainage divides, yet small enough for building-level analysis.
* **Analysis corridor.** A 300 m buffer of the river defines the primary exposure zone for early milestones. Later
  milestones will replace this purely geometric zone with terrain-based zones (Height Above Nearest Drainage, flow
  accumulation, modelled flood extents).
* **Resolution.** Vector features are kept at their native (building-footprint) detail. The common raster grid is
  **30 m**, matching the native resolution of the SRTM-derived DEM so that no false precision is introduced.
* **Temporal scope.** Base layers are a 2026 snapshot of OpenStreetMap; hazard drivers (rainfall, flood events)
  will be added as time series in later milestones.

![Study area map (outputs/maps/01_study_area_map.png)](../outputs/maps/01_study_area_map.png)

# 3. Coordinate reference system selection and justification

The system uses a **two-CRS design**: one CRS for storage/exchange and one for computation.

| Role | CRS | EPSG | Units | Used for |
|---|---|---|---|---|
| Acquisition, exchange, web display | WGS 84 geographic | **4326** | degrees | OSM downloads, GPS field data, GeoJSON, Leaflet/folium web map |
| Analysis & storage of processed layers | WGS 84 / UTM zone 37S | **32737** | metres | buffers, distances, areas, raster grids, terrain derivatives |

## 3.1 Why WGS 84 (EPSG:4326) for acquisition and display

* It is the native CRS of every input source: OpenStreetMap, GPS receivers and phones used for community
  mapping, satellite products (Sentinel, CHIRPS rainfall, SRTM).
* Web mapping libraries (Leaflet, folium) and GeoJSON (RFC 7946) expect longitude/latitude on WGS 84.
* A single global datum avoids datum-shift errors when combining sources.

## 3.2 Why UTM zone 37S (EPSG:32737) for analysis

* **Metric units.** Flood analysis is built on distances (river setbacks, buffers), areas (exposed land, building
  footprints) and slopes. In degrees these are meaningless: the 300 m corridor has an "area" of 0.000290 deg² in
  EPSG:4326 but **3.567 km²** in EPSG:32737 (see figure 3).
* **Correct zone.** Nairobi (36.88° E, 1.31° S) lies in UTM zone 37 (36° E – 42° E), southern hemisphere (false
  northing 10 000 000 m), so northings are positive (~9 855 000 m).
* **Negligible distortion.** The point scale factor at the AOI centre, computed with `pyproj`, is **1.00029**
  (0.29 m per km); the areal scale factor is 1.00058. The corridor area computed in UTM (3.5666 km²) differs from
  the true ellipsoidal (geodesic) area (3.5645 km²) by only **0.06 %**. Meridian convergence is 0.05°, so grid
  north ≈ true north.
* **Raster suitability.** UTM gives square, equal-size cells (30 m × 30 m) everywhere in the AOI, which is required
  for slope, flow direction and distance computations.
* **Same datum as the inputs.** Because EPSG:32737 is also based on WGS 84, reprojection from EPSG:4326 is a pure
  map projection with no datum transformation, so no shift error is introduced.

## 3.3 Alternatives considered

| Alternative | Reason rejected |
|---|---|
| Use EPSG:4326 for everything | Degree units; buffers and areas would be wrong; raster cells non-square in ground units |
| Arc 1960 / UTM 37S (EPSG:21037), Kenya's legacy national datum (Clarke 1880 ellipsoid) | Used by older Survey of Kenya maps and cadastre; requires a datum transformation from the WGS 84 inputs, risking systematic offsets. It will be supported only as an *import* CRS if Survey of Kenya data are obtained |
| Web Mercator (EPSG:3857) | Not suitable for measurement; used only internally by basemap tiles |
| UTM zone 36S (EPSG:32736) | AOI is outside zone 36; distortion would be higher |

![CRS comparison (outputs/maps/03_crs_comparison.png)](../outputs/maps/03_crs_comparison.png)

# 4. Spatial data representation

## 4.1 Conceptual model

Flood risk is represented with the standard hazard × exposure × vulnerability framework. Each component is
modelled in whichever spatial data model fits its nature:

| Concept | Nature of the phenomenon | Data model |
|---|---|---|
| River network | Discrete linear objects | **Vector** — LineString |
| Buildings, villages, land use, AOI, corridor | Discrete objects with boundaries | **Vector** — Polygon |
| Schools, clinics, police posts | Discrete point objects | **Vector** — Point |
| Roads (evacuation network) | Discrete linear network | **Vector** — LineString (graph in later milestones) |
| Elevation, slope | Continuous fields | **Raster** — 30 m grid |
| Distance to river | Continuous field derived from a vector object | **Raster** — 30 m grid |
| Building density | Aggregate surface derived from vectors | **Raster** — 30 m grid |
| Rainfall, flood depth (future) | Continuous spatio-temporal fields | **Raster** time series |

**Vector** (object view): entities with exact boundaries and attributes; used where identity matters (*which*
building or school is exposed). **Raster** (field view): space divided into a regular grid where each cell holds a
value; used for continuous surfaces and for map algebra in the multi-criteria risk model (Milestones 3–5).

The two models are linked by explicit conversions implemented in `src/build_datasets.py`:

* *vector → raster:* river rasterised and turned into a Euclidean distance field; building footprints rasterised at
  10 m and aggregated to 30 m percentage cover;
* *raster → vector (future):* zonal statistics of DEM/HAND/risk per building and per village.

![Raster layers (outputs/maps/02_raster_layers.png)](../outputs/maps/02_raster_layers.png)

## 4.2 Topology and geometry rules

* All processed layers share one CRS (EPSG:32737) and one AOI; rasters share one grid origin, cell size (30 m) and
  extent (187 columns × 112 rows), so they can be combined cell-by-cell without resampling.
* The Ngong River is merged from its OSM segments into a single (Multi)LineString.
* Buildings are kept only if their representative point falls inside the AOI (no clipped partial buildings).
* NoData value for rasters is −9999 (float32).

# 5. Dataset structure definition

## 5.1 Data sources

| Dataset | Source | Native CRS / resolution | Licence |
|---|---|---|---|
| River, streams, buildings, roads, land use, facilities | OpenStreetMap via Overpass API | EPSG:4326, vector | ODbL |
| Digital Elevation Model | AWS Terrain Tiles (SRTM-derived in Kenya), zoom 12 | EPSG:3857 tiles → EPSG:4326, ~30 m | Public |
| Country boundaries (locator map) | Natural Earth 1:110m | EPSG:4326 | Public domain |
| Basemaps (display only) | Esri World Light Gray / Imagery, OSM tiles | EPSG:3857 | Provider terms |

## 5.2 Storage layout

```
mukuru-flood-risk/
├── data/
│   ├── raw/                     # untouched downloads (EPSG:4326)
│   │   ├── osm_raw.gpkg         # aoi, river, buildings, roads, landuse, facilities
│   │   ├── dem_wgs84.tif
│   │   └── ne_110m_admin_0_countries.zip
│   └── processed/               # analysis-ready (EPSG:32737)
│       ├── mukuru_flood.gpkg    # vector layers (table 5.3)
│       ├── dem_utm37s_30m.tif
│       ├── slope_deg_30m.tif
│       ├── dist_river_m_30m.tif
│       ├── building_cover_pct_30m.tif
│       └── dataset_catalog.csv  # auto-generated metadata
├── src/  config.py · fetch_data.py · build_datasets.py · render_map.py
├── outputs/maps/               # PNG maps + interactive HTML map
└── docs/                       # this document
```

## 5.3 Vector layers — `mukuru_flood.gpkg` (EPSG:32737)

| Layer | Geometry | Features | Key attributes |
|---|---|---|---|
| `aoi` | Polygon | 1 | `name`, `area_km2` |
| `river` | MultiLineString | 1 | `name`, `waterway`, `length_m` |
| `streams` | LineString | 2 | `osm_id`, `waterway` |
| `river_corridor` | Polygon | 1 | `buffer_m` (300), `area_km2` |
| `villages` | Polygon | 21 | `osm_id`, `name`, `landuse`, `area_ha` |
| `landuse` | Polygon | 94 | `osm_id`, `name`, `landuse` (industrial, residential, …) |
| `buildings` | Polygon | 37 853 | `osm_id`, `building`, `building:levels`, `area_m2`, `dist_river_m`, `in_corridor` (bool) |
| `roads` | LineString | 2 072 | `osm_id`, `name`, `highway`, `surface`, `length_m` |
| `facilities` | Point | 414 | `osm_id`, `name`, `amenity` (school, hospital, clinic, police, …) |

## 5.4 Raster layers (EPSG:32737, 30 m, 187 × 112 cells, float32, NoData −9999)

| File | Description | Range | Role in later milestones |
|---|---|---|---|
| `dem_utm37s_30m.tif` | Elevation, bilinear resample of SRTM-derived DEM | 1 557 – 1 677 m | Terrain, flow direction, HAND |
| `slope_deg_30m.tif` | Slope from central-difference gradient | 0 – 36.5° | Runoff / ponding criterion |
| `dist_river_m_30m.tif` | Euclidean distance to Ngong River | 0 – 2 970 m | Proximity hazard criterion |
| `building_cover_pct_30m.tif` | % of each cell covered by building footprints | 0 – 100 % | Imperviousness / exposure criterion |

## 5.5 Planned attribute extensions (Milestones 2–6)

* `buildings`: `elev_m`, `hand_m`, `flood_depth_m`, `risk_class`, `population_est`.
* `villages`: exposed population, number of exposed buildings, mean risk score.
* New layers: `rainfall_chirps` (raster time series), `flood_events` (Sentinel-1 derived polygons),
  `drainage_points`, `risk_index` (raster), `priority_zones` (polygons).

# 6. System architecture overview

![System architecture (outputs/maps/04_system_architecture.png)](../outputs/maps/04_system_architecture.png)

| Tier | Components (Python) | Milestone |
|---|---|---|
| 1. Data acquisition | `fetch_data.py`: Overpass API (with mirror fail-over), AWS Terrain Tiles, Natural Earth | M1 |
| 2. Ingestion & CRS harmonisation | `build_datasets.py`: geometry validation, reprojection 4326 → 32737, AOI clipping, 30 m grid alignment | M1 |
| 3. Spatial data store | GeoPackage (vector, OGC standard, single file) + GeoTIFF (raster) + `dataset_catalog.csv` | M1 |
| 4. Spatial analysis engine | geopandas/shapely (overlay, buffer, proximity), rasterio/numpy/scipy (map algebra, terrain, hydrology), multi-criteria risk model | M2–M5 |
| 5. Decision support & visualisation | `render_map.py`: matplotlib/contextily static maps, folium interactive web map; later a dashboard and reports | M1, M6 |

Technology stack: Python 3.10, geopandas, shapely, pyproj, rasterio, numpy, scipy, matplotlib, contextily, folium.
All parameters (AOI, CRSs, buffer distance, grid resolution) live in `src/config.py`, so the whole pipeline can be
re-run for another reach of the river by changing one file.

# 7. Data quality and limitations

* **OSM completeness.** Building footprints in Mukuru are well mapped thanks to community mapping projects, but
  attributes such as `building:levels` and materials are sparse; field validation is planned.
* **DEM accuracy.** SRTM-derived elevation (~30 m, vertical error of several metres) is a surface model; in dense
  settlements it partly records rooftops, and the river channel is narrower than one cell. Results will be treated
  as relative, and a higher-resolution DEM (e.g. Copernicus GLO-30 or drone survey) will be evaluated.
* **Settlement boundaries.** "Villages" are OSM residential polygons and do not exactly match official ward or
  Special Planning Area boundaries.
* **300 m corridor** is a geometric proxy only; it is not a modelled flood zone.

# 8. Milestone 1 outputs

| Output | File |
|---|---|
| Study area map | `outputs/maps/01_study_area_map.png` |
| Raster representation panel | `outputs/maps/02_raster_layers.png` |
| CRS comparison | `outputs/maps/03_crs_comparison.png` |
| Architecture diagram | `outputs/maps/04_system_architecture.png` |
| Interactive web map | `outputs/maps/mukuru_interactive_map.html` |
| Spatial database | `data/processed/mukuru_flood.gpkg` + GeoTIFFs |
| Dataset catalogue | `data/processed/dataset_catalog.csv` |

Reproduce: `pip install -r requirements.txt && ./run_all.sh`
