"""Milestone 5 — Spatial analysis & modeling systems.

1. Buffering, overlay and spatial queries: nested flood zones (50/100/300/500 m) around the Ngong River,
   overlaid with buildings, critical facilities and villages; exposure tables per zone.
2. Raster map algebra and classification: HAND flood classes, built-up pressure index, land-cover hazard
   classes, standing-water detection, combined exposure index — all on the 30 m analysis grid.
3. Terrain analysis: aspect, profile/plan curvature, D8 flow direction, flow accumulation and a wetness
   index (TWI-like), validated against the mapped river.
4. Spatial interpolation and hydrological modelling: IDW water-level scenario surfaces (+0.5/+1/+2 m),
   scenario inundation depths, a weighted hazard raster, and per-building risk inputs.

Reads data/processed/mukuru_clean.gpkg (Milestone 4) and data/processed/rasters/*.tif (Milestone 3).
Writes new rasters into data/processed/rasters/ and data/processed/mukuru_analysis.gpkg.
"""
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.transform import from_origin
from scipy import ndimage

import config as C
from m3_raster_data import GRID30, GRID10, RD, save

CRS = C.CRS_ANALYSIS
CLEAN = C.CLEAN_GDB
ANALYSIS_GPKG = C.PROCESSED / "mukuru_analysis.gpkg"
OUT = {}

ZONE_DISTANCES = [50, 100, 300, 500]
SCENARIO_RISES = [0.5, 1.0, 2.0]
HAND_BANDS = [(0, 3, 1, "< 3 m — likely inundated"), (3, 6, 2, "3–6 m — possible in severe events"),
              (6, 15, 3, "6–15 m — low"), (15, np.inf, 4, "> 15 m — minimal")]


def read_raster(name, grid=GRID30):
    """name is the full tif stem, e.g. 'height_above_river_30m'."""
    with rasterio.open(RD / f"{name}.tif") as r:
        return r.read(1).astype("float32")


def sample_at(gdf, name):
    """Sample a 30 m raster at each feature's representative point."""
    pts = gdf.geometry.representative_point()
    with rasterio.open(RD / f"{name}.tif") as r:
        v = np.array([s[0] for s in r.sample(zip(pts.x, pts.y))], dtype=float)
        return np.where(v == r.nodata, np.nan, v)


# =========================================================== 1. buffers, overlay, queries
def flood_zones():
    river = gpd.read_file(CLEAN, layer="hyd_river")
    bld = gpd.read_file(CLEAN, layer="bld_buildings")
    fac = gpd.read_file(CLEAN, layer="fac_facilities")
    vil = gpd.read_file(CLEAN, layer="adm_villages")
    crit = fac[fac.amenity.isin(["school", "hospital", "clinic"])].copy()

    zones, prev = [], None
    for d in ZONE_DISTANCES:
        buf = river.union_all().buffer(d)
        ring = buf.difference(prev) if prev is not None else buf
        g = gpd.GeoDataFrame({"zone_id": len(zones) + 1, "dist_m": d,
                              "zone_label": f"0–{d} m" if prev is None else f"{ZONE_DISTANCES[len(zones)-1]}–{d} m",
                              "dist_min_m": 0 if prev is None else ZONE_DISTANCES[len(zones) - 1],
                              "geometry": [ring] if not ring.is_empty else []}, crs=CRS)
        zones.append(g); prev = buf
    zones = gpd.GeoDataFrame(pd.concat(zones, ignore_index=True), crs=CRS)
    zones["area_km2"] = (zones.area / 1e6).round(4)

    # overlay: assign each building / critical facility to its zone by dist_river_m
    def zone_of(dist):
        for d in ZONE_DISTANCES:
            if dist <= d:
                return int(zones[zones.dist_m == d].zone_id.iloc[0])
        return np.nan
    b_zone = bld.dist_river_m.map(zone_of)
    f_zone = crit.dist_river_m.map(zone_of)

    rows = []
    for _, z in zones.iterrows():
        zid = z.zone_id
        bb = bld[b_zone == zid]
        rows.append({"zone_id": zid, "zone_label": z.zone_label, "dist_min_m": z.dist_min_m, "dist_max_m": z.dist_m,
                     "area_km2": z.area_km2, "n_buildings": len(bb),
                     "roof_area_m2": round(bb.area_m2.sum(), 0), "n_low_lying": int((bb.har_m < 3).sum()),
                     "n_critical_facilities": int((f_zone == zid).sum())})
    # village overlap share per zone
    for _, v in vil.iterrows():
        for _, z in zones.iterrows():
            inter = v.geometry.intersection(z.geometry).area
            if inter > 0:
                rows.append({"zone_id": int(z.zone_id), "zone_label": z.zone_label, "village_id": int(v.village_id),
                             "village": v["name"], "share_pct": round(inter / v.geometry.area * 100, 1)})
    expo = pd.DataFrame(rows)
    OUT["zones"] = zones; OUT["exposure"] = expo
    return zones, expo


# =========================================================== 2. raster map algebra & classification
def raster_products():
    har = read_raster("height_above_river_30m")
    dem = read_raster("cop_dem_30m")
    slope = read_raster("cop_slope_deg_30m")
    built = read_raster("worldcover_builtup_pct_30m")
    ndvi = read_raster("s2_ndvi_30m")
    dist_path = C.PROCESSED / "dist_river_m_30m.tif"
    dist = None
    if dist_path.exists():
        with rasterio.open(dist_path) as r:
            dist = r.read(1).astype("float32")
    else:
        dist = None

    valid = (har != -9999) & np.isfinite(har)
    # HAND flood classes (wide bands per M4 accuracy guidance)
    fc = np.zeros(har.shape, dtype="uint8")
    for lo, hi, code, _lab in HAND_BANDS:
        fc[(har >= lo) & (har < hi) & valid] = code
    fc[~valid] = 0
    OUT["hand_bands"] = pd.DataFrame([{"class": c, "har_min_m": lo, "har_max_m": None if np.isinf(hi) else hi,
                                       "label": lab} for lo, hi, c, lab in HAND_BANDS])
    save("m5_flood_class_30m", fc, GRID30, nodata=0,
         desc=["Flood exposure class from HAND: 1=<3m, 2=3-6m, 3=6-15m, 4=>15m, 0=nodata"])

    # built-up pressure: paved/built share penalised by lack of vegetation
    ndvi_c = np.clip(np.where(ndvi == -9999, np.nan, ndvi), 0, 1)
    pressure = np.where(valid, built / 100.0 * (1.0 - np.nan_to_num(ndvi_c, nan=0.5)), -9999).astype("float32")
    pressure[pressure < 0] = 0
    save("m5_builtup_pressure_30m", pressure, GRID30, desc=["Built-up share x (1 - NDVI): 0-1 pressure index"])

    # standing water / wet areas from MNDWI + NDVI at 10 m, aggregated flag to 30 m
    mndwi = read_raster("s2_mndwi_10m", GRID10)
    ndvi10 = read_raster("s2_ndvi_10m", GRID10)
    wet = ((mndwi > 0.0) & (ndvi10 < 0.3)).astype("uint8")
    save("m5_standing_water_10m", wet, GRID10, nodata=0, desc=["1 = MNDWI > 0 and NDVI < 0.3 (standing water / wet ground)"])
    wet30 = wet.reshape(GRID30["height"], 3, GRID30["width"], 3).mean(axis=(1, 3))
    save("m5_wet_fraction_30m", wet30.astype("float32"), GRID30, desc=["Share of 10 m cells flagged wet per 30 m cell"])

    # dominant hazard-relevant land-cover group per 30 m cell
    wc = read_raster("worldcover_10m", GRID10).astype(int)
    wc30 = wc.reshape(GRID30["height"], 3, GRID30["width"], 3)
    classes = {80: 5, 50: 4, 60: 3, 40: 2, 30: 1, 10: 1, 20: 1}  # water, built, bare, crop, veg
    shares = {c: (wc30 == c).mean(axis=(1, 3)) for c in classes}
    dom = np.zeros((GRID30["height"], GRID30["width"]), dtype="uint8")
    best = np.zeros_like(dom, dtype=float)
    for c, s in shares.items():
        m = s > best
        dom[m] = classes[c]; best[m] = s[m]
    save("m5_landcover_group_30m", dom, GRID30, nodata=0,
         desc=["Dominant land-cover group: 1=vegetation, 2=cropland, 3=bare/sparse, 4=built-up, 5=water"])

    # combined exposure index 0-100: low HAND + close to river + flat + built-up + wet
    def norm(a, lo, hi):
        return np.clip((a - lo) / (hi - lo), 0, 1)
    har_score = np.where(valid, np.clip((15 - har) / 15, 0, 1), 0)
    if dist is not None:
        close = 1 - np.clip(np.where(dist == -9999, np.nan, dist) / 500, 0, 1)   # 1 at river -> 0 far away
    else:
        close = np.clip(1 / (1 + har), 0, 1)
    flat_score = np.clip(1 - slope / 10, 0, 1)
    idx = (0.40 * har_score + 0.25 * np.nan_to_num(close, nan=0) +
           0.15 * flat_score + 0.20 * np.nan_to_num(pressure, nan=0))
    idx = np.where(valid, np.clip(idx, 0, 1) * 100, -9999).astype("float32")
    save("m5_exposure_index_30m", idx, GRID30, desc=["Combined exposure index 0-100 (HAND, distance, slope, built-up)"])
    OUT["rasters"] = {"har": har, "dem": dem, "slope": slope, "built": built, "ndvi": ndvi, "dist": dist,
                      "pressure": pressure, "wet30": wet30, "fc": fc, "exposure": idx}
    return OUT["rasters"]


# =========================================================== 3. terrain analysis
def flow_accumulation(z, cell=30.0):
    """D8 steepest-descent flow routing on the 30 m grid; returns receiver counts and direction codes."""
    H, W = z.shape
    zpad = np.pad(z, 1, constant_values=np.nan)
    # 8 neighbours: (dr, dc, dist_factor)
    dirs = [(-1, -1, np.sqrt(2)), (-1, 0, 1), (-1, 1, np.sqrt(2)), (0, -1, 1),
            (0, 1, 1), (1, -1, np.sqrt(2)), (1, 0, 1), (1, 1, np.sqrt(2))]
    best_drop = np.full(z.shape, -np.inf)
    receiver = np.full(z.shape, -1, dtype=np.int64)   # flat index of downslope cell
    for k, (dr, dc, f) in enumerate(dirs):
        zn = zpad[1 + dr:1 + dr + H, 1 + dc:1 + dc + W]
        drop = (z - zn) / (cell * f)
        m = drop > best_drop
        best_drop[m] = drop[m]
        rr = np.arange(H)[:, None] * W + np.arange(W)[None, :]
        nr = np.clip(np.arange(H)[:, None] + dr, 0, H - 1) * W + np.clip(np.arange(W)[None, :] + dc, 0, W - 1)
        receiver[m] = nr[m]
    receiver[~np.isfinite(best_drop) | (best_drop <= 0)] = -1
    accum = np.ones(z.shape, dtype=np.float64)
    order = np.argsort(z.ravel())[::-1]                 # highest first
    for idx in order:
        r = receiver.ravel()[idx]
        if r >= 0:
            accum.ravel()[r] += accum.ravel()[idx]
    fdir = np.full(z.shape, -1, dtype=np.int8)
    # recover direction code of chosen receiver
    rr = np.arange(H)[:, None] * W + np.arange(W)[None, :]
    rec_flat = receiver.ravel()
    for k, (dr, dc, _f) in enumerate(dirs):
        nr = np.clip(np.arange(H)[:, None] + dr, 0, H - 1) * W + np.clip(np.arange(W)[None, :] + dc, 0, W - 1)
        m = (rec_flat == nr.ravel())
        fdir.ravel()[m] = k
    return accum, fdir


def terrain_analysis():
    z = OUT["rasters"]["dem"] if OUT.get("rasters") else read_raster("cop_dem_30m")
    z = np.where(z == -9999, np.nan, z)
    cell = 30.0
    gy, gx = np.gradient(np.nan_to_num(z, nan=np.nanmean(z)), cell)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    slope[~np.isfinite(z)] = -9999
    save("cop_slope_deg_30m", np.nan_to_num(slope, nan=-9999).astype("float32"), GRID30,
         desc=["Slope from Copernicus DEM (degrees) — recomputed M5"])

    # aspect: downslope azimuth, 0=N 90=E (gy is d/drow=south, so north component = -gy)
    aspect = (np.degrees(np.arctan2(gx, -gy)) + 360) % 360
    aspect[slope == -9999] = -9999
    save("cop_aspect_deg_30m", np.nan_to_num(aspect, nan=-9999).astype("float32"), GRID30,
         desc=["Aspect: downslope azimuth degrees clockwise from north"])

    z0 = np.nan_to_num(z, nan=np.nanmean(z))
    zx = np.gradient(z0, cell, axis=1); zy = np.gradient(z0, cell, axis=0)
    zxx = np.gradient(zx, cell, axis=1); zyy = np.gradient(zy, cell, axis=0); zxy = np.gradient(zx, cell, axis=0)
    p2 = zx ** 2 + zy ** 2
    with np.errstate(divide="ignore", invalid="ignore"):
        prof = -(zxx * zx ** 2 + 2 * zxy * zx * zy + zyy * zy ** 2) / np.power(p2, 1.5)
        plan = -(zxx * zy ** 2 - 2 * zxy * zx * zy + zyy * zx ** 2) / np.power(p2, 1.5)
    prof = np.where(p2 > 1e-6, prof, 0); plan = np.where(p2 > 1e-6, plan, 0)
    for name, arr in (("cop_curv_profile_30m", prof), ("cop_curv_plan_30m", plan)):
        a = np.nan_to_num(arr, nan=-9999).astype("float32"); a[slope == -9999] = -9999
        save(name, a, GRID30, desc=["Terrain curvature 1/m (negative=concave, positive=convex)"])

    accum, fdir = flow_accumulation(np.nan_to_num(z, nan=np.nanmax(z)))
    accum_m2 = accum * cell * cell
    save("flow_accum_30m", np.log1p(accum_m2).astype("float32"), GRID30,
         desc=["Log10(1+upstream contributing area m2) from D8 flow routing"])
    save("flow_dir_d8_30m", fdir.astype("int8"), GRID30, nodata=-1,
         desc=["D8 flow direction code 0-7 (N,NE,E,SE,S,SW,W,NW)"])

    # wetness index: ln(upslope area / tan slope); slope floored to avoid div/0
    tan_s = np.tan(np.radians(np.clip(np.nan_to_num(slope, nan=0), 0.1, 60)))
    twi = np.log(accum_m2 / tan_s)
    twi[slope == -9999] = -9999
    save("m5_twi_30m", np.clip(np.nan_to_num(twi, nan=-9999), -10, 30).astype("float32"), GRID30,
         desc=["Topographic wetness index ln(a/tan b), a=contributing area m2"])

    # validation: do high-accumulation cells coincide with the mapped river?
    river = gpd.read_file(CLEAN, layer="hyd_river")
    riv_mask = features_mask(river)
    q = np.nanpercentile(accum_m2[riv_mask], 90) if riv_mask.any() else np.nan
    OUT["terrain"] = {"river_cells": int(riv_mask.sum()), "accum_p90": q,
                      "river_mean_logaccum": float(np.log1p(accum_m2[riv_mask]).mean()) if riv_mask.any() else np.nan,
                      "all_mean_logaccum": float(np.log1p(accum_m2).mean())}
    OUT["rasters"].update(slope=slope, aspect=aspect, accum=accum_m2, twi=twi, fdir=fdir)
    return OUT["terrain"]


def features_mask(gdf):
    from rasterio.features import geometry_mask
    return geometry_mask(list(gdf.geometry), (GRID30["height"], GRID30["width"]),
                         GRID30["transform"], invert=True, all_touched=True)


# =========================================================== 4. interpolation & hydrological model
def scenarios_and_hazard():
    har = OUT["rasters"]["har"]; valid = (har != -9999) & np.isfinite(har)
    # scenario inundation depth = max(0, rise - HAND); 0 = dry
    for h in SCENARIO_RISES:
        depth = np.where(valid, np.clip(h - har, 0, None), -9999).astype("float32")
        save(f"inund_scen_p{int(h*10):02d}m_30m", depth, GRID30,
             desc=[f"Modelled inundation depth (m) for +{h} m river level rise; 0=dry"])
        OUT.setdefault("scen", {})[h] = depth

    # weighted hazard raster 0-100 (weights documented in report)
    R = OUT["rasters"]
    har_score = np.where(valid, np.clip((15 - har) / 15, 0, 1), 0)
    loga = np.log1p(np.where(np.isfinite(R["accum"]), R["accum"], 0))
    a_score = np.clip(loga / np.nanpercentile(loga[valid], 99), 0, 1)
    twi_n = np.clip((R["twi"] - np.nanpercentile(R["twi"][valid], 5)) /
                    (np.nanpercentile(R["twi"][valid], 95) - np.nanpercentile(R["twi"][valid], 5)), 0, 1)
    wet_n = np.clip(R["wet30"] / max(R["wet30"].max(), 1e-6), 0, 1)
    haz = (0.35 * har_score + 0.25 * a_score + 0.20 * twi_n + 0.20 * wet_n)
    haz = np.where(valid, np.clip(haz, 0, 1) * 100, -9999).astype("float32")
    save("m5_hazard_index_30m", haz, GRID30,
         desc=["Hazard index 0-100 = .35 HAND + .25 flow accum + .20 TWI + .20 wet fraction"])
    OUT["rasters"]["hazard"] = haz
    OUT["weights"] = {"hazard": {"hand": 0.35, "flow_accum": 0.25, "twi": 0.20, "wet_fraction": 0.20},
                      "exposure_index": {"hand": 0.40, "distance": 0.25, "slope": 0.15, "builtup_pressure": 0.20}}

    # per-building risk inputs: sample every derived raster at building points
    b = gpd.read_file(CLEAN, layer="bld_buildings")
    xy = list(zip(b.geometry.representative_point().x, b.geometry.representative_point().y))
    def samp(name):
        with rasterio.open(RD / f"{name}.tif") as r:
            v = np.array([s[0] for s in r.sample(xy)], dtype=float)
            return np.where(v == r.nodata, np.nan, v)
    b["flood_class"] = samp("m5_flood_class_30m")
    b["twi"] = samp("m5_twi_30m")
    b["log_flow_accum"] = samp("flow_accum_30m")
    b["hazard_index"] = samp("m5_hazard_index_30m")
    b["exposure_index"] = samp("m5_exposure_index_30m")
    for h in SCENARIO_RISES:
        b[f"inund_depth_p{int(h*10):02d}m"] = samp(f"inund_scen_p{int(h*10):02d}m_30m")
    b["inund_any"] = (b[[f"inund_depth_p{int(h*10):02d}m" for h in SCENARIO_RISES]] > 0).any(axis=1)
    b["inund_1m"] = b["inund_depth_p10m"] > 0
    OUT["bld_inputs"] = b
    return b


# =========================================================== 5. hydro metrics per village / reach
def hydro_metrics():
    vil = gpd.read_file(CLEAN, layer="adm_villages")
    reaches = gpd.read_file(CLEAN, layer="hyd_river_reaches")
    R = OUT["rasters"]
    def zonal_mean(gdf, arr, stat="mean"):
        from rasterio.features import geometry_mask
        out = []
        for _, g in gdf.iterrows():
            m = geometry_mask([g.geometry], arr.shape, GRID30["transform"], invert=True, all_touched=True)
            v = arr[m]
            v = v[np.isfinite(v) & (v != -9999)]
            out.append(float(getattr(np, stat)(v)) if len(v) else np.nan)
        return np.array(out)
    vil = vil.copy()
    vil["mean_slope_deg"] = zonal_mean(vil, R["slope"]).round(2)
    vil["mean_twi"] = zonal_mean(vil, R["twi"]).round(2)
    vil["mean_hazard"] = zonal_mean(vil, R["hazard"]).round(1)
    vil["mean_builtup_pct"] = zonal_mean(vil, R["built"]).round(1)
    # upstream area at each reach midpoint (proxy for flood wave size)
    mids = [g.interpolate(0.5, normalized=True) for g in reaches.geometry]
    inv = ~GRID30["transform"]
    rc = np.array([[int(v) for v in inv * (p.x, p.y)][::-1] for p in mids])
    reaches = reaches.copy()
    reaches["upstream_area_km2"] = [round(float(R["accum"][r, c] / 1e6), 3) if 0 <= r < R["accum"].shape[0] and 0 <= c < R["accum"].shape[1] else np.nan
                                   for r, c in rc]
    OUT["vil_metrics"], OUT["reach_metrics"] = vil, reaches
    return vil, reaches


# =========================================================== write analysis geodatabase
def write_gpkg():
    if ANALYSIS_GPKG.exists():
        ANALYSIS_GPKG.unlink()
    layers = {"flood_zones": OUT["zones"], "bld_risk_inputs": OUT["bld_inputs"],
              "adm_villages_metrics": OUT["vil_metrics"], "hyd_reach_metrics": OUT["reach_metrics"]}
    for name, g in layers.items():
        g.to_file(ANALYSIS_GPKG, layer=name, driver="GPKG", layer_options={"FID": "fid", "SPATIAL_INDEX": "YES"})
    import sqlite3
    con = sqlite3.connect(ANALYSIS_GPKG)
    for t in ("hand_bands", "model_weights", "exposure_by_zone", "hydro_notes"):
        if t == "hand_bands":
            df = OUT["hand_bands"]
        elif t == "model_weights":
            import json
            df = pd.DataFrame([{"model": k, "weights_json": json.dumps(v)} for k, v in OUT["weights"].items()])
        elif t == "exposure_by_zone":
            df = OUT["exposure"].drop(columns=["geometry"], errors="ignore")
        else:
            df = pd.DataFrame([{"note": "HAND-based proxy model; no gauge data. Scenario rises are assumptions, "
                                       "not measurements. See M5 report."}])
        df.to_sql(t, con, index=False, if_exists="replace")
        con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier) VALUES (?, 'attributes', ?)",
                    (t, t))
    con.commit(); con.close()


def main():
    flood_zones()
    raster_products()
    terrain_analysis()
    scenarios_and_hazard()
    hydro_metrics()
    write_gpkg()
    print(OUT["terrain"])
    print(OUT["exposure"].head(12).to_string(index=False))
    print(f"analysis geodatabase -> {ANALYSIS_GPKG}")


if __name__ == "__main__":
    main()
