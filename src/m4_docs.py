"""Milestone 4 maps and reports (transformation report + data quality assessment report)."""
from datetime import date

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from shapely.geometry import box

import config as C
from render_map import decorate
from reporting import md_table, publish

TODAY = date.today().isoformat()
GEO = C.PROCESSED / "georef"


def maps(O):
    C.MAPS.mkdir(parents=True, exist_ok=True)
    g = O["georef"]; G = g["gcps"]; best = g["best"]
    L = O["layers"]

    fig, axs = plt.subplots(2, 2, figsize=(15, 10.5))
    ax = axs[0, 0]
    ax.imshow(plt.imread(GEO / "scan_unreferenced.png"))
    for role, m, c in (("control", "o", "#e31a1c"), ("check", "s", "#ffff33")):
        d = G[G.role == role]
        ax.scatter(d.u, d.v, marker=m, s=28, facecolor=c, edgecolor="black", lw=0.5, label=f"{role} points ({len(d)})")
    ax.legend(fontsize=8, loc="lower right"); ax.set_title("1. Unreferenced 'scanned map' (pixel space) with GCPs", fontsize=10)
    ax.set_xlabel("column (px)"); ax.set_ylabel("row (px)")

    ax = axs[0, 1]
    L["adm_aoi"].boundary.plot(ax=ax, color="black", ls="--", lw=0.8)
    L["trn_road_edges"].plot(ax=ax, color="#cccccc", lw=0.4)
    col = f"res_m_o{best}"
    for role, c in (("control", "#e31a1c"), ("check", "#1f78b4")):
        d = G[G.role == role]
        # residual vectors (exaggerated x20) for the selected polynomial
        ax.scatter(d.X, d.Y, s=12, color=c, label=f"{role}: RMSE {np.sqrt((d[col] ** 2).mean()):.1f} m")
    from m4_quality import fit_poly, apply_poly
    ctl = G[G.role == "control"]
    cf = fit_poly(ctl.u.values, ctl.v.values, ctl.X.values, ctl.Y.values, best)
    px, py = apply_poly(cf, G.u.values, G.v.values, best)
    ax.quiver(G.X, G.Y, (px - G.X) * 20, (py - G.Y) * 20, angles="xy", scale_units="xy", scale=1, width=0.003,
              color=np.where(G.role == "control", "#e31a1c", "#1f78b4"))
    ax.legend(fontsize=8, loc="upper left"); decorate(ax)
    ax.set_title(f"2. Residual vectors, polynomial order {best} (×20)", fontsize=10)

    ax = axs[1, 0]
    with rasterio.open(GEO / f"scan_georeferenced_poly{best}.tif") as r:
        img = np.moveaxis(r.read(), 0, -1); b = r.bounds
    ax.imshow(np.nan_to_num(img, nan=1), extent=(b.left, b.right, b.bottom, b.top))
    e = L["trn_road_edges"]
    e[e.road_class.isin(["primary", "secondary", "trunk", "tertiary", "motorway"])].plot(ax=ax, color="yellow", lw=0.8)
    L["hyd_river"].plot(ax=ax, color="cyan", lw=1)
    ax.set_xlim(262500, 264500); ax.set_ylim(9853800, 9855300); decorate(ax, 200, "200 m")
    ax.set_title(f"3. Georeferenced result (order {best}) with OSM roads/river overlay (zoom)", fontsize=10)

    ax = axs[1, 1]
    res = g["results"]
    w = 0.38
    for k, (s, c) in enumerate((("control", "#e31a1c"), ("check", "#1f78b4"))):
        d = res[res.set == s]
        ax.bar(d.order + (k - 0.5) * w, d.rmse_m, w, color=c, label=f"{s} RMSE")
        for o, v in zip(d.order, d.rmse_m):
            ax.text(o + (k - 0.5) * w, v + 1, f"{v:.1f}", ha="center", fontsize=8)
    ax.axhline(g["sigma_px"] * g["scan_px_m"], color="k", ls=":", lw=1, label="digitising noise (σ)")
    ax.set_xticks([1, 2, 3]); ax.set_xticklabels(["1st order\n(affine)", "2nd order", "3rd order"])
    ax.set_ylabel("RMSE (m)"); ax.legend(fontsize=8); ax.set_title("4. Control vs independent check-point RMSE", fontsize=10)
    fig.suptitle("Milestone 4 — Georeferencing with ground control points", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M4_georeferencing.png", dpi=150); plt.close(fig)

    # datum transformation impact
    t = O["transform"]; bl = t["blunder"]
    b = L["bld_buildings"]; pts = b.geometry.representative_point()
    corr = L["hyd_river"].buffer(C.RIVER_CORRIDOR_M).union_all()
    sh = pts.translate(bl["dE"], bl["dN"])
    in0, in1 = pts.within(corr), sh.within(corr)
    fig, axs = plt.subplots(1, 2, figsize=(15, 6.2), gridspec_kw=dict(width_ratios=[1.6, 1]))
    ax = axs[0]
    gpd.GeoSeries([corr], crs=C.CRS_ANALYSIS).plot(ax=ax, color="#9ecae1", alpha=0.5)
    L["hyd_river"].plot(ax=ax, color="#08519c", lw=1.5)
    gpd.GeoSeries(sh[in0 & ~in1]).plot(ax=ax, color="#fb6a4a", markersize=0.6)
    gpd.GeoSeries(sh[~in0 & in1]).plot(ax=ax, color="#6a51a3", markersize=0.6)
    gpd.GeoSeries(sh[in0 & in1]).plot(ax=ax, color="#bdbdbd", markersize=0.4)
    cx, cy = 261400, 9855250
    ax.annotate("", (cx + bl["dE"], cy + bl["dN"]), (cx, cy), arrowprops=dict(arrowstyle="->", lw=2))
    ax.text(cx - 300, cy - 200, f"shift {bl['shift']:.0f} m\n(ΔE {bl['dE']:.0f}, ΔN {bl['dN']:+.0f})", fontsize=8)
    from matplotlib.lines import Line2D
    ax.legend(handles=[Line2D([], [], marker="o", lw=0, color="#fb6a4a", label=f"falsely leaves corridor ({(in0 & ~in1).sum():,})"),
                       Line2D([], [], marker="o", lw=0, color="#6a51a3", label=f"falsely enters corridor ({(~in0 & in1).sum():,})"),
                       Line2D([], [], marker="o", lw=0, color="#bdbdbd", label="unchanged")], fontsize=8, loc="upper left")
    decorate(ax); ax.set_title("Datum blunder: Arc 1960 coordinates read as WGS 84 → 300 m corridor exposure", fontsize=10)
    ax = axs[1]
    c = t["comparison"]
    x = np.arange(len(c))
    ax.bar(x - 0.2, c.mean_dE_m, 0.4, label="ΔE (m)", color="#3182bd"); ax.bar(x + 0.2, c.mean_dN_m, 0.4, label="ΔN (m)", color="#e6550d")
    ax.set_xticks(x); ax.set_xticklabels([f"{o.replace('Arc 1960 to WGS 84 ', 'variant ')}\n±{a:g} m" for o, a in zip(c.operation, c.accuracy_m)], fontsize=8)
    for i, (de, dn) in enumerate(zip(c.mean_dE_m, c.mean_dN_m)):
        ax.text(i - 0.2, de - 18, f"{de:.1f}", ha="center", fontsize=7); ax.text(i + 0.2, dn + 5, f"{dn:.1f}", ha="center", fontsize=7)
    ax.axhline(0, color="k", lw=0.6); ax.legend(fontsize=8)
    ax.set_title("WGS 84 UTM 37S → Arc 1960 UTM 37S grid shift by PROJ operation", fontsize=10)
    fig.suptitle("Milestone 4 — Coordinate (datum) transformation", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M4_datum_transformation.png", dpi=150); plt.close(fig)

    # accuracy
    a = O["accuracy"]
    fig, axs = plt.subplots(2, 2, figsize=(14, 10))
    ax = axs[0, 0]
    ax.hist(np.clip(a["dem_hist"], -25, 25), bins=100, color="#6baed6")
    st = a["dem"].iloc[0]
    ax.axvline(st["mean"], color="k", ls="--", label=f"mean {st['mean']:+.2f} m, RMSE {st['rmse']:.2f} m, NMAD {st['nmad']:.2f} m")
    ax.set_xlabel("Copernicus − SRTM (m)"); ax.legend(fontsize=8); ax.set_title("Vertical: DEM-to-DEM differences (30 m cells)", fontsize=10)
    ax = axs[0, 1]
    o = a["offset"]; s = o["shifts"]
    im = ax.imshow(o["surface"], origin="lower", extent=(s[0] - 1, s[-1] + 1, s[0] - 1, s[-1] + 1), cmap="viridis")
    ax.plot(o["dx"], o["dy"], "r+", ms=14, mew=2); ax.plot(0, 0, "wx", ms=8)
    ax.set_xlabel("shift of OSM footprints east (m)"); ax.set_ylabel("shift north (m)")
    fig.colorbar(im, ax=ax, label="Pearson r (footprint fraction vs NDBI)")
    ax.set_title(f"Positional: OSM vs Sentinel-2 best offset ΔE {o['dx']:+d} m, ΔN {o['dy']:+d} m", fontsize=10)
    ax = axs[1, 0]
    th = a["thematic"]
    cm = np.array([[th["tp"], th["fn"]], [th["fp"], th["tn"]]])
    ax.imshow(cm / cm.sum(axis=1, keepdims=True), cmap="Blues", vmin=0, vmax=1)
    for i in range(2):
        for j in range(2):
            ax.text(j, i, f"{cm[i, j]:,}\n({cm[i, j] / cm[i].sum() * 100:.1f}%)", ha="center", va="center",
                    color="white" if cm[i, j] / cm[i].sum() > 0.5 else "black")
    ax.set_xticks([0, 1]); ax.set_xticklabels(["WorldCover built-up", "WorldCover other"])
    ax.set_yticks([0, 1]); ax.set_yticklabels(["OSM built (≥50% footprint)", "OSM grass/meadow, no building"])
    ax.set_title(f"Thematic: OA {th['oa'] * 100:.1f}%, κ = {th['kappa']:.2f} (10 m pixels)", fontsize=10)
    ax = axs[1, 1]
    h = a["hydro"]
    ax.bar(h.dem, h.uphill_steps_pct, color=["#31a354", "#756bb1"])
    for i, (p, m) in enumerate(zip(h.uphill_steps_pct, h.max_rise_m)):
        ax.text(i, p + 0.3, f"{p:.1f}% (max rise {m:.1f} m)", ha="center", fontsize=8)
    ax.set_ylabel("% of 10 m steps rising > 0.5 m downstream")
    ax.set_title("Logical consistency: DEM vs river flow direction", fontsize=10)
    fig.suptitle("Milestone 4 — Spatial error and accuracy assessment", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M4_accuracy_assessment.png", dpi=150); plt.close(fig)

    # cleaning before / after
    vb = gpd.read_file(C.GDB, layer="adm_villages"); bb = gpd.read_file(C.GDB, layer="bld_buildings")
    te = gpd.read_file(C.GDB, layer="topo_errors")
    v2 = vb.set_index("village_id").geometry
    ov = v2[2].intersection(v2[21])
    win = box(*ov.buffer(120).bounds)
    fig, axs = plt.subplots(1, 2, figsize=(14, 6.8))
    for ax, (vv, bld, title) in zip(axs, ((vb, bb, "Before (M2 geodatabase)"), (L["adm_villages"], L["bld_buildings"], "After (clean database)"))):
        vc = vv[vv.intersects(win)]
        vc.plot(ax=ax, column="name", alpha=0.35, edgecolor="black", lw=1, cmap="Set2", legend=True,
                legend_kwds=dict(fontsize=7, loc="lower right"))
        bld[bld.intersects(win)].plot(ax=ax, color="#636363", edgecolor="white", lw=0.2)
        if "Before" in title:
            gpd.GeoSeries([ov]).plot(ax=ax, facecolor="none", edgecolor="red", lw=2, hatch="xx")
            e = te[te.intersects(win)]
            e.plot(ax=ax, color="red", markersize=25, marker="x")
        ax.set_xlim(win.bounds[0], win.bounds[2]); ax.set_ylim(win.bounds[1], win.bounds[3])
        ax.set_title(title, fontsize=10); decorate(ax, 50, "50 m")
    fig.suptitle("Milestone 4 — Cleaning example: overlapping villages (T06) and buildings (T02)", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M4_cleaning_before_after.png", dpi=150); plt.close(fig)


def f(x, n=2):
    return f"{x:,.{n}f}"


def reports(O):
    g, t, a = O["georef"], O["transform"], O["accuracy"]
    res = g["results"].copy()
    res["rmse_px"] = res.rmse_m / g["scan_px_m"]
    fct, bl, geo = t["factors"], t["blunder"], t["geoid"]
    dist = t["distortion"].copy()
    md = f"""---
title: "Milestone 4 — Transformation Report"
subtitle: "Georeferencing and coordinate transformation — Mukuru / Ngong River flood risk system"
date: "Generated {TODAY}"
---

# 1. Summary

| item | result |
|---|---|
| Georeferencing model selected | polynomial order {g['best']} (check-point RMSE {f(res[(res.order == g['best']) & (res.set == 'check')].rmse_m.iloc[0])} m) |
| Analysis CRS for all layers | {C.CRS_ANALYSIS} WGS 84 / UTM 37S |
| UTM point scale factor at AOI centre | {fct['k']:.6f} ({(fct['k'] - 1) * 100:.4f}% length, {(fct['areal'] - 1) * 100:.4f}% area) |
| Grid convergence at AOI centre | {fct['conv']:.4f}° |
| Arc 1960 ↔ WGS 84 grid shift | {f(bl['shift'], 1)} m (ΔE {f(bl['dE'], 1)}, ΔN {f(bl['dN'], 1)}) |
| Spread between PROJ datum operations | {f(t['method_spread_m'], 1)} m |
| Round-trip (forward + inverse) error | {t['roundtrip_max_m'] * 1000:.3f} mm |
| EGM2008 − EGM96 geoid difference | {f(geo.get('diff', float('nan')), 3)} m |

# 2. Georeferencing (control point method)

**Design.** A controlled experiment is used so that the true error is known. The Sentinel-2 true-colour image
was resampled into an *unreferenced* "scanned map" ({g['scan_shape'][0]} × {g['scan_shape'][1]} px, ≈ {g['scan_px_m']:.2f} m per
pixel) using a known non-linear model: {g['rot_deg']}° rotation, shear and a quadratic "paper" distortion. Its pixel
coordinates carry no georeference, exactly like a scanned topographic sheet or an aerial photo.

**Ground control points.** {len(g['gcps'])} GCPs were taken from the M3 `dig_gcp_candidates` layer (road junctions,
one per 600 m cell, so they spread over the whole sheet). Their pixel positions were computed through the true
model and then perturbed with Gaussian **digitising noise σ = {g['sigma_px']} px** (≈ {g['sigma_px'] * g['scan_px_m']:.1f} m)
to imitate clicking on the image. Points were split at random into **{(g['gcps'].role == 'control').sum()} control** points
(used to fit) and **{(g['gcps'].role == 'check').sum()} independent check** points (never used to fit).

**Models.** Polynomial transformations of order 1–3 were fitted by least squares,
\\[ X = \\sum_{{i+j \\le n}} a_{{ij}} u^i v^j, \\qquad Y = \\sum_{{i+j \\le n}} b_{{ij}} u^i v^j \\]
and the RMSE is \\( \\sqrt{{\\tfrac{{1}}{{n}}\\sum (\\hat X - X)^2 + (\\hat Y - Y)^2}} \\).

{md_table(res[['order', 'set', 'n', 'coefficients', 'rmse_x_m', 'rmse_y_m', 'rmse_m', 'rmse_px', 'max_m']])}

**Interpretation.**
* The affine (1st-order) model cannot absorb the quadratic distortion: residuals of tens of metres.
* The 2nd-order model reduces the check RMSE to about the level of the digitising noise. That is the best possible
  result, because the noise cannot be modelled.
* The 3rd-order model fits the control points slightly *better* but the independent check points *worse*. That is
  over-fitting: more coefficients follow the noise. Control-point RMSE on its own (what the QGIS Georeferencer shows) is
  therefore optimistic. Model choice must use check points.
* The image was warped with the inverse order-{g['best']} polynomial (world → pixel, bilinear resampling) onto the project
  10 m grid. Pixel RMSE against the original image is {g['img_rmse']:.3f} (reflectance-stretch units, 0–1) over
  {g['valid_pct']:.1f}% of the grid.

![Georeferencing](../../outputs/maps/M4_georeferencing.png)

**Reproduce in QGIS.** Open *Layer ▸ Georeferencer*, load `data/processed/georef/scan_unreferenced.png`, *Load GCP
points* from `scan_unreferenced.png.points` (the QGIS format, with control points only), set *Transformation type* =
Polynomial 2, *Target CRS* = EPSG:32737, *Resampling* = bilinear, and run. All GCPs with their true positions,
noise and residuals are in `gcps.csv`.

# 3. Datum transformation: WGS 84 ↔ Arc 1960

Kenya's legacy cadastral and topographic maps (Survey of Kenya 1:2 500 – 1:50 000) use **Arc 1960** (Clarke 1880
ellipsoid), usually in UTM zone 37S, EPSG:21037. Any such map that is digitised for Mukuru must be transformed to WGS 84
before it can be combined with GPS or OSM data. PROJ ({__import__('pyproj').proj_version_str}) offers these operations:

{md_table(t['ops'])}

Applied to all {f(bl['n'], 0)} building points (EPSG:32737 → EPSG:21037):

{md_table(t['comparison'])}

* Selected operation: **{t['best_op']}**. PROJ chooses the operation with the best stated accuracy for the area. For Kenya
  that is the onshore Kenya variant (±6 m).
* The shift is a near-constant translation of about **{bl['shift']:.0f} m** (range across the AOI ≤ 0.02 m). The three
  operations disagree by up to {t['method_spread_m']:.1f} m, which is the realistic **transformation uncertainty**. It is
  larger than the S2 pixel and larger than the GCP noise.
* Round trip WGS 84 → Arc 1960 → WGS 84 returns within {t['roundtrip_max_m'] * 1000:.3f} mm, so the error is numerical only.

**Why it matters (datum blunder test).** If Arc 1960 grid coordinates are wrongly loaded as WGS 84 UTM 37S (both
are "UTM zone 37S" with similar-looking numbers), every feature moves {bl['shift']:.0f} m. The 300 m river corridor then
counts {f(bl['in1'], 0)} instead of {f(bl['in0'], 0)} exposed buildings, and **{f(bl['changed'], 0)} buildings
({bl['changed'] / bl['n'] * 100:.1f}%) change exposure class**. The shift is larger than the corridor width itself.

![Datum transformation](../../outputs/maps/M4_datum_transformation.png)

# 4. Map projection distortion

The study area centre ({fct['lon']:.4f}° E, {fct['lat']:.4f}°) is ≈ {abs(fct['lon'] - 39) * 111:.0f} km west of the UTM 37
central meridian (39° E). Projection factors from `pyproj.Proj.get_factors`:

| projection | meridional scale k | areal scale | convergence |
|---|---|---|---|
| UTM 37S (EPSG:32737) | {fct['k']:.6f} | {fct['areal']:.6f} | {fct['conv']:.4f}° |
| Web Mercator (EPSG:3857) | {fct['k3857']:.6f} | {fct['areal3857']:.6f} | 0° |

Measured quantities compared with geodesic values on the WGS 84 ellipsoid (pyproj `Geod`):

{md_table(dist, floatfmt="{:,.4f}")}

UTM errors (≈ 0.03% in length, 0.06% in area) match the scale factor and are far below data uncertainty. On the
Mercator *sphere* formula, distortion grows with latitude. At this latitude it is only ≈ 0.03% from scale, but EPSG:3857
treats ellipsoidal coordinates as spherical, so the measured values are ~0.2–0.7% off. Area in EPSG:4326 is in square
degrees and cannot be used. This confirms the Milestone 1 decision: **store in EPSG:4326, measure in EPSG:32737**.

# 5. Vertical reference

| dataset | vertical datum |
|---|---|
| Copernicus GLO-30 | EGM2008 geoid (EPSG:3855) |
| SRTM / AWS Terrain Tiles | EGM96 geoid (EPSG:5773) |
| Geoid undulation N at AOI, EGM2008 | {f(geo.get('N08', float('nan')), 3)} m |
| Geoid undulation N at AOI, EGM96 | {f(geo.get('N96', float('nan')), 3)} m |
| Difference EGM2008 − EGM96 | {f(geo.get('diff', float('nan')), 3)} m |

The geoid models differ by only ≈ {abs(geo.get('diff', 0)):.2f} m here. So the +2.4 m mean Copernicus − SRTM difference
(Data Quality Report) is **not** a datum effect. It comes from sensor and epoch differences (TanDEM-X 2011–2015 vs SRTM
2000; new buildings). Ellipsoidal (GPS) heights must be corrected by N ≈ {f(geo.get('N08', float('nan')), 1)} m before they
are compared with either DEM.

# 6. Transformations applied to the project data

| step | from | to | method |
|---|---|---|---|
| OSM vectors | EPSG:4326 | EPSG:32737 | `GeoDataFrame.to_crs` (PROJ: `{t['pipeline']}`) |
| Copernicus DEM, WorldCover | EPSG:4326 (geographic grid) | EPSG:32737 30 m / 10 m | `rasterio.warp.reproject`, bilinear / nearest |
| Sentinel-2 | EPSG:32737 (native) | EPSG:32737 10 m | same CRS, grid already phase-aligned; B11 bilinear 20→10 m |
| SRTM tiles | EPSG:3857 | EPSG:32737 30 m | bilinear (Milestone 1) |
| Scanned map | pixel space | EPSG:32737 | GCP polynomial order {g['best']} |
| Legacy maps | EPSG:21037 | EPSG:32737 | PROJ "{t['best_op']}" |

Example coordinates of the same points in the different systems:

{md_table(t['sample'], floatfmt="{:,.3f}")}
"""
    p = C.REPORTS / "M4_Transformation_Report.md"
    p.write_text(md); publish(p)

    th, comp = a["thematic"], a["completeness_cells"]
    o = a["offset"]
    topo = O["topo"]
    errors_after = topo[(topo.severity == "error") & (topo.violations_after > 0)]
    integ = O["integrity"]
    views = O["views"]
    ve = views["v_village_exposure"].sort_values("n_low_lying", ascending=False).head(10)
    crit = views["v_critical_facilities_at_risk"]
    from m4_quality import RELATES, JOINS, VIEWS
    joins = pd.DataFrame(JOINS, columns=["target", "join table", "key", "type"])
    md = f"""---
title: "Milestone 4 — Data Quality Assessment Report"
subtitle: "Spatial accuracy, validation, cleaning and database integrity — Mukuru flood risk system"
date: "Generated {TODAY}"
---

# 1. Summary

This assessment follows the **ISO 19157** data quality elements. The clean database is
`data/processed/mukuru_clean.gpkg`. It contains every feature class, the domain tables, relates, SQL views, QA tables
and four raster coverages.

| ISO 19157 element | measure | result |
|---|---|---|
| Logical consistency (topology) | error-severity rules failing | {int((topo.status_before == 'FAIL').sum())} before → **{len(errors_after)}** after cleaning |
| Logical consistency (relations) | orphan foreign keys | **{int(integ.orphan_fk.sum())}** across {len(integ)} relates |
| Positional accuracy (georeferencing) | check-point RMSE | {f(g['results'].query('set == "check" and order == @g["best"]').rmse_m.iloc[0])} m |
| Positional accuracy (OSM vs S2) | best-correlation offset | ΔE {o['dx']:+d} m, ΔN {o['dy']:+d} m (< 1 S2 pixel) |
| Vertical accuracy (DEM vs DEM) | RMSE / NMAD / LE90 | {f(a['dem'].iloc[0].rmse)} / {f(a['dem'].iloc[0].nmad)} / {f(a['dem'].iloc[0].le90)} m |
| Thematic accuracy (WorldCover vs OSM) | overall accuracy, κ | {th['oa'] * 100:.1f}%, κ = {th['kappa']:.2f} |
| Completeness (OSM buildings) | WorldCover built-up cells with ≥ 1 OSM building | {comp['pct']:.1f}% |
| Temporal quality | source epochs | SRTM 2000, Copernicus DEM 2011–15, WorldCover 2021, S2 2025, OSM 2026 |

# 2. Logical consistency: topology before and after cleaning

{md_table(topo)}

![Cleaning example](../../outputs/maps/M4_cleaning_before_after.png)

The remaining *warnings* are accepted and documented, not errors:
* **T05:** footprints of 2–4 m² (kiosks, latrines) are kept and flagged `qa_small`.
* **T07:** land-use overlaps are legitimate in OSM (e.g. a construction site inside a residential zone) and are flagged `qa_overlap`.
* **T11/T13:** dead ends and isolated road fragments are real alleys and road pieces cut off by the AOI clip.
* **T15:** critical facilities mapped as points next to the building. These are linked through `bldg_link = 'nearest ≤ 10 m'` and keep their original geometry.

# 3. Validation and cleaning log

{md_table(O['log'])}

Feature counts:

{md_table(O['counts'])}

Cleaning principles:
* No geometry is moved except to resolve a rule violation.
* Overlaps are resolved by deterministic rules (smaller footprint loses; a smaller village keeps the shared area).
* Primary keys (`bldg_id`, `fac_id`, ...) are kept stable, so M2/M3 tables still join 1:1.
* Every action is written to `qa_cleaning_log` inside the database.

# 4. Positional accuracy

**Georeferencing.** See the Transformation Report §2. The 2nd-order polynomial reaches a check-point RMSE close to the
simulated digitising noise. The 3rd-order model over-fits.

**OSM vs Sentinel-2.** OSM footprints were rasterised at 2 m and shifted in 2 m steps (±20 m). Each shifted copy was
aggregated to the 10 m S2 grid and correlated with NDBI. The best agreement is at **ΔE {o['dx']:+d} m, ΔN {o['dy']:+d} m**
(r = {o['r_best']:.3f} vs {o['r0']:.3f} unshifted). The relative offset is below one Sentinel-2 pixel and within the
Sentinel-2 geolocation tolerance, so **no shift is applied**. The correlation is weak because informal roofs (iron sheet,
mixed materials) have very variable spectra.

**Vertical (DEM vs DEM).** There is no ground survey, so Copernicus GLO-30 and SRTM are compared with each other. The
statistics describe their *relative* agreement: if the errors are independent,
\\( \\sigma_{{diff}}^2 = \\sigma_1^2 + \\sigma_2^2 \\).

{md_table(a['dem'])}

**Hydrological consistency.** The river must flow downhill, so every rise along the OSM centreline is an error in the
DEM, the centreline or both:

{md_table(a['hydro'])}

Copernicus is clearly more consistent (fewer and much smaller uphill steps). It is therefore the **primary DEM for
Milestones 5–6**, and SRTM is kept as a check.

![Accuracy](../../outputs/maps/M4_accuracy_assessment.png)

# 5. Thematic accuracy and completeness

Reference pixels (10 m) come from OSM. *Built* means at least 50% of the pixel is covered by an OSM footprint. *Non-built*
means the pixel has no footprint and lies inside an OSM grass or meadow polygon. The test is WorldCover class 50.

| | WC built-up | WC other | producer's accuracy |
|---|---|---|---|
| OSM built | {th['tp']:,} | {th['fn']:,} | {th['pa_built'] * 100:.1f}% |
| OSM non-built | {th['fp']:,} | {th['tn']:,} | {th['pa_non'] * 100:.1f}% |
| user's accuracy | {th['ua_built'] * 100:.1f}% | {th['ua_non'] * 100:.1f}% | **OA {th['oa'] * 100:.1f}%, κ {th['kappa']:.2f}** |

WorldCover detects built-up land very reliably but over-predicts it on small grass patches between buildings (mixed
pixels). So WorldCover built-up is suitable as a density covariate, but not for mapping individual open spaces.

**Completeness.** {comp['with_osm']:,} of {comp['wc_built']:,} WorldCover built-up 30 m cells ({comp['pct']:.1f}%) contain at least
one OSM building. The rest are mostly industrial yards, roads and rail land. OSM building coverage of the settlements
is high, but attribute completeness is low:

{md_table(O['completeness'], floatfmt="{:,.1f}")}

Only 0.4% of buildings have `levels`, and 98% are tagged just `building=yes`. Building height and use therefore cannot
come from OSM. Milestone 5 must use proxies (footprint area, DSM, WorldCover).

# 6. Attribute database design: joins and relates

**Joins** (attributes of one table copied onto another by a key):

{md_table(joins)}

**Relates** (1:M, the data stay in separate tables). They are stored with the **GeoPackage Related Tables Extension
(OGC 18-000)**: one mapping table per relationship, registered in `gpkgext_relations`, so QGIS/GDAL show them as
relations. Referential integrity was tested with an anti-join for orphan foreign keys:

{md_table(integ)}

`fk_null` are features that legitimately have no parent, e.g. buildings outside any named village (the villages cover
only part of the AOI).

**SQL views** (saved in the GeoPackage, always up to date):

| view | purpose |
|---|---|
""" + "\n".join(f"| `{k}` | {v.strip().splitlines()[0][:0]}{ {'v_village_exposure': 'buildings, corridor and low-lying counts per village', 'v_reach_exposure': 'exposure per 100 m river reach', 'v_critical_facilities_at_risk': 'schools/clinics within 300 m or < 3 m above river', 'v_buildings_described': 'buildings with domain labels, land use and village names'}[k]} |" for k, v in VIEWS.items()) + f"""

Example query result, `v_village_exposure` (top 10 by low-lying buildings):

{md_table(ve)}

`v_critical_facilities_at_risk` returns **{len(crit)}** schools, hospitals and clinics.

# 7. Clean database contents

| group | content |
|---|---|
| Feature classes | {', '.join(f'`{k}`' for k in O['layers'])} |
| Domains | `dom_building_type`, `dom_road_class`, `dom_amenity`, `dom_landuse`, `dom_waterway`, `dom_surface` |
| Relates | {', '.join(f'`{r[0]}`' for r in RELATES)} + `gpkgext_relations` |
| Views | {', '.join(f'`{v}`' for v in VIEWS)} |
| QA tables | `qa_cleaning_log`, `qa_topology_before_after`, `qa_feature_counts`, `qa_attribute_completeness`, `qa_fk_integrity`, `topo_rules`, `meta_joins`, `meta_relates` |
| Raster coverages | `rst_cop_dem_30m`, `rst_height_above_river_30m`, `rst_worldcover_10m`, `rst_s2_ndvi_10m` |

# 8. Residual issues and fitness for use

* Both DEMs are surface models with metre-level relative disagreement. Flood depth estimates therefore carry metre-level
  uncertainty, and HAND-based classes should use wide bands (e.g. < 3 m, 3–6 m).
* There is no independent ground truth (GNSS survey) for absolute accuracy. A field GNSS campaign of 20–30 points
  would close this gap.
* OSM attribute completeness is low (building use and levels), while footprint completeness is high.
* Epochs differ (2000–2026), and informal housing changes quickly. Sentinel-2 2025 is closest to OSM 2026.
* The data are **fit for** settlement-scale exposure mapping (buildings, villages, 100 m reaches). They are **not fit
  for** parcel-level flood depth or engineering design.
"""
    p = C.REPORTS / "M4_Data_Quality_Report.md"
    p.write_text(md); publish(p)


def build(O):
    maps(O)
    reports(O)
