# Mukuru Flood Risk Spatial Intelligence System

GIS decision-support system for flood risk in the Mukuru informal settlements along the Ngong River, Nairobi.
Built in six milestones; this repository contains **all six**.

| Milestone | Deliverables |
|---|---|
| 1. Spatial representation & coordinate foundations | [`docs/Milestone1_Spatial_System_Design.md`](docs/Milestone1_Spatial_System_Design.md), [QGIS guide](docs/QGIS_Milestone1_Guide.md), `data/processed/mukuru_flood.gpkg` |
| 2. Vector data modelling & spatial structure | Structured geodatabase `data/processed/mukuru_geodatabase.gpkg`, [feature schema](docs/reports/M2_Feature_Schema.md), [topology rules report](docs/reports/M2_Topology_Report.md) |
| 3. Raster data & spatial data acquisition | Rasters in `data/processed/rasters/`, integrated vectors `data/processed/mukuru_integrated.gpkg`, ISO 19115 metadata in `metadata/`, [metadata report](docs/reports/M3_Metadata_Report.md), [acquisition workflow](docs/reports/M3_Data_Acquisition_Workflow.md) |
| 4. Spatial transformation & data quality | Clean database `data/processed/mukuru_clean.gpkg`, georeferencing files in `data/processed/georef/`, [transformation report](docs/reports/M4_Transformation_Report.md), [data quality report](docs/reports/M4_Data_Quality_Report.md) |
| 5. Spatial analysis & modeling systems | Analysis geodatabase `data/processed/mukuru_analysis.gpkg` (flood zones, building risk inputs, village/reach metrics), derived rasters (`m5_*`, `cop_aspect_*`, `cop_curv_*`, `flow_*`, `inund_scen_*`), [analysis report](docs/reports/M5_Analysis_Report.md), [strategy notes](docs/Milestone5_6_Strategy.md) |
| 6. Spatial decision system & network intelligence | Decision-support geodatabase `data/processed/mukuru_decision_system.gpkg` + `data/processed/mukuru_network.gpkg`, interactive map `outputs/maps/mukuru_decision_map.html`, QGIS project `mukuru_decision_system.qgs`, [decision report](docs/reports/M6_Decision_Report.md) |

Every report is also available as PDF and DOCX next to the Markdown file. Maps are in [`outputs/maps/`](outputs/maps/);
open `mukuru_decision_map.html` in a browser for the web map.

## Run

```bash
pip install -r requirements.txt
./run_all.sh            # all milestones (needs internet for OSM, DEM, Sentinel-2, WorldCover)
./run_all.sh --offline  # skip downloads and rebuild from data/raw/
```

Report export to PDF/DOCX needs `pypandoc_binary` and Google Chrome; without them the export is skipped and the Markdown
reports and all data are still produced.

| Script | Purpose |
|---|---|
| `src/config.py` | AOI, CRSs (EPSG:4326 storage / EPSG:32737 analysis), buffer, grid resolution, output paths |
| `src/fetch_data.py` | M1: download OSM layers (Overpass) and DEM (AWS Terrain Tiles) |
| `src/build_datasets.py` | M1: reproject, clip, derive vector + 30 m raster layers, write catalogue |
| `src/render_map.py` | M1: study area map, raster panel, CRS comparison, architecture diagram, folium map |
| `src/m2_vector_model.py` | M2: feature classes, domains, keys, road network, river reaches, crossings, 15 topology rules |
| `src/m2_maps.py` | M2: feature class and topology error maps, schema/topology reports |
| `src/m3_raster_data.py` | M3: Copernicus DEM, ESA WorldCover, Sentinel-2 L2A (STAC) acquisition; terrain/spectral products; raster-to-vector digitising; zonal statistics |
| `src/m3_docs.py` | M3: maps, ISO 19115/19139 XML metadata, metadata report, acquisition workflow |
| `src/m4_quality.py` | M4: GCP georeferencing, Arc 1960 ↔ WGS 84, projection distortion, accuracy assessment, cleaning, joins/relates/views, clean GeoPackage |
| `src/m4_docs.py` | M4: maps, transformation report, data quality assessment report |
| `src/m5_analysis.py` | M5: flood-zone buffers/overlay queries, raster map algebra & classification, terrain suite (aspect/curvature/D8 flow/TWI), scenario inundation, hazard index, building risk inputs |
| `src/m5_docs.py` | M5: analysis maps and `M5_Analysis_Report` |
| `src/m6_network.py` | M6: road-network graph, village→facility distances, service catchments, per-scenario flooded-road flags |
| `src/m6_decision.py` | M6: gazetteer, binary rules, building/village risk index, sensitivity check, decision GeoPackage + views |
| `src/m6_docs.py` | M6: decision maps, interactive web map, QGIS project, `M6_Decision_Report` |

### Open the clean database in QGIS

Drag `data/processed/mukuru_clean.gpkg` into QGIS. The relates are stored with the GeoPackage Related Tables
extension (`gpkgext_relations`), and the SQL views (`v_village_exposure`, `v_reach_exposure`,
`v_critical_facilities_at_risk`, `v_buildings_described`) and raster coverages (`rst_*`) load like any other layer.

## Data sources and licences

* OpenStreetMap contributors (ODbL)
* Copernicus DEM GLO-30 © DLR e.V. / Airbus, provided under COPERNICUS by the European Union and ESA
* ESA WorldCover 2021 v200 (CC BY 4.0)
* Copernicus Sentinel-2 L2A data via Element 84 Earth Search (Copernicus open licence)
* AWS Terrain Tiles / SRTM (public domain)
