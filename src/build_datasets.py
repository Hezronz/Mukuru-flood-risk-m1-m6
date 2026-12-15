"""Transform raw OSM/DEM inputs into the Milestone-1 analysis-ready spatial database.

Output: data/processed/mukuru_flood.gpkg (vector layers, EPSG:32737)
        data/processed/*.tif (raster layers, EPSG:32737, 30 m grid)
        data/processed/dataset_catalog.csv
"""
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.features import rasterize
from rasterio.warp import Resampling, calculate_default_transform, reproject
from scipy import ndimage
from shapely.geometry import box
from shapely.ops import linemerge, unary_union

import config as C

RAW_GPKG = C.RAW / "osm_raw.gpkg"
UTM = C.CRS_ANALYSIS


def load(layer):
    return gpd.read_file(RAW_GPKG, layer=layer).to_crs(UTM)


def vectors():
    aoi = load("aoi")
    aoi["area_km2"] = (aoi.area / 1e6).round(3)
    aoi_geom = aoi.geometry.iloc[0]

    wl = load("river")
    river = wl[wl["name"].fillna("").str.contains(C.RIVER_NAME_REGEX, case=False)]
    merged = linemerge(unary_union(river.geometry))
    river = gpd.GeoDataFrame({"name": ["Ngong River"], "waterway": ["river"]}, geometry=[merged], crs=UTM)
    river = gpd.clip(river, aoi_geom)
    river["length_m"] = river.length.round(1)
    streams = wl[~wl.index.isin(wl[wl["name"].fillna("").str.contains(C.RIVER_NAME_REGEX, case=False)].index)]

    corridor = gpd.GeoDataFrame(
        {"buffer_m": [C.RIVER_CORRIDOR_M]},
        geometry=[river.geometry.iloc[0].buffer(C.RIVER_CORRIDOR_M).intersection(aoi_geom)], crs=UTM)
    corridor["area_km2"] = (corridor.area / 1e6).round(3)

    lu = load("landuse")
    lu = gpd.clip(lu[lu.geometry.geom_type.isin(["Polygon", "MultiPolygon"])], aoi_geom)
    villages = lu[(lu["landuse"] == "residential") & lu["name"].notna()].copy()
    villages["area_ha"] = (villages.area / 1e4).round(2)

    b = load("buildings")
    b = b[b.geometry.geom_type == "Polygon"]
    b = b[b.representative_point().within(aoi_geom)].copy()
    b["area_m2"] = b.area.round(1)
    cent = b.representative_point()
    b["dist_river_m"] = cent.distance(river.geometry.iloc[0]).round(1)
    b["in_corridor"] = cent.within(corridor.geometry.iloc[0])

    roads = gpd.clip(load("roads"), aoi_geom)
    roads = roads[roads.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    roads["length_m"] = roads.length.round(1)

    fac = load("facilities")
    fac["geometry"] = fac.geometry.representative_point()
    fac = fac[fac.within(aoi_geom)]

    return {"aoi": aoi, "river": river, "streams": gpd.clip(streams, aoi_geom), "river_corridor": corridor,
            "villages": villages, "landuse": lu, "buildings": b, "roads": roads, "facilities": fac}


def write_raster(path, arr, transform, nodata=-9999):
    prof = {"driver": "GTiff", "height": arr.shape[0], "width": arr.shape[1], "count": 1, "dtype": "float32",
            "crs": UTM, "transform": transform, "nodata": nodata, "compress": "deflate"}
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr.astype("float32"), 1)


def rasters(v):
    res = C.RASTER_RES_M
    minx, miny, maxx, maxy = v["aoi"].total_bounds
    minx, miny = np.floor(minx / res) * res, np.floor(miny / res) * res
    w, h = int(np.ceil((maxx - minx) / res)), int(np.ceil((maxy - miny) / res))
    transform = rasterio.transform.from_origin(minx, miny + h * res, res, res)

    with rasterio.open(C.DEM_RAW) as src:
        dem = np.full((h, w), -9999, dtype="float32")
        reproject(rasterio.band(src, 1), dem, src_transform=src.transform, src_crs=src.crs,
                  dst_transform=transform, dst_crs=UTM, resampling=Resampling.bilinear, dst_nodata=-9999)
    write_raster(C.DEM_UTM, dem, transform)

    gy, gx = np.gradient(np.where(dem == -9999, np.nan, dem), res)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    write_raster(C.PROCESSED / "slope_deg_30m.tif", np.nan_to_num(slope, nan=-9999), transform)

    river_mask = rasterize([(g, 1) for g in v["river"].geometry], out_shape=(h, w), transform=transform,
                           all_touched=True, dtype="uint8")
    dist = ndimage.distance_transform_edt(river_mask == 0) * res
    write_raster(C.PROCESSED / "dist_river_m_30m.tif", dist, transform)

    bld = rasterize([(g, 1) for g in v["buildings"].geometry], out_shape=(h * 3, w * 3),
                    transform=rasterio.transform.from_origin(minx, miny + h * res, res / 3, res / 3), dtype="uint8")
    density = bld.reshape(h, 3, w, 3).mean(axis=(1, 3)) * 100
    write_raster(C.PROCESSED / "building_cover_pct_30m.tif", density, transform)
    return transform, (h, w)


def catalog(v):
    rows = []
    for name, g in v.items():
        rows.append({"layer": name, "model": "vector", "geometry": ",".join(sorted(g.geom_type.unique())),
                     "features": len(g), "crs": UTM, "attributes": ",".join(c for c in g.columns if c != "geometry")})
    for f in sorted(C.PROCESSED.glob("*.tif")):
        with rasterio.open(f) as s:
            a = s.read(1, masked=True)
            rows.append({"layer": f.stem, "model": "raster", "geometry": f"grid {s.width}x{s.height} @ {s.res[0]:.0f} m",
                         "features": s.width * s.height, "crs": s.crs.to_string(),
                         "attributes": f"float32 min={a.min():.1f} max={a.max():.1f} nodata={s.nodata}"})
    df = pd.DataFrame(rows)
    df.to_csv(C.PROCESSED / "dataset_catalog.csv", index=False)
    print(df.to_string(index=False))


def main():
    v = vectors()
    if C.GPKG.exists():
        C.GPKG.unlink()
    for name, g in v.items():
        g.to_file(C.GPKG, layer=name, driver="GPKG")
    rasters(v)
    catalog(v)


if __name__ == "__main__":
    main()
