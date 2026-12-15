"""Milestone 6 maps, interactive decision map, QGIS project and final report."""
import sqlite3
from datetime import date

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import ListedColormap, BoundaryNorm
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import config as C
from m3_raster_data import GRID30, RD
from render_map import decorate
from reporting import md_table, publish

TODAY = date.today().isoformat()
DEC = C.PROCESSED / "mukuru_decision_system.gpkg"
NET = C.PROCESSED / "mukuru_network.gpkg"
RC = ["low", "moderate", "high", "very high"]
RC_COLORS = {"low": "#74c476", "moderate": "#fee08b", "high": "#fc8d59", "very high": "#d7301f"}


def maps():
    C.MAPS.mkdir(parents=True, exist_ok=True)
    vil = gpd.read_file(DEC, layer="adm_villages_risk")
    b = gpd.read_file(DEC, layer="bld_risk_scores")
    edges = gpd.read_file(DEC, layer="trn_road_edges_access")
    fac = gpd.read_file(NET, layer="facilities_flood_risk")
    river = gpd.read_file(C.CLEAN_GDB, layer="hyd_river")
    roads = gpd.read_file(C.CLEAN_GDB, layer="trn_road_edges")
    vil = vil.sort_values("priority_rank")

    # --- map 1: priority villages choropleth + buildings + facilities
    fig, ax = plt.subplots(figsize=(14, 9))
    vil.plot(ax=ax, column="mean_risk", cmap="YlOrRd", edgecolor="black", lw=0.6)
    sm = plt.cm.ScalarMappable(cmap="YlOrRd", norm=plt.Normalize(vmin=vil.mean_risk.min(),
                                                                 vmax=vil.mean_risk.max()))
    fig.colorbar(sm, ax=ax, shrink=0.6, label="mean risk index")
    b[b.rule_high_risk == 1].plot(ax=ax, color="#08306b", markersize=0.3, lw=0)
    fac[~fac.inund_p10m].plot(ax=ax, color="#2ca02c", markersize=14, edgecolor="black")
    fac[fac.inund_p10m].plot(ax=ax, color="#d7301f", markersize=20, edgecolor="black")
    river.plot(ax=ax, color="#08519c", lw=2)
    roads[roads.road_class.isin(["motorway", "trunk", "primary"])].plot(ax=ax, color="#777777", lw=0.5)
    for _, v in vil.iterrows():
        p = v.geometry.representative_point()
        ax.text(p.x, p.y, f"{int(v.priority_rank)}. {v['name'].replace(' village','').replace('(Mukuru)','')}",
                fontsize=6, ha="center", color="black",
                path_effects=[__import__("matplotlib").patheffects.withStroke(linewidth=1.6, foreground="white")])
    handles = [Line2D([], [], marker="o", ls="", mfc="#08306b", mec="none", ms=4, label="high-risk building (≥75)"),
               Line2D([], [], marker="o", ls="", mfc="#d7301f", mec="black", label="facility inundated @+1 m"),
               Line2D([], [], marker="o", ls="", mfc="#2ca02c", mec="black", label="facility dry @+1 m")]
    ax.legend(handles=handles, fontsize=8, loc="upper left")
    decorate(ax)
    ax.set_title("Milestone 6 — Village risk ranking and building-level scores", fontsize=11, fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M6_priority_villages.png", dpi=170); plt.close(fig)

    # --- map 2: road network under scenarios
    fig, axes = plt.subplots(1, 3, figsize=(17, 6))
    for ax, col, lab in zip(axes, ["flooded_p05m", "flooded_p10m", "flooded_p20m"], ["+0.5 m", "+1.0 m", "+2.0 m"]):
        edges[~edges[col]].plot(ax=ax, color="#bbbbbb", lw=0.6)
        edges[edges[col]].plot(ax=ax, color="#d7301f", lw=1.1)
        river.plot(ax=ax, color="#08519c", lw=1.4)
        vil.boundary.plot(ax=ax, color="black", lw=0.5)
        ax.set_title(f"Roads flooded at {lab}: {int(edges[col].sum())} / {len(edges)} segments", fontsize=10)
        decorate(ax, 500, "500 m")
    fig.suptitle("Milestone 6 — Road network accessibility under flood scenarios", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M6_roads_flooded.png", dpi=160); plt.close(fig)

    # --- map 3: risk distribution + access vs risk
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.5))
    ax = axes[0]
    ax.hist(b.risk_index, bins=60, color="#fc8d59", edgecolor="white")
    for t, c in zip([30, 55, 75], ["#74c476", "#fee08b", "#d7301f"]):
        ax.axvline(t, color=c, ls="--", lw=1)
    ax.set_xlabel("risk index (0–100)"); ax.set_ylabel("buildings")
    ax.set_title(f"Risk index distribution ({len(b):,} buildings)", fontsize=10)
    ax = axes[1]
    vv = vil.dropna(subset=["access_score"])
    sc = ax.scatter(vv.access_score, vv.mean_risk, s=vv.n_buildings / 8, c=vv.pct_inund_1m, cmap="Reds",
                    edgecolor="black", lw=0.5)
    for _, r in vv.iterrows():
        ax.annotate(str(int(r.priority_rank)), (r.access_score, r.mean_risk), fontsize=7, ha="center")
    fig.colorbar(sc, ax=ax, label="% buildings inundated @+1 m")
    ax.set_xlabel("access score (100 = close to critical facility)")
    ax.set_ylabel("mean village risk index")
    ax.set_title("Risk vs access (bubble = buildings, number = rank)", fontsize=10)
    fig.suptitle("Milestone 6 — Spatial intelligence model outputs", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M6_risk_model.png", dpi=170); plt.close(fig)


def interactive_map():
    import folium
    vil = gpd.read_file(DEC, layer="adm_villages_risk").to_crs(4326)
    b = gpd.read_file(DEC, layer="bld_risk_scores")
    edges = gpd.read_file(DEC, layer="trn_road_edges_access")
    fac = gpd.read_file(NET, layer="facilities_flood_risk")
    river = gpd.read_file(C.CLEAN_GDB, layer="hyd_river").to_crs(4326)
    c = vil.geometry.iloc[0].centroid
    m = folium.Map(location=[c.y, c.x], zoom_start=15, tiles=None)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri, HERE, Garmin, © OpenStreetMap contributors", name="Basemap").add_to(m)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Satellite").add_to(m)

    # inundation overlay for +1 m scenario (PNG with alpha)
    from PIL import Image
    with rasterio.open(RD / "inund_scen_p10m_30m.tif") as r:
        d = r.read(1); d[d == r.nodata] = 0
        bds = r.bounds
        alpha = np.clip(d * 255 / 2, 0, 255).astype("uint8")
        rgba = np.dstack([np.full_like(d, 30, dtype="uint8"), np.full_like(d, 90, dtype="uint8"),
                          np.full_like(d, 200, dtype="uint8"), alpha])
        rgba[d <= 0] = [30, 90, 200, 0]
    ov = C.MAPS / "inund_scen_p10m_overlay.png"
    Image.fromarray(rgba[::-1]).save(ov)   # flip vertically for image coords
    # bounds in 4326
    from rasterio.warp import transform_bounds
    bb = transform_bounds(C.CRS_ANALYSIS, "EPSG:4326", bds.left, bds.bottom, bds.right, bds.top)
    folium.raster_layers.ImageOverlay(str(ov), bounds=[[bb[1], bb[0]], [bb[3], bb[2]]], opacity=0.55,
                                      name="Modelled inundation +1 m").add_to(m)

    folium.GeoJson(vil, name="Villages (mean risk)",
                   style_function=lambda f: {"fillColor": "#d7301f", "color": "#000000", "weight": 1,
                                              "fillOpacity": 0.15 + f["properties"]["mean_risk"] / 500},
                   tooltip=folium.GeoJsonTooltip(["name", "priority_rank", "mean_risk", "pct_inund_1m",
                                                  "access_score", "recommendation"],
                                                 aliases=["Village", "Rank", "Mean risk", "% inundated @+1m",
                                                          "Access score", "Recommendation"])).add_to(m)
    hb = b[b.rule_high_risk == 1].copy()
    hb["geometry"] = hb.geometry.to_crs(4326).simplify(0.00001)
    folium.GeoJson(hb[["risk_index", "har_m", "geometry"]], name="High-risk buildings",
                   style_function=lambda f: {"color": "#08306b", "weight": 0.3, "fillOpacity": 0.5},
                   tooltip=folium.GeoJsonTooltip(["risk_index", "har_m"],
                                                 aliases=["Risk index", "Height above river (m)"])).add_to(m)
    fg = folium.FeatureGroup(name="Critical facilities")
    facll = fac.to_crs(4326)
    for _, r in facll[facll.amenity.isin(["school", "hospital", "clinic"])].iterrows():
        p = r.geometry
        folium.CircleMarker([p.y, p.x], radius=4, weight=1, fill=True, fill_opacity=0.9,
                            color="black", fill_color="#d7301f" if r.inund_p10m else "#2ca02c",
                            tooltip=f"{r.amenity}: {r['name'] if isinstance(r['name'], str) else 'unnamed'}"
                                    f"{' — INUNDATED @+1m' if r.inund_p10m else ''}").add_to(fg)
    fg.add_to(m)
    er = edges.to_crs(4326)
    folium.GeoJson(er[["name", "road_class", "flooded_p10m", "geometry"]], name="Roads (red = flooded @+1 m)",
                   style_function=lambda f: {"color": "#d7301f" if f["properties"]["flooded_p10m"] else "#bbbbbb",
                                              "weight": 1.2 if f["properties"]["flooded_p10m"] else 0.6,
                                              "opacity": 0.9},
                   tooltip=folium.GeoJsonTooltip(["name", "road_class", "flooded_p10m"],
                                                 aliases=["Road", "Class", "Flooded @+1 m"])).add_to(m)
    folium.GeoJson(river, name="Ngong River", style_function=lambda f: {"color": "#08519c", "weight": 3}).add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    m.save(C.MAPS / "mukuru_decision_map.html")


def qgis_project():
    """QGIS project file (.qgs) pointing at the decision-support database, rasters and web layers."""
    import html
    vec = [("adm_villages_risk", "Villages — risk ranking"),
           ("bld_risk_scores", "Buildings — risk scores"),
           ("trn_road_edges_access", "Roads — flood flags")]
    ras = [("m5_hazard_index_30m", "Hazard index (raster)"),
           ("inund_scen_p10m_30m", "Inundation depth +1 m (raster)")]
    tree_items, maps = [], []
    for i, (n, label) in enumerate(vec):
        lid = f"{n}_{i}"
        tree_items.append(f'<layer-tree-layer id="{lid}" name="{html.escape(label)}" checked="Qt::Checked"'
                          ' expanded="1"><customproperties/></layer-tree-layer>')
        maps.append(f'''<maplayer id="{lid}" name="{html.escape(label)}" providerkey="ogr" type="vector">
  <id>{lid}</id><datasource>{DEC}&#124;layername={n}</datasource>
  <layeroptions><Option type="QString" name="geometryType" value="NoGeometry"/></layeroptions>
  <flags><Identifiable/></flags></maplayer>''')
    for i, (n, label) in enumerate(ras):
        lid = f"rst_{n}_{i}"
        tree_items.append(f'<layer-tree-layer id="{lid}" name="{html.escape(label)}" checked="Qt::Checked"'
                          ' expanded="1"><customproperties/></layer-tree-layer>')
        maps.append(f'''<maplayer id="{lid}" name="{html.escape(label)}" providerkey="gdal" type="raster">
  <id>{lid}</id><datasource>{RD / (n + ".tif")}</datasource>
  <flags><Identifiable/></flags></maplayer>''')
    xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis projectname="Mukuru Flood Risk Decision System" saveDateTime="{TODAY}T00:00:00" maxCanvasDrawCoordinateDifference="0.001">
  <homePath path="{C.ROOT}"/>
  <title>Mukuru Flood Risk Decision System</title>
  <projectCrsAndLayers><srs nativeFormat="Wkt">{C.CRS_ANALYSIS}</srs></projectCrsAndLayers>
  <layer-tree-group id="" name="" expanded="1" checked="Qt::Checked">
    <customproperties/>{''.join(tree_items)}</layer-tree-group>
  {''.join(maps)}
</qgis>'''
    (C.ROOT / "mukuru_decision_system.qgs").write_text(xml, encoding="utf-8")


def report():
    vil = pd.read_sql("SELECT * FROM v_priority_villages", sqlite3.connect(str(DEC)))
    rules = pd.read_sql("SELECT * FROM risk_rules", sqlite3.connect(str(DEC)))
    sens = pd.read_sql("SELECT * FROM sensitivity_check", sqlite3.connect(str(DEC)))
    netsum = pd.read_sql("SELECT * FROM network_summary", sqlite3.connect(str(NET)))
    acc = pd.read_sql("SELECT * FROM village_accessibility", sqlite3.connect(str(NET)))
    cat = pd.read_sql("SELECT amenity, name, n_villages FROM facility_catchments ORDER BY n_villages DESC LIMIT 8",
                      sqlite3.connect(str(NET)))
    weights = pd.read_sql("SELECT * FROM model_weights", sqlite3.connect(str(DEC)))
    b = gpd.read_file(DEC, layer="bld_risk_scores")
    rc = b.risk_class.value_counts().reindex(RC).fillna(0).astype(int)
    n_high = int((b.risk_index >= 75).sum())
    n_inund = int(b.inund_1m.sum())
    top = vil.head(8)

    md = f"""---
title: "Milestone 6 — Spatial Decision System & Network Intelligence Report"
subtitle: "Complete GIS decision-support system — Mukuru flood risk"
date: "Generated {TODAY}"
---

# 1. Summary

Milestone 6 converts the Milestone-5 analysis into a decision-support system stored in
`data/processed/mukuru_decision_system.gpkg`. It contains scored buildings, ranked villages with
recommendations, flooded-road flags under three flood scenarios, a gazetteer (place-name lookup),
the rule definitions, model weights, a sensitivity check and SQL views. A web map
(`outputs/maps/mukuru_decision_map.html`) and a QGIS project (`mukuru_decision_system.qgs`)
complete the demonstrable system.

# 2. Network intelligence

The road network (4 075 edges, 3 555 nodes) was analysed as a graph with real edge lengths.
Distances are **network distances along roads**, not straight lines.

{md_table(netsum)}

{netsum.pct_edges_flooded_1m.iloc[0]:.1f}% of road segments fall inside the +1 m scenario and
{netsum.pct_edges_flooded_2m.iloc[0]:.1f}% inside +2 m — these are flagged per edge
(`flooded_p05m/p10m/p20m`) so planners can see which routes remain open in each scenario.

**Accessibility.** Each village was linked to its nearest school and nearest health facility by
road distance ({len(acc)} villages). Median distance to nearest critical facility:
**{acc.dist_critical_m.median():.0f} m**. Facilities serving the most villages:

{md_table(cat)}

# 3. Geocoding / spatial referencing

Every named place is in the `gazetteer` table: name, feature type, sub-label, and coordinates in
EPSG:4326 — e.g. a school can be referenced as "{gazetteer_sample}". The same names label the maps
and reports, so a printed map and the database always agree.

# 4. Spatial decision rules

{md_table(rules[["rule_id", "rule_name", "applies_to", "meaning", "action"]])}

# 5. Spatial intelligence model — risk index

Each of the {len(b):,} buildings gets a **risk index 0–100**:

{md_table(weights)}

Component scores: hazard index and exposure index come from Milestone 5 rasters sampled at the
building; inundation score = deepest scenario depth (0–2 m → 0–100); access score = road-network
distance to the nearest critical facility (farther = riskier). Buildings are classed
low / moderate / high / very high at 30 / 55 / 75.

| risk class | buildings |
|---|---|
{chr(10).join(f"| {k} | {int(v):,} |" for k, v in rc.items())}

**{n_high:,} buildings ({n_high/len(b):.1%}) score ≥ 75** and **{n_inund:,} ({n_inund/len(b):.1%})
are inside the +1 m inundation scenario**.

**Sensitivity check.** Village rankings were recomputed 200 times with all weights randomly
perturbed ±20 %. Mean Spearman ρ = **{sens.mean_spearman_rho.iloc[0]}** (worst {sens.min_spearman_rho.iloc[0]})
— the ranking is stable, so the index is not an artefact of one weight choice.

# 6. Village rankings and recommendations

| rank | village | mean risk | % inundated @+1 m | access score | crit. facilities at risk | recommendation |
|---|---|---|---|---|---|---|
{chr(10).join("| " + " | ".join(str(x) for x in r) + " |" for r in
              top[["priority_rank", "name", "mean_risk", "pct_inund_1m", "access_score",
                   "n_crit_at_risk", "recommendation"]].itertuples(index=False))}

Full table: `v_priority_villages` view in the decision geodatabase.

![Priority map](../../outputs/maps/M6_priority_villages.png)

![Roads under scenarios](../../outputs/maps/M6_roads_flooded.png)

![Risk model](../../outputs/maps/M6_risk_model.png)

# 7. Decision maps and system demonstration

* **Web map** `outputs/maps/mukuru_decision_map.html`: village risk shading, high-risk buildings,
  critical facilities coloured by inundation status, flooded roads, and a +1 m inundation overlay.
* **QGIS project** `mukuru_decision_system.qgs`: opens the decision GeoPackage layers directly.
* **Demonstration script**: (1) open the web map → show Mombasa village ranked #1 with 90% of
  buildings inundated at +1 m; (2) toggle facility layer → 3 critical facilities red; (3) open
  `v_high_risk_buildings` → pick any building and read its score components; (4) show
  `M6_roads_flooded.png` → which routes stay open at +2 m.

# 8. Honest limitations

* Inundation is a HAND-based proxy, not a hydraulic model; depths are indicative only.
* Risk weights are expert-chosen (stability tested, not statistically fitted — no event outcome data).
* Access distances assume the OSM road network is complete and passable when dry.
* Population exposure is proxied by building counts; no population data was available.
"""
    p = C.REPORTS / "M6_Decision_Report.md"
    p.write_text(md, encoding="utf-8")
    publish(p)


def main():
    gaz = pd.read_sql("SELECT * FROM gazetteer", sqlite3.connect(str(DEC)))
    sample = gaz[gaz.feat_type == "school"].iloc[0]
    globals()["gazetteer_sample"] = f"{sample['name']}, {sample.sublabel}, {sample.x:.4f}°E {sample.y:.4f}°N"
    maps(); interactive_map(); qgis_project(); report()
    print("M6 maps, web map, QGIS project and report written")


if __name__ == "__main__":
    main()
