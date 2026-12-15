---
title: "Milestone 1 in QGIS — Step-by-Step Guide"
subtitle: "Mukuru Flood Risk Spatial Intelligence System"
---

This guide recreates the Python Milestone 1 workflow in **QGIS 3.34 LTR or newer**. You end up with the same data:
a GeoPackage of vector layers, 30 m rasters, all in **EPSG:32737**, and a finished study area map.

> Menu names are from QGIS 3.34. Every tool can also be found by name in the **Processing Toolbox**
> (`Ctrl+Alt+T`) using its search box.

# Step 0 — Install plugins

`Plugins ▸ Manage and Install Plugins…` → **All** tab → install:

| Plugin | Used for |
|---|---|
| **QuickOSM** | Downloading OpenStreetMap data (river, buildings, roads, land use, facilities) |
| **OpenTopography DEM Downloader** | Downloading SRTM 30 m elevation (needs a free API key from opentopography.org) |
| **qgis2web** (optional) | Exporting an interactive web map |

Basemaps: in the **Browser** panel, expand **XYZ Tiles ▸ OpenStreetMap** and drag it into the map.

# Step 1 — Create the project and set the CRS

1. `Project ▸ New`, then `Project ▸ Save As…` → `mukuru_flood_m1.qgz`.
2. `Project ▸ Properties ▸ CRS` → search **32737** → select **WGS 84 / UTM zone 37S** → OK.
   *Analysis CRS: everything is measured in metres.*
3. `Project ▸ Properties ▸ General ▸ Measurements`: Ellipsoid = **WGS 84**, Units = **metres** and
   **square kilometres**.
4. `Settings ▸ Options ▸ CRS and Transforms ▸ CRS Handling`: for new layers choose
   *Use project CRS*.

# Step 2 — Define the study area (AOI)

1. Processing Toolbox → **Create layer from extent**.
2. In **Extent**, type exactly: `36.855,36.905,-1.330,-1.300 [EPSG:4326]`
3. Output: `Save to GeoPackage…` → new file `data/mukuru_flood.gpkg`, layer name **`aoi_wgs84`** → Run.
4. Reproject the AOI to UTM: `Vector ▸ Data Management Tools ▸ Reproject Layer`, input `aoi_wgs84`,
   target CRS **EPSG:32737**, output to the same GeoPackage as layer **`aoi`**.
5. Add an area field: right-click `aoi` ▸ **Open Attribute Table** ▸ ✏️ toggle editing ▸ **Field Calculator** (abacus icon):
   - New field `area_km2`, type Decimal, expression: `round($area / 1e6, 3)` → expect **≈ 18.47**.
   - Save edits and stop editing.

Style it with no fill and a dashed black outline (`Layer Properties ▸ Symbology ▸ Simple Fill ▸ Fill style: No brush`, Stroke style: Dash line).

# Step 3 — Download vector data from OpenStreetMap (QuickOSM)

Open `Vector ▸ QuickOSM ▸ QuickOSM`, **Quick query** tab. For every row below, set **In** = *Extent of a layer* → `aoi_wgs84`, then Run.

| Layer to create | Key | Value | Keep geometry |
|---|---|---|---|
| `osm_waterways` | `waterway` | `river` | Lines |
| `osm_buildings` | `building` | *(leave empty = all)* | Multipolygons |
| `osm_roads` | `highway` | *(empty)* | Lines |
| `osm_landuse` | `landuse` | *(empty)* | Multipolygons |
| `osm_facilities` | `amenity` | *(empty)* | Points + Multipolygons |

QuickOSM creates temporary layers in EPSG:4326. Facilities: to keep only the relevant ones, filter later
(Step 4.6).

> If QuickOSM times out, open **Advanced** and change the Overpass server to
> `https://maps.mail.ru/osm/tools/overpass/api/interpreter`, or load the ready-made
> `data/raw/osm_raw.gpkg` from the GitHub repository.

# Step 4 — Clean, reproject and derive the vector layers

For every OSM layer: **fix → reproject → clip**, and save the output into `mukuru_flood.gpkg`.

## 4.1 Fix geometries and reproject (repeat for each OSM layer)

1. `Vector ▸ Geometry Tools ▸ Fix Geometries` → input e.g. `osm_buildings` → temporary output.
2. `Vector ▸ Data Management Tools ▸ Reproject Layer` → target **EPSG:32737** → temporary output.

*Tip: chain both in the Graphical Modeler (`Processing ▸ Graphical Modeler`) or use the
**Run as Batch Process…** button to do all five layers at once.*

## 4.2 River (Ngong River only, merged)

1. On the reprojected waterways layer: `Select by Expression` (ε icon): `"name" ILIKE '%ngong%'`
2. `Vector ▸ Geoprocessing Tools ▸ Dissolve` → tick **Selected features only** → temporary output.
3. `Vector ▸ Geoprocessing Tools ▸ Clip` → Overlay = `aoi` → save as layer **`river`**.
4. Field calculator: `length_m` = `round($length, 1)` → expect **≈ 6 430 m**.

## 4.3 River corridor (300 m buffer)

1. `Vector ▸ Geoprocessing Tools ▸ Buffer` → input `river`, Distance **300 metres**, Segments 16,
   **Dissolve result** ticked → temporary.
2. `Clip` it with `aoi` → save as **`river_corridor`**.
3. Field calculator: `buffer_m` = `300`, `area_km2` = `round($area/1e6, 3)` → expect **≈ 3.57 km²**.

## 4.4 Buildings

1. `Vector ▸ Research Tools ▸ Select by Location` → select features from reprojected buildings that
   **are within** `aoi` (buildings touching the edge are dropped, not cut) →
   right-click ▸ `Export ▸ Save Selected Features As…` → GeoPackage layer **`buildings`**, CRS EPSG:32737.
2. Open the Field Calculator on `buildings` and create:

| Field | Type | Expression |
|---|---|---|
| `area_m2` | Decimal | `round($area, 1)` |
| `dist_river_m` | Decimal | `round(distance(point_on_surface($geometry), aggregate('river', 'collect', $geometry)), 1)` |
| `in_corridor` | Boolean | `within(point_on_surface($geometry), aggregate('river_corridor', 'collect', $geometry))` |

3. Check: `Select by Expression` → `"in_corridor"` → status bar should show **≈ 14 700** of ≈ 37 850 selected.

## 4.5 Land use and villages

1. `Clip` reprojected land use with `aoi` → save as **`landuse`**.
2. On `landuse`: `Select by Expression` → `"landuse" = 'residential' AND "name" IS NOT NULL` →
   `Save Selected Features As…` → **`villages`**.
3. Field calculator on `villages`: `area_ha` = `round($area / 1e4, 2)`.

## 4.6 Roads and facilities

1. `Clip` reprojected roads with `aoi` → **`roads`**; add `length_m` = `round($length,1)`.
2. Facilities: if you downloaded polygons as well, convert them with
   `Vector ▸ Geometry Tools ▸ Centroids` (tick *Create centroid for each part* off) and
   `Merge Vector Layers` with the points. Then `Extract by Expression`:
   `"amenity" IN ('school','hospital','clinic','place_of_worship','police','community_centre')`
   → `Clip` with `aoi` → **`facilities`**.

# Step 5 — Raster layers (30 m grid, EPSG:32737)

**Golden rule:** all rasters must share the **same extent, cell size and CRS**. Make the DEM first and then use
*"Calculate from layer ▸ dem_utm37s_30m"* as the extent of every later raster.

## 5.1 DEM

1. `Plugins ▸ OpenTopography DEM Downloader` → DEM: **SRTM 30 m**, Extent: *Calculate from layer* `aoi`
   (add a small margin), paste your API key → Run.
   *(No key? Use `data/raw/dem_wgs84.tif` from the repository.)*
2. `Raster ▸ Projections ▸ Warp (Reproject)`:
   - Target CRS **EPSG:32737**, Resampling **Bilinear**
   - Output file resolution in target georeferenced units: **30**
   - Georeferenced extents: *Calculate from layer* `aoi`
   - Output: `dem_utm37s_30m.tif`
3. Style: `Properties ▸ Symbology ▸ Singleband pseudocolor`, colour ramp *Spectral* or *terrain*.
   Expected range ≈ **1 557 – 1 677 m**.

## 5.2 Slope

`Raster ▸ Analysis ▸ Slope` → input `dem_utm37s_30m`, **Slope expressed as percent** unticked (degrees),
Ratio of vertical to horizontal units **1** (both in metres) → `slope_deg_30m.tif`.

## 5.3 Distance to the river

1. `Raster ▸ Conversion ▸ Rasterize (Vector to Raster)`:
   input `river`, **A fixed value to burn** = 1, Output size units **Georeferenced units**,
   width/horizontal = **30**, height/vertical = **30**, Extent = *Calculate from layer* `dem_utm37s_30m`,
   **Pre-initialize the output image with value** = 0, advanced: tick **All touched** → `river_30m.tif`.
2. `Raster ▸ Analysis ▸ Proximity (Raster Distance)`: input `river_30m`, **Target pixel values** = 1,
   Distance units **Georeferenced coordinates** → `dist_river_m_30m.tif` (0 – ≈ 2 970 m).

## 5.4 Building footprint cover (%)

1. `Rasterize` `buildings`: burn value 1, resolution **10 m**, extent from `dem_utm37s_30m`,
   pre-initialise with 0 → `buildings_10m.tif`.
2. `Warp (Reproject)` → same CRS, resolution **30**, Resampling **Average**, extent from `dem_utm37s_30m`
   → `buildings_avg_30m.tif`.
3. `Raster ▸ Raster Calculator`: `"buildings_avg_30m@1" * 100` → `building_cover_pct_30m.tif`.

## 5.5 Check the grid alignment

Right-click each raster ▸ `Properties ▸ Information`. All four must show CRS **EPSG:32737**,
pixel size **30, -30** and the same width × height (≈ 187 × 112).

# Step 6 — Show why the CRS choice matters (CRS justification evidence)

1. With the project CRS set to EPSG:32737, use the **Measure Area** tool on the corridor; also read
   `area_km2` (≈ 3.567 km²).
2. Run `Reproject Layer` on `river_corridor` to **EPSG:4326** and add a field with
   `area($geometry)`: it gives ≈ **0.00029** (square degrees, which has no meaning).
3. Optional: in the Field Calculator, compare `$area` (ellipsoidal) with `area($geometry)`
   (planimetric UTM) on the corridor. The difference is ≈ 0.06 %, which shows UTM 37S distortion is negligible here.
4. Take screenshots of both for the CRS section of your report.

# Step 7 — Style the layers (as in the Python map)

| Layer | Symbology |
|---|---|
| `river` | Single line, dark blue `#08519c`, width 0.8 mm; label "Ngong River" (italic, white buffer) |
| `river_corridor` | Fill light blue `#4fa3e0` at 20 % opacity, hatched line pattern, blue outline |
| `buildings` | **Categorized** on `in_corridor`: true = red `#d7301f`, false = grey `#8c8c8c`, no outline |
| `villages` | No fill, green outline `#2b8a3e`; **Labels** from `name`, 7 pt with white buffer |
| `landuse` | Rule-based: `"landuse"='industrial'` → lilac `#c9b8d9` 45 % opacity |
| `roads` | Rule-based: `"highway" IN ('motorway','trunk','primary','secondary')` → orange 0.6 mm |
| `facilities` | Rule-based: schools = yellow square; `"amenity" IN ('hospital','clinic')` = red cross |
| `aoi` | No fill, dashed black outline |
| Basemap | XYZ ▸ OpenStreetMap, layer opacity 50 % (or ESRI Gray via the *QuickMapServices* plugin) |

# Step 8 — Print layout (final study area map)

1. `Project ▸ New Print Layout…` → name "M1 Study Area". Page: A3 landscape (right-click page ▸ Page Properties).
2. **Main map**: `Add Item ▸ Add Map`, drag over most of the page. In Item Properties set *Scale* so the AOI fills it.
   - **Grids** ▸ `+` ▸ CRS **EPSG:32737**, interval 1000 m, *Draw coordinates* on → shows Easting/Northing.
3. **Inset (location) map**: add a world layer (type `world` in the coordinate box at the bottom of the QGIS
   window, or load Natural Earth countries). Style Kenya in orange
   (`"ADMIN" = 'Kenya'` / `"NAME" = 'Kenya'`). Add a second map item in a corner, tick **Lock layers**, then under
   **Overviews** ▸ `+` set *Map frame* = main map, so a red box shows the AOI.
4. `Add Item ▸ Add Legend` (untick *Auto update*, remove the basemap entry, rename items).
5. `Add Item ▸ Add Scale Bar` (units metres, *Single box*, 500 m segments).
6. `Add Item ▸ Add North Arrow`.
7. `Add Item ▸ Add Label` for the title, the CRS note *"CRS: WGS 84 / UTM zone 37S (EPSG:32737)"*, and the data
   credit *"© OpenStreetMap contributors (ODbL); SRTM"*.
8. Optional statistics label using an expression (Insert/Edit Expression):
   `'Buildings within 300 m: ' || aggregate('buildings','count',"osm_id", filter:="in_corridor")`
9. `Layout ▸ Export as Image…` (300 dpi PNG) and `Export as PDF…`.

Make a second layout with the four rasters (DEM, slope, distance, building cover) in a 2 × 2 grid, each with its
own legend. This is your raster representation figure.

# Step 9 — Dataset structure definition (catalogue)

1. Processing Toolbox → **Export Layer(s) Information** → select all layers → save as CSV/GeoPackage table
   `dataset_catalog`. It lists each layer's name, CRS, geometry type, feature count and extent.
2. For field lists: `Layer Properties ▸ Fields` for each layer (screenshot or copy into the data dictionary
   table in your design document).
3. Check that every layer in `mukuru_flood.gpkg` is in EPSG:32737: `Layer Properties ▸ Information ▸ CRS`.

# Step 10 — Optional interactive web map

`Web ▸ qgis2web ▸ Create web map` → choose **Leaflet**, tick the layers (leave `buildings` limited to
corridor buildings, or the file gets very large) → *Export*. Open the generated `index.html` in a browser.

# Step 11 — System architecture

QGIS has no diagram tool. Draw the five-tier architecture
(*Data acquisition → Ingestion & CRS harmonisation → Spatial data store → Analysis engine → Decision support*)
in **draw.io / diagrams.net**, or reuse `outputs/maps/04_system_architecture.png` from the repository. In the
QGIS version, the tiers map to: QuickOSM / OpenTopography (acquisition), Fix/Reproject/Clip/Warp (ingestion),
GeoPackage + GeoTIFF (store), Processing Toolbox / Graphical Modeler (analysis), Print Layout / qgis2web
(decision support).

# Deliverables checklist

| Milestone 1 deliverable | Produced in QGIS by |
|---|---|
| Study area definition & spatial scope | Step 2 (AOI), Step 4.3 (corridor), Step 8 (map) |
| Coordinate system justification | Step 1 (project CRS) + Step 6 (area comparison evidence) |
| Vector & raster representation | Steps 4 and 5 |
| Dataset structure definition | Step 9 (catalogue) + `mukuru_flood.gpkg` + `*.tif` |
| System architecture overview | Step 11 |
| Spatial system design document | Combine the above with `docs/Milestone1_Spatial_System_Design.pdf` as a template |

Tip: save the whole workflow as a **Graphical Modeler** model (`.model3`). It documents the processing chain and
lets you re-run it for later milestones.
