"""Milestone 4 — Spatial transformation & data quality systems.

1. Georeferencing: an unreferenced 'scanned map' is georeferenced with ground control points (GCPs); polynomial
   orders 1-3 are fitted and assessed with independent check points (RMSE).
2. Coordinate transformation: WGS 84 <-> Arc 1960 (datum shift, method spread, round-trip error, exposure impact),
   map projection distortion (UTM scale factor, geodesic vs planar lengths/areas), vertical datums (EGM96/EGM2008).
3. Accuracy assessment: DEM vertical comparison, OSM-vs-Sentinel-2 positional offset, WorldCover-vs-OSM thematic
   agreement, completeness and attribute accuracy.
4. Validation & cleaning -> data/processed/mukuru_clean.gpkg with attribute joins, relates (GeoPackage Related
   Tables extension), SQL views, QA tables and raster coverages.
"""
import json
import sqlite3

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pyproj
import rasterio
from pyproj import Geod, Transformer
from pyproj.transformer import TransformerGroup
from rasterio import features
from rasterio.transform import from_origin
from scipy import ndimage, optimize
from shapely.geometry import LineString, Point
from shapely.ops import transform as shp_transform

import config as C
import m2_vector_model as M2
from m3_raster_data import GRID10, GRID30, INTEGRATED

CRS = C.CRS_ANALYSIS
RD = C.RASTER_DIR
GEO = C.PROCESSED / "georef"
RNG = np.random.default_rng(42)
OUT = {}   # results consumed by m4_docs


# =========================================================== 1. georeferencing
def poly_terms(u, v, order):
    t = [np.ones_like(u)]
    for n in range(1, order + 1):
        for i in range(n + 1):
            t.append(u ** (n - i) * v ** i)
    return np.column_stack(t)


def fit_poly(u, v, x, y, order):
    A = poly_terms(u, v, order)
    cx, *_ = np.linalg.lstsq(A, x, rcond=None)
    cy, *_ = np.linalg.lstsq(A, y, rcond=None)
    return cx, cy


def apply_poly(c, u, v, order):
    A = poly_terms(np.atleast_1d(u).astype(float), np.atleast_1d(v).astype(float), order)
    return A @ c[0], A @ c[1]


def georeference():
    """Controlled experiment: distort the Sentinel-2 image with a known non-linear 'scan' model, digitise GCPs
    with pixel noise, fit polynomial transforms and measure the error against the known truth."""
    GEO.mkdir(parents=True, exist_ok=True)
    with rasterio.open(RD / "s2_l2a_reflectance_10m.tif") as r:
        refl = r.read([3, 2, 1]).astype(float)
    rgb = np.stack([np.clip((b - np.percentile(b, 2)) / (np.percentile(b, 98) - np.percentile(b, 2)), 0, 1) for b in refl])
    H, W = rgb.shape[1:]
    # 'scan' model F: scan pixel (u, v) -> true 10 m grid pixel (c, r): rotation 7 deg, 1.6x scan resolution,
    # shear and a gentle quadratic paper distortion
    th, s = np.radians(7), 1 / 1.6
    SU, SV = 950, 640
    def F(u, v):
        uc, vc = u - SU / 2, v - SV / 2
        c = W / 2 + s * (np.cos(th) * uc - np.sin(th) * vc) + 0.02 * vc + 1.2e-4 * uc ** 2 * s
        r = H / 2 + s * (np.sin(th) * uc + np.cos(th) * vc) + 8e-5 * uc * vc * s
        return c, r
    vv, uu = np.mgrid[0:SV, 0:SU].astype(float)
    cc, rr = F(uu, vv)
    scan = np.stack([ndimage.map_coordinates(b, [rr - 0.5, cc - 0.5], order=1, cval=1.0) for b in rgb])
    import matplotlib.pyplot as plt
    plt.imsave(GEO / "scan_unreferenced.png", np.moveaxis(scan, 0, -1))

    gcp = gpd.read_file(INTEGRATED, layer="dig_gcp_candidates")
    T = GRID10["transform"]
    rows = []
    for _, g in gcp.iterrows():
        ct, rt = (g.geometry.x - T.c) / 10, (T.f - g.geometry.y) / 10
        sol = optimize.least_squares(lambda p: np.subtract(F(p[0], p[1]), (ct, rt)), x0=[SU / 2, SV / 2])
        u, v = sol.x
        if 5 < u < SU - 5 and 5 < v < SV - 5 and sol.cost < 1e-8:
            rows.append({"gcp_id": int(g.gcp_id), "X": g.geometry.x, "Y": g.geometry.y, "u_true": u, "v_true": v})
    G = pd.DataFrame(rows)
    sigma = 0.7
    G["u"] = G.u_true + RNG.normal(0, sigma, len(G))
    G["v"] = G.v_true + RNG.normal(0, sigma, len(G))
    G["role"] = np.where(RNG.random(len(G)) < 0.6, "control", "check")
    ctl, chk = G[G.role == "control"], G[G.role == "check"]

    res = []
    for order in (1, 2, 3):
        c = fit_poly(ctl.u.values, ctl.v.values, ctl.X.values, ctl.Y.values, order)
        for name, d in (("control", ctl), ("check", chk)):
            x, y = apply_poly(c, d.u.values, d.v.values, order)
            e = np.hypot(x - d.X, y - d.Y)
            res.append({"order": order, "set": name, "n": len(d), "coefficients": poly_terms(np.zeros(1), np.zeros(1), order).shape[1],
                        "rmse_x_m": np.sqrt(np.mean((x - d.X) ** 2)), "rmse_y_m": np.sqrt(np.mean((y - d.Y) ** 2)),
                        "rmse_m": np.sqrt(np.mean(e ** 2)), "max_m": e.max()})
        G.loc[G.role.isin(["control", "check"]), f"res_m_o{order}"] = np.hypot(
            *(np.subtract(apply_poly(c, G.u.values, G.v.values, order), (G.X.values, G.Y.values))))
    res = pd.DataFrame(res)
    best = int(res[res.set == "check"].sort_values("rmse_m").iloc[0].order)

    # warp: inverse polynomial world -> scan for every output pixel (what GDAL's GCP transformer does)
    ci = fit_poly(ctl.X.values, ctl.Y.values, ctl.u.values, ctl.v.values, best)
    ys, xs = np.mgrid[0:GRID10["height"], 0:GRID10["width"]]
    X, Y = T.c + (xs + 0.5) * 10, T.f - (ys + 0.5) * 10
    u, v = apply_poly(ci, X.ravel(), Y.ravel(), best)
    out = np.stack([ndimage.map_coordinates(b, [v.reshape(X.shape) - 0.5, u.reshape(X.shape) - 0.5], order=1, cval=np.nan)
                    for b in scan])
    with rasterio.open(GEO / f"scan_georeferenced_poly{best}.tif", "w", driver="GTiff", width=GRID10["width"],
                       height=GRID10["height"], count=3, dtype="float32", crs=CRS, transform=T, nodata=np.nan,
                       compress="deflate") as d:
        d.write(out.astype("float32"))
    valid = np.isfinite(out).all(axis=0)
    img_rmse = float(np.sqrt(np.nanmean((out - rgb)[:, valid] ** 2)))
    # QGIS Georeferencer GCP file (pixel y is negative in QGIS convention)
    with open(GEO / "scan_unreferenced.png.points", "w") as f:
        f.write(f"#CRS: {pyproj.CRS(CRS).to_wkt()}\nmapX,mapY,sourceX,sourceY,enable,dX,dY,residual\n")
        for _, g in ctl.iterrows():
            f.write(f"{g.X:.3f},{g.Y:.3f},{g.u:.3f},{-g.v:.3f},1,0,0,0\n")
    G.to_csv(GEO / "gcps.csv", index=False)
    OUT["georef"] = dict(gcps=G, results=res, best=best, sigma_px=sigma, scan_px_m=10 * s, scan_shape=(SU, SV),
                         img_rmse=img_rmse, valid_pct=float(valid.mean() * 100), rot_deg=7)


# =========================================================== 2. coordinate transformation
def transformations(b, river, aoi, edges):
    pyproj.network.set_network_enabled(True)
    t_res = {}
    tg = TransformerGroup("EPSG:4210", "EPSG:4326", always_xy=True)
    ops = pd.DataFrame([{"operation": t.description.replace("axis order change (2D) + ", "").replace(" + axis order change (2D)", ""),
                         "accuracy_m": t.accuracy, "area_of_use": t.area_of_use.name} for t in tg.transformers])
    t_res["ops"] = ops
    pts = b.geometry.representative_point()
    x, y = pts.x.values, pts.y.values
    tg2 = TransformerGroup(CRS, "EPSG:21037", always_xy=True)
    comp = []
    outs = {}
    for t in tg2.transformers:
        if t.accuracy < 0:
            continue
        e, n = t.transform(x, y)
        nm = t.description.split("Inverse of ")[-1].split(" +")[0]
        outs[nm] = (e, n)
        dE, dN = e - x, n - y
        comp.append({"operation": nm, "accuracy_m": t.accuracy, "mean_dE_m": dE.mean(), "mean_dN_m": dN.mean(),
                     "shift_m": np.hypot(dE, dN).mean(), "shift_range_m": np.ptp(np.hypot(dE, dN))})
    comp = pd.DataFrame(comp)
    best = Transformer.from_crs(CRS, "EPSG:21037", always_xy=True)
    e, n = best.transform(x, y)
    xb, yb = best.transform(e, n, direction="INVERSE")
    t_res["best_op"] = best.description.replace("Inverse of UTM zone 37S + ", "").replace(" + UTM zone 37S", "")
    t_res["roundtrip_max_m"] = float(np.hypot(xb - x, yb - y).max())
    allE = np.array([v[0] for v in outs.values()]); allN = np.array([v[1] for v in outs.values()])
    t_res["method_spread_m"] = float(np.hypot(np.ptp(allE, axis=0), np.ptp(allN, axis=0)).max())
    t_res["comparison"] = comp
    # datum blunder: Arc 1960 grid coordinates mistakenly read as WGS 84 UTM 37S
    dE, dN = (e - x).mean(), (n - y).mean()
    corr = river.buffer(C.RIVER_CORRIDOR_M).union_all()
    shifted = pts.translate(dE, dN)
    inside0, inside1 = pts.within(corr), shifted.within(corr)
    t_res["blunder"] = dict(dE=dE, dN=dN, shift=np.hypot(dE, dN), in0=int(inside0.sum()), in1=int(inside1.sum()),
                            changed=int((inside0 != inside1).sum()), n=len(pts))
    # projection distortion
    to_geo = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    lon, lat = (float(v) for v in to_geo.transform(aoi.centroid.x.iloc[0], aoi.centroid.y.iloc[0]))
    fct = pyproj.Proj(CRS).get_factors(lon, lat)
    f3857 = pyproj.Proj("EPSG:3857").get_factors(lon, lat)
    t_res["factors"] = {k: float(v) for k, v in dict(
        lon=lon, lat=lat, k=fct.meridional_scale, h=fct.parallel_scale, conv=fct.meridian_convergence,
        areal=fct.areal_scale, k3857=f3857.meridional_scale, areal3857=f3857.areal_scale).items()}
    geod = Geod(ellps="WGS84")
    def glen(g):
        return geod.geometry_length(shp_transform(lambda a, b_: to_geo.transform(a, b_), g))
    def garea(g):
        return abs(geod.geometry_area_perimeter(shp_transform(lambda a, b_: to_geo.transform(a, b_), g))[0])
    rv = river.geometry.iloc[0]
    net = edges.union_all()
    a_geo = aoi.to_crs(4326).geometry.iloc[0]
    rows = [("Ngong River length (m)", rv.length, glen(rv), river.to_crs(3857).length.iloc[0]),
            ("Road network length (m)", edges.length.sum(), glen(net), edges.to_crs(3857).length.sum()),
            ("AOI area (km²)", aoi.area.iloc[0] / 1e6, garea(aoi.geometry.iloc[0]) / 1e6, aoi.to_crs(3857).area.iloc[0] / 1e6),
            ("300 m corridor area (km²)", corr.area / 1e6, garea(corr) / 1e6,
             gpd.GeoSeries([corr], crs=CRS).to_crs(3857).area.iloc[0] / 1e6),
            ("AOI area in degrees² (EPSG:4326, meaningless)", np.nan, np.nan, a_geo.area)]
    dist = pd.DataFrame(rows, columns=["quantity", "UTM 37S (EPSG:32737)", "geodesic (WGS 84 ellipsoid)", "Web Mercator (EPSG:3857)"])
    dist["UTM error %"] = (dist.iloc[:, 1] / dist.iloc[:, 2] - 1) * 100
    dist["Mercator error %"] = (dist.iloc[:, 3] / dist.iloc[:, 2] - 1) * 100
    t_res["distortion"] = dist
    # vertical datums
    try:
        g08 = Transformer.from_crs("EPSG:4979", "EPSG:4326+3855", always_xy=True).transform(lon, lat, 0)[2]
        g96 = Transformer.from_crs("EPSG:4979", "EPSG:4326+5773", always_xy=True).transform(lon, lat, 0)[2]
        t_res["geoid"] = dict(N08=-g08, N96=-g96, diff=(-g08) - (-g96))
    except Exception as ex:  # noqa: BLE001
        t_res["geoid"] = dict(error=str(ex))
    # coordinate transformation pipeline actually used for all data (WGS84 geographic -> UTM 37S)
    t_res["pipeline"] = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).to_proj4()
    t_res["sample"] = pd.DataFrame({
        "point": ["AOI centre", "AOI SW", "AOI NE"],
        "lon": [lon, C.AOI_BBOX[0], C.AOI_BBOX[2]], "lat": [lat, C.AOI_BBOX[1], C.AOI_BBOX[3]]})
    s = t_res["sample"]
    s["E_32737"], s["N_32737"] = Transformer.from_crs(4326, CRS, always_xy=True).transform(s.lon, s.lat)
    s["E_21037"], s["N_21037"] = Transformer.from_crs(4326, 21037, always_xy=True).transform(s.lon, s.lat)
    s["E_3857"], s["N_3857"] = Transformer.from_crs(4326, 3857, always_xy=True).transform(s.lon, s.lat)
    shift_vec = pd.DataFrame({"x": x[::150], "y": y[::150], "dE": (e - x)[::150], "dN": (n - y)[::150]})
    t_res["shift_vectors"] = shift_vec
    OUT["transform"] = t_res


# =========================================================== 3. accuracy assessment
def read(name):
    with rasterio.open(RD / f"{name}.tif") as r:
        return r.read(1, masked=True).astype(float).filled(np.nan)


def stats(d):
    d = d[np.isfinite(d)]
    return dict(n=d.size, mean=d.mean(), sd=d.std(), rmse=np.sqrt(np.mean(d ** 2)),
                nmad=1.4826 * np.median(np.abs(d - np.median(d))), le90=np.percentile(np.abs(d), 90))


def accuracy(b, lu, river):
    acc = {}
    cop, srtm = read("cop_dem_30m"), read("dem_diff_cop_minus_srtm_30m")
    diff = srtm
    wc = read("worldcover_10m")
    wc30 = ndimage.generic_filter if False else None  # noqa: F841
    blocks = wc.reshape(GRID30["height"], 3, GRID30["width"], 3)
    built = (blocks == 50).mean(axis=(1, 3))
    rows = [{"stratum": "all cells", **stats(diff)},
            {"stratum": "built-up ≥ 2/3 (WorldCover)", **stats(diff[built >= 2 / 3])},
            {"stratum": "non-built ≥ 2/3 (WorldCover)", **stats(diff[built <= 1 / 3])}]
    acc["dem"] = pd.DataFrame(rows)
    acc["dem_hist"] = diff[np.isfinite(diff)]
    # hydrological consistency: share of 10 m centreline steps where DEM rises downstream by > 0.5 m
    from shapely.ops import linemerge
    main = linemerge(gpd.read_file(C.GDB, layer="hyd_river_reaches").union_all())
    d = np.arange(0, main.length, 10)
    xy = [(p.x, p.y) for p in (main.interpolate(v) for v in d)]
    hc = []
    for name, path in (("Copernicus GLO-30", RD / "cop_dem_30m.tif"), ("SRTM (Terrain Tiles)", C.DEM_UTM)):
        with rasterio.open(path) as r:
            z = np.array([v[0] for v in r.sample(xy)])
        rise = np.diff(z) > 0.5
        hc.append({"dem": name, "samples": len(z), "uphill_steps_pct": rise.mean() * 100,
                   "max_rise_m": np.diff(z).max(), "drop_total_m": z[0] - z[-1]})
    acc["hydro"] = pd.DataFrame(hc)

    # OSM vs Sentinel-2 relative positional offset (cross-correlation of footprints with NDBI)
    f = 5
    t2 = from_origin(GRID10["transform"].c, GRID10["transform"].f, 2, 2)
    hb, wb = GRID10["height"] * f, GRID10["width"] * f
    fp = features.rasterize(b.geometry, (hb, wb), transform=t2).astype("float32")
    ndbi = read("s2_ndbi_10m")
    ok = np.isfinite(ndbi)
    shifts = np.arange(-20, 22, 2)
    S = np.zeros((len(shifts), len(shifts)))
    for i, dy in enumerate(shifts):
        for j, dx in enumerate(shifts):
            sh = np.roll(np.roll(fp, -dy // 2, axis=0), dx // 2, axis=1)   # +dx east, +dy north
            frac = sh.reshape(GRID10["height"], f, GRID10["width"], f).mean(axis=(1, 3))
            m = ok.copy(); m[:3], m[-3:], m[:, :3], m[:, -3:] = False, False, False, False
            S[i, j] = np.corrcoef(frac[m], ndbi[m])[0, 1]
    i, j = np.unravel_index(S.argmax(), S.shape)
    acc["offset"] = dict(dx=int(shifts[j]), dy=int(shifts[i]), r_best=S.max(), r0=S[len(shifts) // 2, len(shifts) // 2],
                         surface=S, shifts=shifts)

    # thematic: WorldCover built-up vs OSM reference
    frac10 = fp.reshape(GRID10["height"], f, GRID10["width"], f).mean(axis=(1, 3))
    green = lu[lu.lu_class.isin(["grass", "meadow"])]
    gmask = features.rasterize(green.geometry, frac10.shape, transform=GRID10["transform"]).astype(bool) if len(green) else np.zeros_like(frac10, bool)
    ref_built = frac10 >= 0.5
    ref_non = (frac10 == 0) & gmask
    sel = ref_built | ref_non
    pred_built = wc == 50
    tp = int((ref_built & pred_built).sum()); fn = int((ref_built & ~pred_built).sum())
    fp_ = int((ref_non & pred_built).sum()); tn = int((ref_non & ~pred_built).sum())
    n = tp + fn + fp_ + tn
    oa = (tp + tn) / n
    pe = ((tp + fn) * (tp + fp_) + (fp_ + tn) * (fn + tn)) / n ** 2
    acc["thematic"] = dict(tp=tp, fn=fn, fp=fp_, tn=tn, n=n, oa=oa, kappa=(oa - pe) / (1 - pe),
                           pa_built=tp / (tp + fn), ua_built=tp / (tp + fp_), pa_non=tn / (tn + fp_), ua_non=tn / (tn + fn))
    # completeness: WorldCover built-up 30 m cells that contain no OSM building
    fp30 = fp.reshape(GRID30["height"], 15, GRID30["width"], 15).max(axis=(1, 3)) > 0
    wcb = built >= 2 / 3
    acc["completeness_cells"] = dict(wc_built=int(wcb.sum()), with_osm=int((wcb & fp30).sum()),
                                     pct=float((wcb & fp30).sum() / wcb.sum() * 100))
    OUT["accuracy"] = acc


# =========================================================== 4. validation & cleaning
SURFACE = {"asphalt": "paved", "paved": "paved", "concrete": "paved", "paving_stones": "paved", "sett": "paved",
           "concrete:plates": "paved", "unpaved": "unpaved", "ground": "unpaved", "dirt": "unpaved", "gravel": "unpaved",
           "earth": "unpaved", "compacted": "unpaved", "sand": "unpaved", "fine_gravel": "unpaved", "mud": "unpaved",
           "grass": "unpaved"}


def tidy(s):
    s = s.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    return s.mask(s == "")


def clean(d, log):
    def L(step, layer, action, n, detail=""):
        log.append({"step": len(log) + 1, "layer": layer, "action": action, "features": int(n), "detail": detail})

    # ---- buildings
    b = d["b"].copy()
    inv = ~b.is_valid
    b.loc[inv, "geometry"] = b.loc[inv].make_valid()
    L(1, "bld_buildings", "make_valid() on invalid polygons", inv.sum())
    wkb = b.geometry.normalize().apply(lambda g: g.wkb)
    dup = wkb.duplicated()
    L(2, "bld_buildings", "delete exact duplicate geometries", dup.sum())
    b = b[~dup]
    s = gpd.sjoin(b[["bldg_id", "geometry"]], b[["bldg_id", "geometry"]], predicate="intersects")
    s = s[s.bldg_id_left < s.bldg_id_right]
    geo = b.set_index("bldg_id").geometry.to_dict()
    drop, trimmed = set(), 0
    for i, j in zip(s.bldg_id_left, s.bldg_id_right):
        if i in drop or j in drop:
            continue
        ov = geo[i].intersection(geo[j]).area
        if ov <= 1:
            continue
        small, big = (i, j) if geo[i].area < geo[j].area else (j, i)
        if ov / geo[small].area > 0.5:
            drop.add(small)
        else:
            g = geo[small].difference(geo[big])
            if g.geom_type == "MultiPolygon":
                g = max(g.geoms, key=lambda p: p.area)
            geo[small] = g
            trimmed += 1
    L(3, "bld_buildings", "delete near-duplicate (overlap > 50 % of smaller footprint)", len(drop))
    L(4, "bld_buildings", "trim partial overlap from the smaller footprint (difference)", trimmed)
    b = b[~b.bldg_id.isin(drop)].copy()
    b["geometry"] = b.bldg_id.map(geo)
    tiny = b.area < 2
    L(5, "bld_buildings", "delete slivers < 2 m² (digitising noise)", tiny.sum())
    b = b[~tiny].copy()
    b["qa_small"] = (b.area < 4).astype(int)
    L(6, "bld_buildings", "flag 2-4 m² footprints (qa_small = 1), kept: kiosks/latrines are real", b.qa_small.sum())
    bad_lv = b.levels.notna() & ~b.levels.between(1, 30)
    b.loc[bad_lv, "levels"] = pd.NA
    L(7, "bld_buildings", "levels outside 1-30 set to NULL", bad_lv.sum())
    b["area_m2"] = b.area.round(1)
    dupo = b.osm_id.duplicated(keep=False) & b.osm_id.notna()
    L(8, "bld_buildings", "duplicate osm_id check", dupo.sum(), "multipolygon parts share an osm_id; bldg_id stays the PK")
    d["b"] = b

    # ---- villages: smaller (more specific) polygon keeps the overlap
    vil = d["vil"].copy().sort_values("area_ha")
    done, n_fix = [], 0
    for idx, r in vil.iterrows():
        g = r.geometry
        for h in done:
            if g.intersects(h) and g.intersection(h).area > 1:
                g = g.difference(h); n_fix += 1
        vil.at[idx, "geometry"] = g
        done.append(g)
    vil = vil.sort_values("village_id")
    vil["area_ha"] = (vil.area / 1e4).round(2)
    vil["name"] = tidy(vil["name"])
    L(9, "adm_villages", "resolve overlaps: larger village minus smaller (difference)", n_fix)
    d["vil"] = vil

    # ---- land use: flag overlaps (mixed tagging is legitimate in OSM)
    lu = d["lu"].copy()
    s = gpd.sjoin(lu, lu, predicate="intersects")
    s = s[s.landuse_id_left != s.landuse_id_right]
    lu["qa_overlap"] = lu.landuse_id.isin(s.landuse_id_left).astype(int)
    lu["name"] = tidy(lu["name"])
    L(10, "lu_landuse", "flag overlapping land-use polygons (qa_overlap = 1)", lu.qa_overlap.sum())
    d["lu"] = lu

    # ---- river: classify parts (main / side channel / downstream continuation)
    rv = d["river"].geometry.iloc[0]
    parts = list(rv.geoms) if rv.geom_type == "MultiLineString" else [rv]
    main = max(parts, key=lambda p: p.length)
    seg = gpd.GeoDataFrame({"segment_id": range(1, len(parts) + 1), "river_id": 1,
                            "role": ["main channel" if p is main else ("side channel" if p.distance(main) <= C.SNAP_TOL_M
                                                                       else "downstream branch") for p in parts]},
                           geometry=parts, crs=CRS)
    seg["length_m"] = seg.length.round(1)
    L(11, "hyd_river_segments", "split multi-part river into typed segments", len(seg))
    d["river_segments"] = seg

    # ---- roads: snap undershoots (dangles within 2 m of another edge), trim overshoots (< 2 m dangling edges)
    rd = d["roads_raw"].copy().reset_index(drop=True)
    rd["name"] = tidy(rd["name"])
    rd["surface"] = tidy(rd["surface"]).str.lower()
    edges, nodes, _ = M2.build_network(rd)
    edge_band = d["aoi_geom"].boundary.buffer(5)
    dang = nodes[(nodes.degree == 1) & ~nodes.within(edge_band)]
    cand = gpd.sjoin(dang[["node_id", "geometry"]], edges[["edge_id", "from_node", "to_node", "geometry"]].assign(
        g2=edges.geometry).set_geometry(edges.buffer(2.0)), predicate="intersects")
    cand = cand[(cand.from_node != cand.node_id) & (cand.to_node != cand.node_id)]
    cand["dist"] = [p.distance(g) for p, g in zip(dang.set_index("node_id").loc[cand.node_id].geometry, cand.g2)]
    cand = cand.sort_values("dist").drop_duplicates("node_id")
    ends = {}
    for i, g in enumerate(rd.geometry):
        for k in (0, -1):
            ends.setdefault((round(g.coords[k][0], 2), round(g.coords[k][1], 2)), []).append((i, k))
    snapped = 0
    for _, c in cand.iterrows():
        p = dang.set_index("node_id").geometry[c.node_id]
        q = c.g2.interpolate(c.g2.project(p))
        v = np.array([q.x - p.x, q.y - p.y]); L_ = np.hypot(*v)
        if L_ < 1e-6:
            continue
        tgt = np.array([q.x, q.y]) + v / L_ * 0.05
        for i, k in ends.get((round(p.x, 2), round(p.y, 2)), [])[:1]:
            cs = list(rd.geometry[i].coords)
            cs = cs + [tuple(tgt)] if k == -1 else [tuple(tgt)] + cs
            rd.at[i, "geometry"] = LineString(cs)
            snapped += 1
    L(12, "trn_road_edges", "snap undershoot dangles within 2 m to the nearest edge", snapped,
      f"{int((cand.dist <= 1).sum())} within 1 m, {int((cand.dist <= 2).sum())} within 2 m")
    edges, nodes, G = M2.build_network(rd)
    deg = nodes.set_index("node_id").degree
    over = (edges.length < 2) & ((edges.from_node.map(deg) == 1) | (edges.to_node.map(deg) == 1))
    L(13, "trn_road_edges", "trim dangling overshoot edges < 2 m", over.sum())
    e2 = edges[~over][["osm_id", "name", "road_class", "surface", "geometry"]]
    edges, nodes, G = M2.build_network(e2)
    edges["surface_class"] = edges.surface.map(SURFACE).fillna("unknown")
    L(14, "trn_road_edges", "normalise surface to domain paved / unpaved / unknown", edges.surface.notna().sum())
    d["roads_clean"] = e2

    # ---- facilities
    f = d["f"].copy()
    k = f.geometry.apply(lambda p: f"{round(p.x)}_{round(p.y)}") + "_" + f.amenity
    dupf = k.duplicated()
    L(15, "fac_facilities", "delete duplicate facility points (same amenity within 1 m)", dupf.sum())
    f = f[~dupf].copy()
    f["name"] = tidy(f["name"])
    L(16, "fac_facilities", "trim / collapse whitespace in names, empty -> NULL", f.name.notna().sum())
    d["f"] = f
    return edges, nodes, G


def link_facilities_nearest(d, tol=10):
    f, b = d["f"], d["b"]
    miss = f.bldg_id.isna()
    j = gpd.sjoin_nearest(f[miss][["fac_id", "geometry"]], b[["bldg_id", "geometry"]], max_distance=tol, distance_col="dd")
    j = j.drop_duplicates("fac_id").set_index("fac_id")
    f["bldg_link"] = np.where(f.bldg_id.notna(), "within", None)
    f.loc[f.fac_id.isin(j.index), "bldg_link"] = f"nearest ≤ {tol} m"
    f.loc[f.fac_id.isin(j.index), "bldg_id"] = f.loc[f.fac_id.isin(j.index), "fac_id"].map(j.bldg_id).astype("Int64")
    d["f"] = f
    return len(j)


# =========================================================== database design (joins, relates, views)
RELATES = [  # name, base table, base key, related table, related key (FK), cardinality
    ("rel_village_buildings", "adm_villages", "village_id", "bld_buildings", "village_id", "1:M"),
    ("rel_village_facilities", "adm_villages", "village_id", "fac_facilities", "village_id", "1:M"),
    ("rel_reach_buildings", "hyd_river_reaches", "reach_id", "bld_buildings", "reach_id", "1:M"),
    ("rel_landuse_buildings", "lu_landuse", "landuse_id", "bld_buildings", "landuse_id", "1:M"),
    ("rel_building_facilities", "bld_buildings", "bldg_id", "fac_facilities", "bldg_id", "1:M"),
    ("rel_edge_buildings", "trn_road_edges", "edge_id", "bld_buildings", "nearest_edge_id", "1:M"),
    ("rel_node_edges_from", "trn_nodes", "node_id", "trn_road_edges", "from_node", "1:M"),
    ("rel_node_edges_to", "trn_nodes", "node_id", "trn_road_edges", "to_node", "1:M"),
]
JOINS = [  # target, join table, key, type
    ("bld_buildings", "dom_building_type", "bldg_type = code", "attribute join (lookup)"),
    ("trn_road_edges", "dom_road_class", "road_class = code", "attribute join (lookup)"),
    ("fac_facilities", "dom_amenity", "amenity = code", "attribute join (lookup)"),
    ("bld_buildings", "M3 bld_buildings_raster_attrs", "bldg_id", "attribute join (1:1, raster values)"),
    ("adm_villages", "v_village_exposure", "village_id", "attribute join (1:1 summary)"),
    ("bld_buildings", "adm_villages", "representative point within polygon", "spatial join (M:1)"),
    ("bld_buildings", "hyd_river_reaches", "nearest reach", "spatial join (nearest)"),
]
VIEWS = {
    "v_village_exposure": """
        SELECT v.village_id, v.name, v.area_ha,
               COUNT(b.bldg_id) AS n_buildings,
               SUM(CASE WHEN b.in_corridor = 1 THEN 1 ELSE 0 END) AS n_in_corridor,
               SUM(CASE WHEN b.har_m < 3 THEN 1 ELSE 0 END) AS n_low_lying,
               ROUND(AVG(b.har_m), 2) AS mean_har_m,
               ROUND(SUM(b.area_m2), 0) AS roof_area_m2
        FROM adm_villages v LEFT JOIN bld_buildings b ON b.village_id = v.village_id
        GROUP BY v.village_id, v.name, v.area_ha""",
    "v_reach_exposure": """
        SELECT r.reach_id, r.chainage_from_m, r.chainage_to_m,
               COUNT(b.bldg_id) AS n_buildings_nearest,
               SUM(CASE WHEN b.dist_river_m <= 50 THEN 1 ELSE 0 END) AS n_within_50m,
               SUM(CASE WHEN b.har_m < 3 THEN 1 ELSE 0 END) AS n_low_lying
        FROM hyd_river_reaches r LEFT JOIN bld_buildings b ON b.reach_id = r.reach_id
        GROUP BY r.reach_id""",
    "v_critical_facilities_at_risk": """
        SELECT f.fac_id, f.name, f.amenity, d.label AS amenity_label, v.name AS village, f.dist_river_m,
               b.har_m, f.bldg_link
        FROM fac_facilities f
        LEFT JOIN dom_amenity d ON d.code = f.amenity
        LEFT JOIN adm_villages v ON v.village_id = f.village_id
        LEFT JOIN bld_buildings b ON b.bldg_id = f.bldg_id
        WHERE f.amenity IN ('school', 'hospital', 'clinic') AND (f.dist_river_m <= 300 OR b.har_m < 3)""",
    "v_buildings_described": """
        SELECT b.bldg_id, b.bldg_type, t.label AS type_label, t.category, l.lu_class, v.name AS village
        FROM bld_buildings b
        LEFT JOIN dom_building_type t ON t.code = b.bldg_type
        LEFT JOIN lu_landuse l ON l.landuse_id = b.landuse_id
        LEFT JOIN adm_villages v ON v.village_id = b.village_id""",
}


def write_clean_db(layers, tables, log):
    if C.CLEAN_GDB.exists():
        C.CLEAN_GDB.unlink()
    for name, g in layers.items():
        g.to_file(C.CLEAN_GDB, layer=name, driver="GPKG", layer_options={"FID": "fid", "SPATIAL_INDEX": "YES"})
    con = sqlite3.connect(C.CLEAN_GDB)
    for name, df in tables.items():
        df.to_sql(name, con, index=False, if_exists="replace")
        con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description) "
                    "VALUES (?, 'attributes', ?, ?)", (name, name, f"{name} table"))
    pk = {x[0]: x[3] for x in M2.FC}
    for name in layers:
        if name in pk:
            con.execute(f'CREATE UNIQUE INDEX IF NOT EXISTS ux_{name}_{pk[name]} ON "{name}"({pk[name]})')
    for _, base, bk, rel, fk, _c in RELATES:
        con.execute(f'CREATE INDEX IF NOT EXISTS ix_{rel}_{fk} ON "{rel}"({fk})')
    # GeoPackage Related Tables Extension (OGC 18-000): mapping tables on fid, registered in gpkgext_relations
    con.executescript("""
        CREATE TABLE IF NOT EXISTS gpkg_extensions (table_name TEXT, column_name TEXT, extension_name TEXT NOT NULL,
            definition TEXT NOT NULL, scope TEXT NOT NULL, CONSTRAINT ge_tce UNIQUE (table_name, column_name, extension_name));
        CREATE TABLE IF NOT EXISTS gpkgext_relations (id INTEGER PRIMARY KEY AUTOINCREMENT, base_table_name TEXT NOT NULL,
            base_primary_column TEXT NOT NULL DEFAULT 'id', related_table_name TEXT NOT NULL,
            related_primary_column TEXT NOT NULL DEFAULT 'id', relation_name TEXT NOT NULL, mapping_table_name TEXT NOT NULL UNIQUE);""")
    con.execute("INSERT OR IGNORE INTO gpkg_extensions VALUES ('gpkgext_relations', NULL, 'gpkg_related_tables', "
                "'http://www.geopackage.org/18-000.html', 'read-write')")
    integrity = []
    for name, base, bk, rel, fk, card in RELATES:
        con.execute(f'DROP TABLE IF EXISTS "{name}"')
        con.execute(f'CREATE TABLE "{name}" (base_id INTEGER NOT NULL, related_id INTEGER NOT NULL)')
        con.execute(f'INSERT INTO "{name}" SELECT a.fid, b.fid FROM "{base}" a JOIN "{rel}" b ON b.{fk} = a.{bk}')
        con.execute("INSERT INTO gpkgext_relations (base_table_name, base_primary_column, related_table_name, "
                    "related_primary_column, relation_name, mapping_table_name) VALUES (?, 'fid', ?, 'fid', 'features', ?)",
                    (base, rel, name))
        con.execute("INSERT OR IGNORE INTO gpkg_extensions VALUES (?, NULL, 'gpkg_related_tables', "
                    "'http://www.geopackage.org/18-000.html', 'read-write')", (name,))
        con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description) "
                    "VALUES (?, 'attributes', ?, ?)", (name, name, f"relate {base}.{bk} -> {rel}.{fk} ({card})"))
        n_map = con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        n_fk = con.execute(f'SELECT COUNT(*) FROM "{rel}" WHERE {fk} IS NOT NULL').fetchone()[0]
        orphan = con.execute(f'SELECT COUNT(*) FROM "{rel}" r LEFT JOIN "{base}" b ON r.{fk} = b.{bk} '
                             f'WHERE r.{fk} IS NOT NULL AND b.{bk} IS NULL').fetchone()[0]
        n_rel = con.execute(f'SELECT COUNT(*) FROM "{rel}"').fetchone()[0]
        integrity.append({"relate": name, "origin": f"{base}.{bk}", "destination": f"{rel}.{fk}", "cardinality": card,
                          "linked_rows": n_map, "fk_null": n_rel - n_fk, "orphan_fk": orphan,
                          "status": "PASS" if orphan == 0 else "FAIL"})
    for v, sql in VIEWS.items():
        con.execute(f'DROP VIEW IF EXISTS "{v}"')
        con.execute(f'CREATE VIEW "{v}" AS {sql}')
        con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description) "
                    "VALUES (?, 'attributes', ?, 'SQL view')", (v, v))
    integ = pd.DataFrame(integrity)
    integ.to_sql("qa_fk_integrity", con, index=False, if_exists="replace")
    con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier) VALUES "
                "('qa_fk_integrity', 'attributes', 'qa_fk_integrity')")
    view_rows = {v: pd.read_sql(f'SELECT * FROM "{v}"', con) for v in VIEWS}
    con.commit(); con.close()
    # raster coverages inside the same GeoPackage (2D gridded coverage extension, TIFF tiles)
    for r in ("cop_dem_30m", "height_above_river_30m", "worldcover_10m", "s2_ndvi_10m"):
        with rasterio.open(RD / f"{r}.tif") as src:
            p = src.profile.copy()
            p.update(driver="GPKG"); [p.pop(k, None) for k in ("compress", "tiled", "blockxsize", "blockysize", "interleave")]
            opts = dict(RASTER_TABLE=f"rst_{r}", APPEND_SUBDATASET="YES")
            if p["dtype"] != "uint8":
                opts["TILE_FORMAT"] = "TIFF"
            else:
                opts["TILE_FORMAT"] = "PNG"
            with rasterio.open(C.CLEAN_GDB, "w", **p, **opts) as dst:
                dst.write(src.read())
    return integ, view_rows


def completeness(layers):
    rows = []
    for lname, cols in [("bld_buildings", ["osm_id", "bldg_type", "levels", "village_id", "landuse_id", "har_m"]),
                        ("trn_road_edges", ["osm_id", "name", "road_class", "surface"]),
                        ("fac_facilities", ["osm_id", "name", "amenity", "village_id", "bldg_id"]),
                        ("adm_villages", ["name"]), ("lu_landuse", ["name", "lu_class"])]:
        g = layers[lname]
        for c in cols:
            v = g[c]
            known = v.notna() & ~v.astype(str).isin(["unknown", "other", "yes"]) if c in ("bldg_type", "road_class") else v.notna()
            rows.append({"feature_class": lname, "field": c, "features": len(g), "populated": int(v.notna().sum()),
                         "populated_pct": v.notna().mean() * 100, "informative_pct": known.mean() * 100})
    return pd.DataFrame(rows)


def main():
    log = []
    georeference()
    d = M2.build_feature_classes()
    edges0, nodes0, _ = M2.build_network(d["roads_raw"])
    before = pd.read_sql("SELECT * FROM topo_summary", sqlite3.connect(C.GDB))
    n_before = {k: len(v) for k, v in [("bld_buildings", d["b"]), ("adm_villages", d["vil"]), ("fac_facilities", d["f"]),
                                        ("trn_road_edges", edges0), ("trn_nodes", nodes0)]}
    edges, nodes, G = clean(d, log)
    M2.link_keys(d, edges)
    n_link = link_facilities_nearest(d)
    log.append({"step": len(log) + 1, "layer": "fac_facilities", "action": "link facility to nearest building ≤ 10 m "
                "when not inside one (bldg_link)", "features": n_link, "detail": "attribute relate only, geometry unchanged"})
    cr = M2.build_crossings(d["roads_clean"], d["main"], edges)
    terr, after = M2.topology(d, edges, nodes, cr)
    # attribute join: raster values from Milestone 3 (1:1 on bldg_id)
    m3 = gpd.read_file(INTEGRATED, layer="bld_buildings_raster_attrs", ignore_geometry=True)
    b = d["b"].merge(m3[["bldg_id", "elev_cop_m", "har_m", "slope_deg", "ndvi", "wc_class"]], on="bldg_id", how="left",
                     validate="1:1")
    log.append({"step": len(log) + 1, "layer": "bld_buildings", "action": "attribute join M3 raster values on bldg_id (1:1)",
                "features": int(b.har_m.notna().sum()), "detail": "elev_cop_m, har_m, slope_deg, ndvi, wc_class"})
    d["b"] = b
    transformations(b, d["river"], d["aoi"], edges)
    accuracy(b, d["lu"], d["river"])

    layers = {"adm_aoi": d["aoi"], "adm_villages": d["vil"], "lu_landuse": d["lu"], "hyd_river": d["river"],
              "hyd_river_segments": d["river_segments"], "hyd_river_reaches": d["reaches"], "hyd_streams": d["streams"],
              "hyd_river_corridor": d["corr"], "hyd_crossings": cr, "bld_buildings": b, "fac_facilities": d["f"],
              "trn_road_edges": edges, "trn_nodes": nodes, "topo_errors": terr}
    comp = before[["rule_id", "rule", "severity", "violations", "status"]].merge(
        after[["rule_id", "violations", "status"]], on="rule_id", suffixes=("_before", "_after"))
    counts = pd.DataFrame([{"feature_class": k, "before": n_before.get(k), "after": len(layers[k])} for k in n_before])
    cl = pd.DataFrame(log)
    compl = completeness(layers)
    surf = pd.DataFrame(sorted(set(SURFACE.values()) | {"unknown"}), columns=["code"])
    tables = {"dom_building_type": M2.DOM_BUILDING, "dom_road_class": M2.DOM_ROAD, "dom_amenity": M2.DOM_AMENITY,
              "dom_landuse": M2.DOM_LANDUSE, "dom_waterway": M2.DOM_WATERWAY, "dom_surface": surf,
              "topo_rules": after[["rule_id", "rule", "feature_class", "severity"]], "qa_topology_before_after": comp,
              "qa_cleaning_log": cl, "qa_feature_counts": counts, "qa_attribute_completeness": compl,
              "meta_relates": pd.DataFrame(RELATES, columns=["relate", "origin", "origin_key", "destination",
                                                             "foreign_key", "cardinality"]),
              "meta_joins": pd.DataFrame(JOINS, columns=["target", "join_table", "key", "type"])}
    integ, views = write_clean_db(layers, tables, log)
    OUT.update(log=cl, topo=comp, counts=counts, completeness=compl, integrity=integ, views=views, layers=layers,
               edges0=edges0, nodes0=nodes0)
    import m4_docs
    m4_docs.build(OUT)
    print(comp.to_string(index=False)); print(cl.to_string(index=False)); print(integ.to_string(index=False))


if __name__ == "__main__":
    main()
