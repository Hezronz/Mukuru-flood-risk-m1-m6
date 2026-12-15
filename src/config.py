"""Central spatial configuration for the Mukuru flood risk system (Milestone 1)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
MAPS = ROOT / "outputs" / "maps"
GPKG = PROCESSED / "mukuru_flood.gpkg"
DEM_RAW = RAW / "dem_wgs84.tif"
DEM_UTM = PROCESSED / "dem_utm37s_30m.tif"

# Study area: Mukuru informal settlements (Kayaba, Viwandani, kwa Reuben,
# kwa Njenga) along the Ngong River, Nairobi, Kenya.
# (min_lon, min_lat, max_lon, max_lat) in WGS84
AOI_BBOX = (36.855, -1.330, 36.905, -1.300)
RIVER_NAME_REGEX = "Ngong"
RIVER_CORRIDOR_M = 300  # analysis buffer either side of the river centreline

CRS_STORAGE = "EPSG:4326"   # WGS84 geographic: exchange, web maps, GPS
CRS_ANALYSIS = "EPSG:32737"  # WGS84 / UTM zone 37S: metric analysis
RASTER_RES_M = 30            # analysis grid resolution (m)

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

# Milestones 2-4
GDB = PROCESSED / "mukuru_geodatabase.gpkg"        # M2 structured geodatabase
RASTER_DIR = PROCESSED / "rasters"                  # M3 integrated rasters
CLEAN_GDB = PROCESSED / "mukuru_clean.gpkg"         # M4 clean database
METADATA = ROOT / "metadata"
REPORTS = ROOT / "docs" / "reports"
S2_RES_M = 10
REACH_LENGTH_M = 100
SNAP_TOL_M = 1.0
