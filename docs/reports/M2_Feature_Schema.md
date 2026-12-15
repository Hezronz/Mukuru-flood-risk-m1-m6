---
title: "Milestone 2 — Feature Schema Documentation"
subtitle: "Mukuru Flood Risk Geodatabase (mukuru_geodatabase.gpkg)"
date: "Generated 2026-12-08"
---

All feature classes are stored in one OGC GeoPackage, CRS **EPSG:32737** (WGS 84 / UTM 37S, metres), with an R-tree spatial index and a unique index on every primary key. Feature datasets are expressed as name prefixes (`adm_`, `lu_`, `hyd_`, `bld_`, `fac_`, `trn_`, `topo_`); coded-value domains are stored as `dom_*` tables; schema metadata as `meta_*` tables.

# 1. Feature classes

| feature_dataset | feature_class | geometry | primary_key | features | description |
|---|---|---|---|---|---|
| Administrative | adm_aoi | Polygon | aoi_id | 1 | Study area boundary (area of interest) |
| Administrative | adm_villages | Polygon | village_id | 21 | Named Mukuru settlement villages (OSM residential) |
| Land use | lu_landuse | Polygon | landuse_id | 94 | OSM land-use polygons |
| Hydrography | hyd_river | MultiLineString | river_id | 1 | Ngong River centreline (merged) |
| Hydrography | hyd_river_reaches | LineString | reach_id | 62 | River split into 100 m reaches, oriented downstream |
| Hydrography | hyd_streams | LineString | stream_id | 2 | Tributary streams |
| Hydrography | hyd_river_corridor | Polygon | zone_id | 1 | 300 m river buffer zone |
| Hydrography | hyd_crossings | Point | crossing_id | 7 | Road/path crossings of the river (bridges, culverts) |
| Built environment | bld_buildings | Polygon | bldg_id | 37,853 | Building footprints with foreign keys and proximity attributes |
| Built environment | fac_facilities | Point | fac_id | 414 | Schools, health, police, worship and community facilities |
| Transport network | trn_road_edges | LineString | edge_id | 4,081 | Noded road network edges (split at every junction) |
| Transport network | trn_nodes | Point | node_id | 3,561 | Road network nodes with degree and type |
| Quality control | topo_errors | Point | error_id | 1,866 | Topology rule violations (location marker) |

# 2. Relationship classes (keys)

| origin | destination | cardinality | origin_key | foreign_key | type |
|---|---|---|---|---|---|
| adm_villages | bld_buildings | 1:M | village_id | village_id | spatial (point-in-polygon) → stored FK |
| adm_villages | fac_facilities | 1:M | village_id | village_id | spatial → stored FK |
| lu_landuse | bld_buildings | 1:M | landuse_id | landuse_id | spatial → stored FK |
| hyd_river | hyd_river_reaches | 1:M | river_id | river_id | attribute |
| hyd_river_reaches | bld_buildings | 1:M | reach_id | reach_id | spatial (nearest) → stored FK |
| bld_buildings | fac_facilities | 1:M | bldg_id | bldg_id | spatial (point-in-polygon) → stored FK |
| trn_road_edges | bld_buildings | 1:M | edge_id | nearest_edge_id | spatial (nearest) → stored FK |
| trn_nodes | trn_road_edges | 1:M | node_id | from_node / to_node | network topology |
| dom_building_type | bld_buildings | 1:M | code | bldg_type | coded-value domain |
| dom_road_class | trn_road_edges | 1:M | code | road_class | coded-value domain |
| dom_amenity | fac_facilities | 1:M | code | amenity | coded-value domain |
| dom_landuse | lu_landuse | 1:M | code | lu_class | coded-value domain |
| topo_rules | topo_errors | 1:M | rule_id | rule_id | attribute |

# 3. Coded-value domains


**dom_building_type**

| code | label | category |
|---|---|---|
| yes | Unclassified building | unknown |
| house | House | residential |
| residential | Residential | residential |
| apartments | Apartments | residential |
| hut | Hut / shack | residential |
| industrial | Industrial | industrial |
| warehouse | Warehouse | industrial |
| factory | Factory | industrial |
| commercial | Commercial | commercial |
| retail | Retail | commercial |
| school | School | institutional |
| hospital | Hospital | institutional |
| church | Church | institutional |
| mosque | Mosque | institutional |
| public | Public building | institutional |
| construction | Under construction | construction |
| foundation | Foundation only | construction |
| other | Other | other |

**dom_road_class**

| code | label | hierarchy | evacuation_capacity |
|---|---|---|---|
| motorway | Motorway | 1 | high |
| motorway_link | Motorway link | 1 | high |
| trunk | Trunk road | 2 | high |
| trunk_link | Trunk link | 2 | high |
| primary | Primary road | 3 | high |
| primary_link | Primary link | 3 | high |
| secondary | Secondary road | 4 | medium |
| secondary_link | Secondary link | 4 | medium |
| tertiary | Tertiary road | 5 | medium |
| tertiary_link | Tertiary link | 5 | medium |
| residential | Residential street | 6 | medium |
| unclassified | Unclassified road | 6 | medium |
| service | Service road / alley | 7 | low |
| track | Track | 8 | low |
| path | Path | 9 | pedestrian |
| footway | Footway | 9 | pedestrian |
| other | Other | 9 | low |

**dom_amenity**

| code | label | critical | flood_role |
|---|---|---|---|
| school | School | 1 | potential evacuation centre |
| hospital | Hospital | 1 | emergency health |
| clinic | Clinic | 1 | emergency health |
| police | Police post | 1 | emergency response |
| community_centre | Community centre | 1 | potential evacuation centre |
| place_of_worship | Place of worship | 0 | potential shelter |
| other | Other | 0 |  |

**dom_landuse**

| code | label |
|---|---|
| residential | Residential |
| industrial | Industrial |
| commercial | Commercial |
| construction | Construction |
| landfill | Landfill |
| meadow | Meadow |
| grass | Grass |
| quarry | Quarry |
| railway | Railway |
| openground | Openground |
| garages | Garages |
| unused | Unused |
| other | Other |

**dom_waterway**

| code | label |
|---|---|
| river | River |
| stream | Stream |
| drain | Drain |
| canal | Canal |

# 4. Field definitions


## adm_aoi

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| aoi_id | INTEGER | NO | 0.0 | Primary key |
| name | TEXT | NO | 0.0 | Name |
| area_km2 | REAL | NO | 0.0 | Area (km²) |

## adm_villages

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| village_id | INTEGER | NO | 0.0 | Primary key / FK → adm_villages |
| name | TEXT | NO | 0.0 | Name |
| osm_id | INTEGER | NO | 0.0 | OpenStreetMap way/node id (source lineage) |
| area_ha | REAL | NO | 0.0 | Area (ha) |

## lu_landuse

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| landuse_id | INTEGER | NO | 0.0 | Primary key / FK → lu_landuse |
| osm_id | INTEGER | NO | 0.0 | OpenStreetMap way/node id (source lineage) |
| name | TEXT | YES | 53.2 | Name |
| lu_class | TEXT | NO | 0.0 | Land-use class (domain dom_landuse) |
| area_ha | REAL | NO | 0.0 | Area (ha) |

## hyd_river

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| river_id | INTEGER | NO | 0.0 | Primary key / FK → hyd_river |
| name | TEXT | NO | 0.0 | Name |
| waterway | TEXT | NO | 0.0 | Waterway type (domain dom_waterway) |
| length_m | REAL | NO | 0.0 | Length (m) |

## hyd_river_reaches

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| reach_id | INTEGER | NO | 0.0 | Primary key / FK → hyd_river_reaches |
| river_id | INTEGER | NO | 0.0 | Primary key / FK → hyd_river |
| chainage_from_m | INTEGER | NO | 0.0 | Distance downstream from AOI entry, start (m) |
| chainage_to_m | REAL | NO | 0.0 | Chainage end (m) |
| length_m | REAL | NO | 0.0 | Length (m) |

## hyd_streams

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| stream_id | INTEGER | NO | 0.0 | Primary key |
| osm_id | INTEGER | NO | 0.0 | OpenStreetMap way/node id (source lineage) |
| waterway | TEXT | NO | 0.0 | Waterway type (domain dom_waterway) |
| length_m | REAL | NO | 0.0 | Length (m) |

## hyd_river_corridor

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| zone_id | INTEGER | NO | 0.0 | Primary key |
| buffer_m | INTEGER | NO | 0.0 | Buffer distance (m) |
| area_km2 | REAL | NO | 0.0 | Area (km²) |
| zone_type | TEXT | NO | 0.0 | Zone definition |

## hyd_crossings

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| crossing_id | INTEGER | NO | 0.0 | Primary key |
| osm_id | INTEGER | NO | 0.0 | OpenStreetMap way/node id (source lineage) |
| road_class | TEXT | NO | 0.0 | Road class (domain dom_road_class) |
| name | TEXT | YES | 42.9 | Name |
| chainage_m | REAL | NO | 0.0 | Distance downstream along river (m) |
| crossing_type | TEXT | NO | 0.0 | Crossing type |

## bld_buildings

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| bldg_id | INTEGER | NO | 0.0 | Primary key / FK → bld_buildings |
| osm_id | INTEGER | NO | 0.0 | OpenStreetMap way/node id (source lineage) |
| bldg_type | TEXT | NO | 0.0 | Building type (domain dom_building_type) |
| levels | INTEGER | YES | 99.6 | Number of storeys (OSM building:levels) |
| area_m2 | REAL | NO | 0.0 | Footprint area (m²) |
| village_id | INTEGER | YES | 63.7 | Primary key / FK → adm_villages |
| landuse_id | INTEGER | YES | 59.9 | Primary key / FK → lu_landuse |
| reach_id | INTEGER | NO | 0.0 | Primary key / FK → hyd_river_reaches |
| nearest_edge_id | INTEGER | NO | 0.0 | FK → trn_road_edges (nearest road) |
| dist_road_m | REAL | NO | 0.0 | Distance to nearest road (m) |
| dist_river_m | REAL | NO | 0.0 | Distance to Ngong River (m) |
| in_corridor | INTEGER | NO | 0.0 | 1 if inside river corridor |

## fac_facilities

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| fac_id | INTEGER | NO | 0.0 | Primary key |
| osm_id | INTEGER | NO | 0.0 | OpenStreetMap way/node id (source lineage) |
| name | TEXT | YES | 1.0 | Name |
| amenity | TEXT | NO | 0.0 | Facility type (domain dom_amenity) |
| village_id | INTEGER | YES | 48.6 | Primary key / FK → adm_villages |
| bldg_id | INTEGER | YES | 36.0 | Primary key / FK → bld_buildings |
| dist_river_m | REAL | NO | 0.0 | Distance to Ngong River (m) |

## trn_road_edges

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| edge_id | INTEGER | NO | 0.0 | Primary key |
| osm_id | INTEGER | NO | 0.0 | OpenStreetMap way/node id (source lineage) |
| name | TEXT | YES | 80.5 | Name |
| road_class | TEXT | NO | 0.0 | Road class (domain dom_road_class) |
| surface | TEXT | YES | 84.2 | Road surface (OSM) |
| from_node | INTEGER | NO | 0.0 | FK → trn_nodes (start) |
| to_node | INTEGER | NO | 0.0 | FK → trn_nodes (end) |
| length_m | REAL | NO | 0.0 | Length (m) |
| component_id | INTEGER | NO | 0.0 | Connected network component |

## trn_nodes

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| node_id | INTEGER | NO | 0.0 | Primary key |
| degree | INTEGER | NO | 0.0 | Number of incident edges |
| node_type | TEXT | NO | 0.0 | dangle / pseudo / junction |
| component_id | INTEGER | NO | 0.0 | Connected network component |

## topo_errors

| field | type | nullable | null_pct | description |
|---|---|---|---|---|
| error_id | INTEGER | NO | 0.0 | Primary key |
| rule_id | TEXT | NO | 0.0 | FK → topo_rules |
| feature_class | TEXT | NO | 0.0 | Feature class with the violation |
| feature_id | INTEGER | NO | 0.0 | Primary key of offending feature |
| severity | TEXT | NO | 0.0 | error / warning |
| detail | TEXT | NO | 0.0 | Description |