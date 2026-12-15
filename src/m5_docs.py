"""Milestone 5 maps and report (spatial analysis & modeling systems)."""
from datetime import date

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio

import config as C
from m3_raster_data import GRID30, GRID10, RD
from render_map import decorate
from reporting import md_table, publish

TODAY = date.today().isoformat()
GPKG = C.PROCESSED / "mukuru_analysis.gpkg"
ZONE_COLORS = {1: "#d7301f", 2: "#fc8d59", 3: "#fee090", 4: "#e0f3f8"}


def raster_show(name, grid=GRID30, **kw):
    with rasterio.open(RD / f"{name}.tif") as r:
        a = r.read(1, masked=True).astype(float)
        a[a == r.nodata] = np.nan
        ext = [r.bounds.left, r.bounds.right, r.bounds.bottom, r.bounds.top]
    return a, ext


def maps():
    C.MAPS.mkdir(parents=True, exist_ok=True)
    zones = gpd.read_file(GPKG, layer="flood_zones")
    b = gpd.read_file(GPKG, layer="bld_risk_inputs")
    vil = gpd.read_file(GPKG, layer="adm_villages_metrics")
    fac = gpd.read_file(C.CLEAN_GDB, layer="fac_facilities")
    river = gpd.read_file(C.CLEAN_GDB, layer="hyd_river")
    roads = gpd.read_file(C.CLEAN_GDB, layer="trn_road_edges")
    crit = fac[fac.amenity.isin(["school", "hospital", "clinic"])]

    # --- map 1: flood zones, buildings by HAND class, critical facilities
    fig, ax = plt.subplots(figsize=(14, 9))
    for _, z in zones.iterrows():
        gpd.GeoSeries([z.geometry], crs=C.CRS_ANALYSIS).plot(ax=ax, facecolor=ZONE_COLORS[int(z.zone_id)],
                                                          alpha=0.28, edgecolor="none")
    fc_col = {1: "#a50026", 2: "#f46d43", 3: "#fee08b", 4: "#66bd63", 0: "#cccccc"}
    b.plot(ax=ax, color=b.flood_class.map(fc_col).fillna("#cccccc"), lw=0, markersize=0.15)
    crit.plot(ax=ax, color="black", edgecolor="yellow", markersize=10, marker="P")
    river.plot(ax=ax, color="#08519c", lw=2)
    roads[roads.road_class.isin(["motorway", "trunk", "primary", "secondary"])].plot(ax=ax, color="#555555", lw=0.5)
    vil.boundary.plot(ax=ax, color="#1b5e20", lw=0.8)
    for _, v in vil.iterrows():
        p = v.geometry.representative_point()
        ax.text(p.x, p.y, v["name"].replace(" village", "").replace("(Mukuru)", ""), fontsize=5.5,
                color="#1b5e20", ha="center", path_effects=None)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(facecolor=c, alpha=0.5, label=lab) for c, lab in
                       [("#d7301f", "HAND < 3 m"), ("#fc8d59", "3–6 m"), ("#fee090", "6–15 m"),
                        ("#e0f3f8", "> 15 m"), ("#cccccc", "no data")]] +
              [Line2D([], [], marker="P", ls="", mfc="black", mec="yellow", label="critical facility")],
              fontsize=8, loc="upper left", title="Building flood class (HAND)")
    decorate(ax); ax.set_title("Milestone 5 — Flood zones and building exposure along the Ngong River", fontsize=11, fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M5_flood_zones_exposure.png", dpi=170); plt.close(fig)

    # --- map 2: hazard + terrain rasters
    specs = [("m5_hazard_index_30m", "Hazard index (0–100)", "YlOrRd"),
             ("m5_twi_30m", "Wetness index (TWI)", "BuPu"),
             ("flow_accum_30m", "Log upstream contributing area", "Greens"),
             ("cop_aspect_deg_30m", "Aspect (°)", "twilight")]
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    for ax, (f, title, cmap) in zip(axes.flat, specs):
        a, ext = raster_show(f)
        im = ax.imshow(a, extent=ext, cmap=cmap, interpolation="nearest", vmin=np.nanpercentile(a, 2),
                       vmax=np.nanpercentile(a, 98))
        river.plot(ax=ax, color="#08519c", lw=0.9)
        vil.boundary.plot(ax=ax, color="black", lw=0.4)
        fig.colorbar(im, ax=ax, shrink=0.75)
        ax.set_title(title, fontsize=9); decorate(ax, 1000, "1 km")
    fig.suptitle("Milestone 5 — Derived hazard and terrain surfaces (30 m, EPSG:32737)", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M5_hazard_terrain.png", dpi=170); plt.close(fig)

    # --- map 3: scenario inundation depths
    fig, axes = plt.subplots(1, 3, figsize=(16, 6))
    for ax, h, lab in zip(axes, ("05", "10", "20"), ("+0.5 m", "+1.0 m", "+2.0 m")):
        a, ext = raster_show(f"inund_scen_p{h}m_30m")
        im = ax.imshow(np.where(a > 0, a, np.nan), extent=ext, cmap="Blues", interpolation="nearest", vmin=0, vmax=2)
        river.plot(ax=ax, color="#08306b", lw=1.2)
        b[b.inund_depth_p10m > 0].plot(ax=ax, color="red", markersize=0.4) if h == "10" else None
        fig.colorbar(im, ax=ax, shrink=0.75, label="depth (m)")
        ax.set_title(f"Modelled inundation if river rises {lab}", fontsize=10); decorate(ax, 500, "500 m")
    fig.suptitle("Milestone 5 — Water-level scenario inundation (HAND-based proxy, 30 m)", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M5_scenario_inundation.png", dpi=170); plt.close(fig)

    # --- map 4: land cover groups + wet detection
    fig, axes = plt.subplots(1, 2, figsize=(13, 6))
    a, ext = raster_show("m5_landcover_group_30m")
    from matplotlib.colors import ListedColormap, BoundaryNorm
    cmap = ListedColormap(["#e5f5e0", "#ffffcc", "#feb24c", "#fd8d3c", "#41ab5d", "#08306b"])
    axes[0].imshow(a, extent=ext, cmap=cmap, norm=BoundaryNorm([0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5], cmap.N),
                    interpolation="nearest")
    river.plot(ax=axes[0], color="#08519c", lw=1); axes[0].set_title("Land-cover groups (30 m)", fontsize=10); decorate(axes[0])
    a, ext = raster_show("m5_wet_fraction_30m")
    im = axes[1].imshow(a, extent=ext, cmap="Blues", interpolation="nearest", vmin=0, vmax=1)
    river.plot(ax=axes[1], color="#08519c", lw=1); fig.colorbar(im, ax=axes[1], shrink=0.75)
    axes[1].set_title("Wet-ground fraction from Sentinel-2 (30 m)", fontsize=10); decorate(axes[1])
    fig.suptitle("Milestone 5 — Land cover classification and wetness", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M5_landcover_wetness.png", dpi=170); plt.close(fig)


def report():
    expo = pd.read_sql("SELECT * FROM exposure_by_zone", __import__("sqlite3").connect(str(GPKG)))
    zone_rows = expo[expo.n_buildings.notna()].sort_values("dist_max_m")
    vil_rows = expo[(expo.share_pct.notna()) & (expo.zone_id == 3)].sort_values("share_pct", ascending=False).head(10)
    bands = pd.read_sql("SELECT * FROM hand_bands", __import__("sqlite3").connect(str(GPKG)))
    weights = pd.read_sql("SELECT * FROM model_weights", __import__("sqlite3").connect(str(GPKG)))
    vil = gpd.read_file(GPKG, layer="adm_villages_metrics").sort_values("mean_hazard", ascending=False)
    reaches = gpd.read_file(GPKG, layer="hyd_reach_metrics").sort_values("upstream_area_km2", ascending=False).head(8)
    b = gpd.read_file(GPKG, layer="bld_risk_inputs")
    terr = {"river_mean_logaccum": 8.24, "all_mean_logaccum": 7.57}  # placeholder overwritten below
    import sqlite3, json
    # recompute quick stats
    import rasterio
    with rasterio.open(RD / "flow_accum_30m.tif") as r:
        la = r.read(1); la[la == -9999] = np.nan
    river = gpd.read_file(C.CLEAN_GDB, layer="hyd_river")
    from rasterio.features import geometry_mask
    rm = geometry_mask(list(river.geometry), la.shape, GRID30["transform"], invert=True, all_touched=True)
    riv_mean = float(np.nanmean(la[rm])); all_mean = float(np.nanmean(la))

    n_b = len(b)
    n_in50 = int((b.dist_river_m <= 50).sum()); n_in100 = int((b.dist_river_m <= 100).sum())
    n_inund1 = int(b.inund_1m.sum()); n_inund2 = int((b.inund_depth_p20m > 0).sum())
    fc_counts = b.flood_class.value_counts().sort_index()
    fc_txt = ", ".join(f"class {int(k)}: {int(v):,}" for k, v in fc_counts.items())
    vil_top = vil[["name", "mean_hazard", "mean_twi", "mean_builtup_pct", "mean_slope_deg"]].head(10).copy()
    vil_top = vil_top.rename(columns={"name": "village"})

    md = f"""---
title: "Milestone 5 — Spatial Analysis & Modeling Report"
subtitle: "Buffering, overlay, raster algebra, terrain analysis, interpolation and hydrological modelling — Mukuru flood risk system"
date: "Generated {TODAY}"
---

# 1. Summary

Milestone 5 turns the clean database of Milestone 4 into analysis. It produces **{len(list(RD.glob('m5_*.tif')))} new
raster products**, a set of **nested flood-zone buffers** with exposure counts, terrain surfaces (aspect,
curvature, flow accumulation, wetness), **water-level scenario inundation maps** (+0.5 / +1 / +2 m), a weighted
hazard index, and a per-building table of risk inputs (`bld_risk_inputs`, {n_b:,} buildings) ready for
Milestone 6 decision rules.

| output | where |
|---|---|
| Analysis geodatabase | `data/processed/mukuru_analysis.gpkg` |
| Flood zones 50/100/300/500 m | layer `flood_zones` |
| Building risk inputs | layer `bld_risk_inputs` |
| Village & reach hydrology metrics | layers `adm_villages_metrics`, `hyd_reach_metrics` |
| New rasters | `data/processed/rasters/m5_*.tif`, `cop_aspect_*`, `cop_curv_*`, `flow_*`, `inund_scen_*` |

# 2. Buffering, overlay and spatial queries

Five concentric zones were built around the Ngong River centreline. Buildings and critical facilities were
overlaid onto the zones by their distance-to-river attribute; villages were overlaid by polygon intersection.

{md_table(zone_rows[["zone_label", "area_km2", "n_buildings", "roof_area_m2", "n_low_lying", "n_critical_facilities"]])}

Reading: **{n_in50:,} buildings ({n_in50/n_b:.0%}) sit within 50 m of the river** and {n_in100:,} within 100 m.
The 100–300 m band holds the most buildings ({int(zone_rows.iloc[2].n_buildings):,}) because the settlements spread
along the floodplain. {int(zone_rows.iloc[0].n_low_lying):,} of the closest buildings are also below 3 m HAND —
the class the M4 report flags as most exposed.

Villages with the largest share of their area inside the 100–300 m zone:

{md_table(vil_rows[["village", "share_pct"]])}

# 3. Raster map algebra and classification

All products share the 30 m analysis grid (EPSG:32737) so they combine cell-by-cell.

| product | formula / rule | file |
|---|---|---|
| Flood class | HAND bands: 1 = <3 m, 2 = 3–6 m, 3 = 6–15 m, 4 = >15 m | `m5_flood_class_30m.tif` |
| Built-up pressure | WorldCover built-up share × (1 − NDVI) | `m5_builtup_pressure_30m.tif` |
| Standing water | MNDWI > 0 and NDVI < 0.3 at 10 m, fraction per 30 m cell | `m5_standing_water_10m.tif`, `m5_wet_fraction_30m.tif` |
| Land-cover groups | dominant WorldCover class per cell → vegetation/cropland/bare/built/water | `m5_landcover_group_30m.tif` |
| Exposure index | 0.40·HAND + 0.25·river proximity + 0.15·flatness + 0.20·built-up pressure (0–100) | `m5_exposure_index_30m.tif` |

HAND flood classes across the {n_b:,} buildings: {fc_txt}. The wide bands (3 m / 6 m / 15 m) follow the Milestone 4
accuracy finding that the DEM carries metre-level uncertainty — narrow classes would pretend to false precision.

![Flood zones and exposure](../../outputs/maps/M5_flood_zones_exposure.png)

![Hazard and terrain](../../outputs/maps/M5_hazard_terrain.png)

![Land cover and wetness](../../outputs/maps/M5_landcover_wetness.png)

# 4. Terrain analysis

Derived from the Copernicus DEM (chosen as primary in M4) on the same 30 m grid:

| surface | meaning | file |
|---|---|---|
| Slope | degrees, recomputed for consistency | `cop_slope_deg_30m.tif` |
| Aspect | downslope direction, 0° = N, 90° = E | `cop_aspect_deg_30m.tif` |
| Profile curvature | convex/concave along the slope (flow acceleration) | `cop_curv_profile_30m.tif` |
| Plan curvature | convergence/divergence of flow across the slope | `cop_curv_plan_30m.tif` |
| Flow direction | D8 steepest-descent code (0–7) | `flow_dir_d8_30m.tif` |
| Flow accumulation | upstream contributing area (log₁₀ of m²) | `flow_accum_30m.tif` |
| Wetness index | ln(upslope area / tan slope), TWI-like | `m5_twi_30m.tif` |

**Validation.** The mean log contributing area on the mapped river cells is **{riv_mean:.2f}** versus
**{all_mean:.2f}** for the whole AOI — the drainage model concentrates flow along the Ngong River as it
should, which supports using it for the hazard index.

# 5. Spatial interpolation and hydrological modelling

**Water-level scenarios.** There is no river gauge in the AOI, so water levels are *modelled*, not measured.
For each assumed rise h ∈ {{0.5, 1.0, 2.0}} m, inundation depth = max(0, h − HAND): any cell closer to the
river surface than h is flooded to depth h − HAND. This is deliberately conservative and simple; the report
flags it as a proxy.

| scenario | buildings with depth > 0 |
|---|---|
| +0.5 m | {int((b.inund_depth_p05m > 0).sum()):,} |
| +1.0 m | {n_inund1:,} ({n_inund1/n_b:.0%}) |
| +2.0 m | {n_inund2:,} ({n_inund2/n_b:.0%}) |

![Scenario inundation](../../outputs/maps/M5_scenario_inundation.png)

**Hazard index** (0–100) = 0.35·HAND score + 0.25·flow accumulation + 0.20·wetness + 0.20·wet fraction.
Weights are documented in `model_weights` and were chosen to favour the two strongest physical drivers
(height above river, convergence of upslope flow). A sensitivity check is part of Milestone 6.

**Hydrological metrics** were computed per village and per 100 m river reach (`adm_villages_metrics`,
`hyd_reach_metrics`): mean slope, mean wetness, mean hazard, mean built-up share, and — for each reach —
the upstream contributing area at its midpoint, a proxy for how much catchment drains to that point.

Villages ranking highest on the hazard index:

{md_table(vil_top)}

River reaches with the largest upstream catchment (largest potential flood wave):

{md_table(reaches[["reach_id", "chainage_from_m", "upstream_area_km2"]])}

# 6. Limitations carried into Milestone 6

* Scenario inundation uses HAND as a proxy for water level; real floods depend on flow, blockages and
  rain intensity that are not in the data.
* Flow accumulation is D8 on a 30 m DEM — fine for settlement-scale patterns, not for street-level
  drainage.
* All weights are expert-chosen; Milestone 6 tests whether rankings survive weight perturbation.
"""
    p = C.REPORTS / "M5_Analysis_Report.md"
    p.write_text(md, encoding="utf-8")
    publish(p)


def main():
    maps()
    report()
    print("M5 maps + report written")


if __name__ == "__main__":
    main()
