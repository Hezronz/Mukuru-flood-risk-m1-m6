"""Acquire Milestone-1 base datasets (OSM vectors + DEM raster) for the AOI."""
import io
import math
import time

import geopandas as gpd
import numpy as np
import rasterio
import requests
from rasterio.merge import merge
from rasterio.mask import mask
from shapely.geometry import LineString, Polygon, box, mapping
from shapely.ops import linemerge, unary_union

import config as C

S, W, N, E = C.AOI_BBOX[1], C.AOI_BBOX[0], C.AOI_BBOX[3], C.AOI_BBOX[2]
BB = f"({S},{W},{N},{E})"

LAYERS = {
    "river": f'way["waterway"~"river|stream|canal|drain"]{BB};',
    "buildings": f'way["building"]{BB};',
    "roads": f'way["highway"~"motorway|trunk|primary|secondary|tertiary|residential|unclassified|service|track|path|footway"]{BB};',
    "landuse": f'way["landuse"]{BB};',
    "facilities": f'nwr["amenity"~"school|hospital|clinic|place_of_worship|police|community_centre"]{BB};',
}


def overpass(query, retries=3):
    q = f"[out:json][timeout:180];({query});out geom tags;"
    last = None
    for _ in range(retries):
        for url in C.OVERPASS_MIRRORS:
            try:
                r = requests.post(url, data={"data": q}, timeout=200)
                if r.ok and r.text.lstrip().startswith("{"):
                    return r.json()["elements"]
                last = f"{url}: HTTP {r.status_code}"
            except Exception as e:  # noqa: BLE001
                last = f"{url}: {e}"
        time.sleep(5)
    raise RuntimeError(f"All Overpass mirrors failed ({last})")


def to_gdf(elements, kind):
    rows = []
    for e in elements:
        tags = e.get("tags", {})
        if e["type"] == "node":
            from shapely.geometry import Point
            geom = Point(e["lon"], e["lat"])
        elif "geometry" in e:
            coords = [(p["lon"], p["lat"]) for p in e["geometry"]]
            closed = len(coords) > 3 and coords[0] == coords[-1]
            geom = Polygon(coords) if closed and kind in ("buildings", "landuse", "facilities") else LineString(coords)
        elif "center" in e:
            from shapely.geometry import Point
            geom = Point(e["center"]["lon"], e["center"]["lat"])
        else:
            continue
        rows.append({"osm_id": e["id"], "osm_type": e["type"], **tags, "geometry": geom})
    gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs=C.CRS_STORAGE)
    return gdf


def deg2tile(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def fetch_dem(z=12):
    """Mosaic AWS Terrain Tiles (SRTM-derived ~30 m in Kenya) for the AOI."""
    x0, y0 = deg2tile(N, W, z)
    x1, y1 = deg2tile(S, E, z)
    srcs = []
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            url = f"https://s3.amazonaws.com/elevation-tiles-prod/geotiff/{z}/{x}/{y}.tif"
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            srcs.append(rasterio.open(io.BytesIO(r.content)))
    mosaic, tr = merge(srcs)
    prof = srcs[0].profile | {"height": mosaic.shape[1], "width": mosaic.shape[2], "transform": tr, "driver": "GTiff"}
    tmp = C.RAW / "dem_tiles_3857.tif"
    with rasterio.open(tmp, "w", **prof) as dst:
        dst.write(mosaic)
    # Reproject to WGS84 and clip to AOI
    from rasterio.warp import calculate_default_transform, reproject, Resampling
    with rasterio.open(tmp) as src:
        t, w, h = calculate_default_transform(src.crs, C.CRS_STORAGE, src.width, src.height, *src.bounds)
        out = np.full((1, h, w), -9999, dtype="float32")
        reproject(rasterio.band(src, 1), out[0], src_transform=src.transform, src_crs=src.crs,
                  dst_transform=t, dst_crs=C.CRS_STORAGE, resampling=Resampling.bilinear, dst_nodata=-9999)
        p = src.profile | {"crs": C.CRS_STORAGE, "transform": t, "width": w, "height": h, "dtype": "float32", "nodata": -9999}
    mem = C.RAW / "dem_tmp_4326.tif"
    with rasterio.open(mem, "w", **p) as dst:
        dst.write(out)
    with rasterio.open(mem) as src:
        clip, ct = mask(src, [mapping(box(*C.AOI_BBOX).buffer(0.005))], crop=True, nodata=-9999)
        p = src.profile | {"height": clip.shape[1], "width": clip.shape[2], "transform": ct, "compress": "deflate"}
    with rasterio.open(C.DEM_RAW, "w", **p) as dst:
        dst.write(clip)
    tmp.unlink(); mem.unlink()
    print(f"DEM -> {C.DEM_RAW}")


def main():
    C.RAW.mkdir(parents=True, exist_ok=True)
    C.PROCESSED.mkdir(parents=True, exist_ok=True)
    aoi = gpd.GeoDataFrame({"name": ["Mukuru AOI"]}, geometry=[box(*C.AOI_BBOX)], crs=C.CRS_STORAGE)
    aoi.to_file(C.RAW / "osm_raw.gpkg", layer="aoi", driver="GPKG")
    for name, q in LAYERS.items():
        gdf = to_gdf(overpass(q), name)
        keep = [c for c in ["osm_id", "osm_type", "name", "waterway", "building", "highway", "landuse",
                            "amenity", "surface", "building:levels", "geometry"] if c in gdf.columns]
        gdf = gdf[keep]
        gdf.to_file(C.RAW / "osm_raw.gpkg", layer=name, driver="GPKG")
        print(f"{name}: {len(gdf)} features")
        time.sleep(2)
    fetch_dem()
    ne = requests.get("https://naciscdn.org/naturalearth/110m/cultural/ne_110m_admin_0_countries.zip", timeout=60)
    (C.RAW / "ne_110m_admin_0_countries.zip").write_bytes(ne.content)


if __name__ == "__main__":
    main()
