"""Milestone 3 — Raster data & spatial data acquisition.

Acquires Copernicus GLO-30 DEM, Sentinel-2 L2A imagery (Earth Search STAC) and ESA WorldCover 2021 from
cloud-optimised GeoTIFF repositories, harmonises them onto the project grids (10 m and 30 m, EPSG:32737),
derives spectral indices and a height-above-river surface, creates new vector data by raster-to-vector
digitisation and geometric construction, and integrates raster values into the vector features.
Writes data/processed/rasters/*.tif, data/processed/mukuru_integrated.gpkg and data/raw/acquisition_log.json.
"""
import hashlib
import json
import os
from datetime import datetime, timezone

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import requests
from rasterio import features
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import from_bounds
from scipy import ndimage
from shapely.geometry import LineString, shape

import config as C

os.environ.update(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", AWS_NO_SIGN_REQUEST="YES",
                  CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif")
CRS = C.CRS_ANALYSIS
RD = C.RASTER_DIR
LOG = C.RAW / "acquisition_log.json"
INTEGRATED = C.PROCESSED / "mukuru_integrated.gpkg"

with rasterio.open(C.DEM_UTM) as _r:          # Milestone-1 30 m analysis grid
    LEFT, BOTTOM, RIGHT, TOP = _r.bounds
GRID30 = dict(transform=from_origin(LEFT, TOP, 30, 30), width=int((RIGHT - LEFT) / 30), height=int((TOP - BOTTOM) / 30))
GRID10 = dict(transform=from_origin(LEFT, TOP, 10, 10), width=int((RIGHT - LEFT) / 10), height=int((TOP - BOTTOM) / 10))

COP_URL = ("https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_S02_00_E036_00_DEM/"
           "Copernicus_DSM_COG_10_S02_00_E036_00_DEM.tif")
WC_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_S03E036_Map.tif"
STAC = "https://earth-search.aws.element84.com/v1/search"
S2_BANDS = {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir16": "B11", "scl": "SCL"}
WC_CLASSES = {10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 50: "Built-up", 60: "Bare / sparse",
              70: "Snow and ice", 80: "Permanent water", 90: "Herbaceous wetland", 95: "Mangroves", 100: "Moss and lichen"}
PAD = 0.002  # degrees of padding around the AOI when clipping source rasters


def sha256(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def clip_remote(url, out, bounds_crs="EPSG:4326"):
    """Windowed HTTP range read of a remote COG, clipped to the padded AOI, saved in its native CRS."""
    w, s, e, n = C.AOI_BBOX
    with rasterio.open(f"/vsicurl/{url}") as src:
        b = transform_bounds(bounds_crs, src.crs, w - PAD, s - PAD, e + PAD, n + PAD)
        win = from_bounds(*b, transform=src.transform).round_offsets().round_lengths()
        arr = src.read(window=win)
        prof = src.profile.copy()
        prof.update(driver="GTiff", width=win.width, height=win.height, transform=src.window_transform(win),
                    compress="deflate", tiled=False, blockxsize=None, blockysize=None)
        prof.pop("blockxsize"); prof.pop("blockysize")
        tags = src.tags()
    with rasterio.open(out, "w", **prof) as dst:
        dst.write(arr)
        dst.update_tags(SOURCE_URL=url, **{k: v for k, v in tags.items() if len(v) < 200})
    return {"source_url": url, "native_crs": str(prof["crs"]), "native_res": [abs(prof["transform"].a), abs(prof["transform"].e)],
            "window_px": [int(win.width), int(win.height)], "bytes": out.stat().st_size}


def acquire():
    """Download (clip) all M3 sources into data/raw/. Returns an acquisition log."""
    log = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "aoi_bbox_wgs84": C.AOI_BBOX, "items": {}}
    out = C.RAW / "cop_dem_glo30.tif"
    log["items"]["copernicus_dem"] = {"repository": "Copernicus DEM GLO-30 (AWS Open Data, s3://copernicus-dem-30m)",
                                      **clip_remote(COP_URL, out), "file": out.name}
    out = C.RAW / "esa_worldcover_2021.tif"
    log["items"]["esa_worldcover"] = {"repository": "ESA WorldCover 10 m 2021 v200 (AWS Open Data, s3://esa-worldcover)",
                                      **clip_remote(WC_URL, out), "file": out.name}
    q = {"collections": ["sentinel-2-l2a"], "bbox": [*C.AOI_BBOX], "datetime": "2024-01-01T00:00:00Z/2025-12-31T23:59:59Z",
         "query": {"eo:cloud_cover": {"lt": 5}, "s2:nodata_pixel_percentage": {"lt": 5}}, "limit": 100}
    items = requests.post(STAC, json=q, timeout=120).json()["features"]
    item = min(items, key=lambda f: f["properties"]["eo:cloud_cover"])
    s2 = {"repository": "Sentinel-2 L2A COGs (Element 84 Earth Search STAC v1, AWS Open Data)", "stac_endpoint": STAC,
          "stac_query": q, "candidates": len(items), "scene_id": item["id"],
          "datetime": item["properties"]["datetime"], "cloud_cover_pct": item["properties"]["eo:cloud_cover"],
          "processing_baseline": item["properties"].get("s2:processing_baseline"), "mgrs_tile": item["id"].split("_")[1],
          "bands": {}}
    for name in S2_BANDS:
        a = item["assets"][name]
        out = C.RAW / f"s2_{name}.tif"
        info = clip_remote(a["href"], out)
        rb = (a.get("raster:bands") or [{}])[0]
        # Earth Search already removed the L2A BOA_ADD_OFFSET (-1000 DN) when boa_offset_applied is true
        applied = item["properties"].get("earthsearch:boa_offset_applied", False)
        info.update(file=out.name, scale=rb.get("scale", 1), offset=0 if applied else rb.get("offset", 0),
                    boa_offset_applied=applied, sha256=sha256(out))
        s2["bands"][name] = info
    log["items"]["sentinel2"] = s2
    for k in ("copernicus_dem", "esa_worldcover"):
        log["items"][k]["sha256"] = sha256(C.RAW / log["items"][k]["file"])
    log["items"]["osm_vectors"] = {"repository": "OpenStreetMap via Overpass API (Milestone 1)", "file": "osm_raw.gpkg",
                                   "sha256": sha256(C.RAW / "osm_raw.gpkg")}
    log["items"]["srtm_terrain_tiles"] = {"repository": "AWS Terrain Tiles (Milestone 1)", "file": "dem_wgs84.tif",
                                          "sha256": sha256(C.DEM_RAW)}
    LOG.write_text(json.dumps(log, indent=2))
    return log


def warp(src_path, grid, resampling, dtype="float32", nodata=-9999, band=1):
    dst = np.full((grid["height"], grid["width"]), nodata, dtype=dtype)
    with rasterio.open(src_path) as src:
        reproject(rasterio.band(src, band), dst, dst_transform=grid["transform"], dst_crs=CRS,
                  dst_nodata=nodata, resampling=resampling, src_nodata=src.nodata)
    return dst


def save(name, arr, grid, nodata=-9999, desc=None, tags=None):
    RD.mkdir(parents=True, exist_ok=True)
    arr = arr if arr.ndim == 3 else arr[None]
    p = RD / f"{name}.tif"
    with rasterio.open(p, "w", driver="GTiff", width=grid["width"], height=grid["height"], count=arr.shape[0],
                       dtype=arr.dtype, crs=CRS, transform=grid["transform"], nodata=nodata, compress="deflate") as d:
        d.write(arr)
        for i, s in enumerate(desc or [], 1):
            d.set_band_description(i, s)
        if tags:
            d.update_tags(**tags)
    return p


def nd(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        r = (a - b) / (a + b)
    return np.where(np.isfinite(r), r, -9999).astype("float32")


def integrate(log):
    """Harmonise all rasters onto the 10 m / 30 m analysis grids and derive products."""
    out = {}
    # --- elevation
    cop = warp(C.RAW / "cop_dem_glo30.tif", GRID30, Resampling.bilinear)
    srtm = warp(C.DEM_RAW, GRID30, Resampling.bilinear)
    out["cop_dem_30m"] = save("cop_dem_30m", cop, GRID30, desc=["Copernicus GLO-30 DSM, EGM2008 height (m)"])
    diff = np.where((cop != -9999) & (srtm != -9999), cop - srtm, -9999).astype("float32")
    out["dem_diff_cop_minus_srtm_30m"] = save("dem_diff_cop_minus_srtm_30m", diff, GRID30,
                                              desc=["Copernicus GLO-30 minus AWS Terrain Tiles (SRTM) (m)"])
    gy, gx = np.gradient(np.where(cop == -9999, np.nan, cop), 30)
    slope, aspect = np.degrees(np.arctan(np.hypot(gx, gy))), np.arctan2(-gx, gy)
    hs = 255 * (np.cos(np.radians(45)) * np.cos(np.arctan(np.hypot(gx, gy))) +
                np.sin(np.radians(45)) * np.sin(np.arctan(np.hypot(gx, gy))) * np.cos(np.radians(315) - aspect))
    out["cop_slope_deg_30m"] = save("cop_slope_deg_30m", np.nan_to_num(slope, nan=-9999).astype("float32"), GRID30,
                                    desc=["Slope from Copernicus DEM (degrees)"])
    out["cop_hillshade_30m"] = save("cop_hillshade_30m", np.clip(np.nan_to_num(hs, nan=0), 0, 255).astype("uint8"),
                                    GRID30, nodata=0, desc=["Hillshade az 315 alt 45"])

    # height above river (HAND-like): DEM minus the downstream-monotonic river profile at the nearest river cell
    main = gpd.read_file(C.GDB, layer="hyd_river_reaches").union_all()
    from shapely.ops import linemerge
    main = linemerge(main)
    d = np.arange(0, main.length, 10)
    pts = [main.interpolate(x) for x in d]
    inv = ~GRID30["transform"]
    rc = np.array([[int(v) for v in inv * (p.x, p.y)][::-1] for p in pts])
    prof = cop[rc[:, 0], rc[:, 1]]
    prof = np.minimum.accumulate(prof)                         # water flows downstream (W -> E): never rises
    rivz = np.full(cop.shape, np.nan)
    for (r, c), z in zip(rc, prof):
        rivz[r, c] = z if np.isnan(rivz[r, c]) else min(rivz[r, c], z)
    _, (ir, ic) = ndimage.distance_transform_edt(np.isnan(rivz), return_indices=True)
    har = np.where(cop == -9999, -9999, cop - rivz[ir, ic]).astype("float32")
    out["height_above_river_30m"] = save("height_above_river_30m", har, GRID30,
                                         desc=["Height above nearest Ngong River cell (m), HAND-like"])
    pd.DataFrame({"chainage_m": d, "dem_raw_m": cop[rc[:, 0], rc[:, 1]], "profile_m": prof}).to_csv(
        RD / "river_long_profile.csv", index=False)

    # --- Sentinel-2
    s2 = log["items"]["sentinel2"]
    refl = {}
    for name in ("blue", "green", "red", "nir", "swir16"):
        b = s2["bands"][name]
        rs = Resampling.bilinear if name == "swir16" else Resampling.nearest
        dn = warp(C.RAW / b["file"], GRID10, rs, nodata=0)
        refl[name] = np.where(dn > 0, dn * b["scale"] + b["offset"], np.nan).astype("float32")
    scl = warp(C.RAW / s2["bands"]["scl"]["file"], GRID10, Resampling.nearest, dtype="uint8", nodata=0)
    cloud = np.isin(scl, [3, 8, 9, 10])
    stack = np.stack([np.nan_to_num(refl[k], nan=-9999) for k in ("blue", "green", "red", "nir", "swir16")])
    tags = {"SCENE_ID": s2["scene_id"], "ACQUIRED": s2["datetime"]}
    out["s2_l2a_reflectance_10m"] = save("s2_l2a_reflectance_10m", stack.astype("float32"), GRID10,
                                         desc=["B02 blue", "B03 green", "B04 red", "B08 NIR", "B11 SWIR1 (20->10 m)"], tags=tags)
    out["s2_scl_10m"] = save("s2_scl_10m", scl, GRID10, nodata=0, desc=["Sentinel-2 scene classification"], tags=tags)
    idx = {"ndvi": nd(refl["nir"], refl["red"]), "ndwi": nd(refl["green"], refl["nir"]),
           "mndwi": nd(refl["green"], refl["swir16"]), "ndbi": nd(refl["swir16"], refl["nir"])}
    for k, v in idx.items():
        v[cloud] = -9999
        out[f"s2_{k}_10m"] = save(f"s2_{k}_10m", v, GRID10, desc=[k.upper()], tags=tags)

    # --- land cover
    wc = warp(C.RAW / "esa_worldcover_2021.tif", GRID10, Resampling.nearest, dtype="uint8", nodata=0)
    out["worldcover_10m"] = save("worldcover_10m", wc, GRID10, nodata=0, desc=["ESA WorldCover 2021 class"])
    blocks = wc.reshape(GRID30["height"], 3, GRID30["width"], 3)
    built = (blocks == 50).mean(axis=(1, 3)) * 100
    out["worldcover_builtup_pct_30m"] = save("worldcover_builtup_pct_30m", built.astype("float32"), GRID30,
                                             desc=["WorldCover built-up share of 30 m cell (%)"])
    ndvi30 = np.where(idx["ndvi"] == -9999, np.nan, idx["ndvi"]).reshape(GRID30["height"], 3, GRID30["width"], 3)
    ndvi30 = np.nan_to_num(np.nanmean(ndvi30, axis=(1, 3)), nan=-9999).astype("float32")
    out["s2_ndvi_30m"] = save("s2_ndvi_30m", ndvi30, GRID30, desc=["Mean NDVI aggregated 10->30 m"])
    return out, dict(cop=cop, srtm=srtm, har=har, wc=wc, idx=idx, refl=refl, cloud=cloud, built=built, prof=prof, d=d)


def vectorise(mask, grid, min_area, attrs):
    geoms = [shape(g) for g, v in features.shapes(mask.astype("uint8"), mask=mask, transform=grid["transform"]) if v]
    g = gpd.GeoDataFrame(geometry=geoms, crs=CRS)
    g = g[g.area >= min_area].reset_index(drop=True)
    g["geometry"] = g.simplify(grid["transform"].a / 2)
    for k, v in attrs.items():
        g[k] = v
    g["area_m2"] = g.area.round(1)
    return g


def digitise(R):
    """Create new vector data: raster-to-vector extraction, river transects and GCP candidates."""
    idx, wc = R["idx"], R["wc"]
    # blue iron-sheet roofs also give MNDWI > 0, so pixels under OSM building footprints are excluded
    bld = gpd.read_file(C.GDB, layer="bld_buildings")
    roof = features.rasterize(bld.geometry, (GRID10["height"], GRID10["width"]), transform=GRID10["transform"],
                              all_touched=True).astype(bool)
    water = vectorise(((idx["mndwi"] > 0.0) & (idx["ndvi"] < 0.3) & ~roof) | (wc == 80), GRID10, 200,
                      {"source": "S2 MNDWI > 0 & NDVI < 0.3 outside OSM roofs, or WorldCover=80",
                       "method": "raster-to-vector (rasterio.features.shapes)"})
    water.insert(0, "water_id", np.arange(1, len(water) + 1))
    green = vectorise(idx["ndvi"] > 0.45, GRID10, 1000,
                      {"source": "S2 NDVI > 0.45", "method": "raster-to-vector (rasterio.features.shapes)"})
    green.insert(0, "green_id", np.arange(1, len(green) + 1))
    lc = vectorise(np.isin(wc, [10, 20, 30, 40, 60, 90]), GRID10, 2000,
                   {"source": "WorldCover non-built classes", "method": "raster-to-vector"})
    lc.insert(0, "open_id", np.arange(1, len(lc) + 1))

    # cross-section transects at every reach midpoint, perpendicular to the channel, 300 m each side
    reaches = gpd.read_file(C.GDB, layer="hyd_river_reaches")
    rows = []
    with rasterio.open(RD / "cop_dem_30m.tif") as dem:
        for _, r in reaches.iterrows():
            g = r.geometry
            m = g.interpolate(0.5, normalized=True)
            a, b = g.interpolate(0.45, normalized=True), g.interpolate(0.55, normalized=True)
            dx, dy = b.x - a.x, b.y - a.y
            L = np.hypot(dx, dy) or 1
            nx_, ny_ = -dy / L, dx / L                     # left-bank normal (looking downstream)
            off = np.arange(-C.RIVER_CORRIDOR_M, C.RIVER_CORRIDOR_M + 1, 10)
            xy = [(m.x + o * nx_, m.y + o * ny_) for o in off]
            z = np.array([v[0] for v in dem.sample(xy)], dtype=float)
            z[z == -9999] = np.nan
            imin = int(np.nanargmin(np.where(np.abs(off) <= 100, z, np.nan)))
            rows.append({"transect_id": int(r.reach_id), "reach_id": int(r.reach_id),
                         "chainage_m": round(r.chainage_from_m + r.length_m / 2, 1),
                         "z_channel_m": round(z[len(off) // 2], 2), "z_min_m": round(float(z[imin]), 2),
                         "valley_offset_m": float(off[imin]),
                         "z_left_bank_m": round(float(np.nanmean(z[(off >= -C.RIVER_CORRIDOR_M) & (off <= -250)])), 2),
                         "z_right_bank_m": round(float(np.nanmean(z[off >= 250])), 2) if np.isfinite(z[off >= 250]).any() else None,
                         "profile": json.dumps([None if np.isnan(v) else round(float(v), 2) for v in z]),
                         "geometry": LineString([xy[0], xy[-1]])})
    tr = gpd.GeoDataFrame(rows, crs=CRS)
    tr["relief_m"] = (tr[["z_left_bank_m", "z_right_bank_m"]].min(axis=1) - tr.z_min_m).round(2)

    # ground-control-point candidates: well-spread high-degree junctions of the main road network
    nodes = gpd.read_file(C.GDB, layer="trn_nodes")
    j = nodes[(nodes.degree >= 3)].copy()
    cell = 600
    j["cell"] = (j.geometry.x // cell).astype(int).astype(str) + "_" + (j.geometry.y // cell).astype(int).astype(str)
    gcp = j.sort_values("degree", ascending=False).groupby("cell").head(1).reset_index(drop=True)
    gcp = gcp[["node_id", "degree", "geometry"]]
    gcp.insert(0, "gcp_id", np.arange(1, len(gcp) + 1))
    gcp["source"] = "OSM road junction (trn_nodes, degree >= 3), 1 per 600 m cell"
    return {"dig_water_bodies": water, "dig_green_space": green, "dig_open_land": lc, "dig_river_transects": tr,
            "dig_gcp_candidates": gcp}


def zonal(R):
    """Attach raster values to vector features (raster-vector integration)."""
    b = gpd.read_file(C.GDB, layer="bld_buildings")
    pts = b.geometry.representative_point()
    def sample(name, xy):
        with rasterio.open(RD / f"{name}.tif") as r:
            v = np.array([s[0] for s in r.sample(xy)], dtype=float)
            return np.where(v == r.nodata, np.nan, v)
    xy = list(zip(pts.x, pts.y))
    b["elev_cop_m"] = sample("cop_dem_30m", xy).round(2)
    b["har_m"] = sample("height_above_river_30m", xy).round(2)
    b["slope_deg"] = sample("cop_slope_deg_30m", xy).round(2)
    b["ndvi"] = sample("s2_ndvi_10m", xy).round(3)
    b["wc_class"] = pd.Series(sample("worldcover_10m", xy)).round().astype("Int64")
    b["low_lying"] = b.har_m < 3

    vil = gpd.read_file(C.GDB, layer="adm_villages")
    with rasterio.open(RD / "height_above_river_30m.tif") as r:
        har = r.read(1, masked=True)
    with rasterio.open(RD / "worldcover_builtup_pct_30m.tif") as r:
        bu = r.read(1, masked=True)
    stats = []
    for _, v in vil.iterrows():
        m = features.geometry_mask([v.geometry], har.shape, GRID30["transform"], invert=True, all_touched=True)
        h = har[m].compressed()
        stats.append({"har_mean_m": round(float(h.mean()), 2), "har_min_m": round(float(h.min()), 2),
                      "pct_area_har_lt3m": round(float((h < 3).mean() * 100), 1),
                      "builtup_pct_wc": round(float(bu[m].mean()), 1)})
    vil = pd.concat([vil, pd.DataFrame(stats)], axis=1)
    agg = b.groupby("village_id").agg(n_buildings=("bldg_id", "size"), n_low_lying=("low_lying", "sum")).reset_index()
    vil = vil.merge(agg, on="village_id", how="left").fillna({"n_buildings": 0, "n_low_lying": 0})
    vil[["n_buildings", "n_low_lying"]] = vil[["n_buildings", "n_low_lying"]].astype(int)
    return b, vil


def write_integrated(layers):
    if INTEGRATED.exists():
        INTEGRATED.unlink()
    for name, g in layers.items():
        g.to_file(INTEGRATED, layer=name, driver="GPKG")


def main():
    log = json.loads(LOG.read_text()) if LOG.exists() and os.environ.get("M3_REFETCH") != "1" else acquire()
    rasters, R = integrate(log)
    dig = digitise(R)
    b, vil = zonal(R)
    layers = {"bld_buildings_raster_attrs": b, "adm_villages_stats": vil, **dig}
    write_integrated(layers)
    import m3_docs
    m3_docs.build(log, rasters, R, layers)
    for k, v in layers.items():
        print(f"{k:28s} {len(v):6d}")


if __name__ == "__main__":
    main()
