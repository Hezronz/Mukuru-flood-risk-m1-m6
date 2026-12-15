"""Render Milestone-1 maps: study area map, raster layers, CRS comparison, interactive web map."""
import json

import contextily as cx
import folium
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.patheffects as pe
import numpy as np
import rasterio
from matplotlib.lines import Line2D
from mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar
from shapely.geometry import box

import config as C

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})
L = {n: gpd.read_file(C.GPKG, layer=n) for n in
     ["aoi", "river", "streams", "river_corridor", "villages", "landuse", "buildings", "roads", "facilities"]}
HALO = [pe.withStroke(linewidth=2.5, foreground="white")]


def decorate(ax, length=500, label="500 m"):
    ax.add_artist(AnchoredSizeBar(ax.transData, length, label, "lower left", pad=0.6, frameon=True,
                                  size_vertical=12, fontproperties={"size": 8}))
    ax.annotate("N", xy=(0.965, 0.95), xytext=(0.965, 0.84), xycoords="axes fraction", ha="center",
                fontsize=12, fontweight="bold", arrowprops=dict(facecolor="black", width=4, headwidth=12))
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.tick_params(labelsize=7)


def study_area_map():
    fig, ax = plt.subplots(figsize=(13, 8.5))
    aoi = L["aoi"]
    aoi.boundary.plot(ax=ax, color="black", lw=1.2, ls="--")
    lu = L["landuse"]
    lu[lu.landuse == "industrial"].plot(ax=ax, color="#c9b8d9", alpha=0.45, lw=0)
    L["river_corridor"].plot(ax=ax, color="#4fa3e0", alpha=0.18, edgecolor="#1f6fb2", lw=0.8, hatch="///")
    b = L["buildings"]
    b[~b.in_corridor].plot(ax=ax, color="#8c8c8c", lw=0)
    b[b.in_corridor].plot(ax=ax, color="#d7301f", lw=0)
    L["roads"][L["roads"].highway.isin(["motorway", "trunk", "primary", "secondary"])].plot(ax=ax, color="#f6a21c", lw=1.6)
    L["villages"].boundary.plot(ax=ax, color="#2b8a3e", lw=0.9)
    L["streams"].plot(ax=ax, color="#1f78b4", lw=0.8)
    L["river"].plot(ax=ax, color="#08519c", lw=2.6)
    fac = L["facilities"]
    fac[fac.amenity == "school"].plot(ax=ax, color="#ffd92f", edgecolor="black", markersize=14, marker="s", lw=0.4)
    fac[fac.amenity.isin(["hospital", "clinic"])].plot(ax=ax, color="white", edgecolor="#d7301f", markersize=26, marker="P", lw=0.8)
    for _, r in L["villages"].iterrows():
        p = r.geometry.representative_point()
        ax.text(p.x, p.y, r["name"].replace(" village", "").replace("(Mukuru)", ""), fontsize=6.5, color="#1b5e20",
                ha="center", path_effects=HALO)
    rp = L["river"].geometry.iloc[0].interpolate(0.22, normalized=True)
    ax.text(rp.x, rp.y + 120, "Ngong River", color="#08519c", fontsize=10, fontstyle="italic",
            fontweight="bold", path_effects=HALO, rotation=18)
    cx.add_basemap(ax, crs=C.CRS_ANALYSIS, source=cx.providers.Esri.WorldGrayCanvas, zoom=15, attribution_size=6)
    minx, miny, maxx, maxy = aoi.total_bounds
    ax.set_xlim(minx - 100, maxx + 100); ax.set_ylim(miny - 100, maxy + 100)
    ax.set_xlabel("Easting (m) — WGS 84 / UTM zone 37S (EPSG:32737)"); ax.set_ylabel("Northing (m)")
    decorate(ax)
    ax.set_title("Milestone 1 — Study Area: Mukuru Informal Settlements along the Ngong River, Nairobi",
                 fontsize=12, fontweight="bold", loc="left")
    handles = [
        Line2D([], [], color="#08519c", lw=2.6, label="Ngong River (OSM)"),
        Line2D([], [], color="#1f78b4", lw=0.8, label="Tributary streams"),
        mpatches.Patch(facecolor="#4fa3e0", alpha=0.35, edgecolor="#1f6fb2", hatch="///",
                       label=f"{C.RIVER_CORRIDOR_M} m river corridor"),
        mpatches.Patch(color="#d7301f", label="Buildings inside corridor"),
        mpatches.Patch(color="#8c8c8c", label="Other buildings"),
        mpatches.Patch(facecolor="none", edgecolor="#2b8a3e", label="Named settlement villages"),
        mpatches.Patch(color="#c9b8d9", alpha=0.6, label="Industrial land use"),
        Line2D([], [], color="#f6a21c", lw=1.6, label="Major roads"),
        Line2D([], [], marker="s", ls="", mfc="#ffd92f", mec="black", label="Schools"),
        Line2D([], [], marker="P", ls="", mfc="white", mec="#d7301f", ms=8, label="Health facilities"),
        Line2D([], [], color="black", ls="--", label="Area of interest (AOI)"),
    ]
    ax.legend(handles=handles, loc="upper left", fontsize=7.5, framealpha=0.92, title="Legend", title_fontsize=8)

    inset = ax.inset_axes([0.79, 0.03, 0.2, 0.3])
    world = gpd.read_file(f"zip://{C.RAW / 'ne_110m_admin_0_countries.zip'}")
    kenya = world[world.ADMIN == "Kenya"]
    world.plot(ax=inset, color="#eeeeee", edgecolor="#999999", lw=0.4)
    kenya.plot(ax=inset, color="#fdd49e", edgecolor="#b30000", lw=0.8)
    c = L["aoi"].to_crs(4326).geometry.iloc[0].centroid
    inset.plot(c.x, c.y, marker="*", color="#b30000", ms=11, mec="black")
    inset.text(c.x + 0.5, c.y - 0.6, "Nairobi /\nMukuru", fontsize=6.5)
    inset.text(37.3, 1.5, "KENYA", fontsize=7, fontweight="bold", ha="center")
    inset.set_xlim(33.5, 42.5); inset.set_ylim(-5, 5.5); inset.set_xticks([]); inset.set_yticks([])
    inset.text(0.03, 0.95, "Location", transform=inset.transAxes, fontsize=7, va="top", fontweight="bold")

    nb = len(b); nc = int(b.in_corridor.sum())
    txt = (f"AOI area: {aoi.area_km2.iloc[0]:.2f} km²\nRiver length in AOI: {L['river'].length_m.iloc[0] / 1000:.2f} km\n"
           f"Buildings mapped: {nb:,}\nBuildings ≤{C.RIVER_CORRIDOR_M} m of river: {nc:,} ({nc / nb:.0%})")
    ax.text(0.79, 0.375, txt, transform=ax.transAxes, fontsize=7.5, va="bottom",
            bbox=dict(boxstyle="round", fc="white", ec="#666666", alpha=0.92))
    fig.text(0.01, 0.005, "Data: © OpenStreetMap contributors (ODbL); basemap © Esri, HERE, Garmin, OSM. CRS: EPSG:32737.",
             fontsize=6.5, color="#555555")
    fig.tight_layout()
    fig.savefig(C.MAPS / "01_study_area_map.png", dpi=220)
    plt.close(fig)


def raster_panel():
    specs = [("dem_utm37s_30m", "Elevation (m a.s.l.)", "terrain"),
             ("slope_deg_30m", "Slope (degrees)", "YlOrBr"),
             ("dist_river_m_30m", "Euclidean distance to Ngong River (m)", "Blues_r"),
             ("building_cover_pct_30m", "Building footprint cover (%)", "magma_r")]
    fig, axes = plt.subplots(2, 2, figsize=(13, 8.6))
    for ax, (f, title, cmap) in zip(axes.flat, specs):
        with rasterio.open(C.PROCESSED / f"{f}.tif") as s:
            a = s.read(1, masked=True)
            ext = [s.bounds.left, s.bounds.right, s.bounds.bottom, s.bounds.top]
        im = ax.imshow(a, extent=ext, cmap=cmap, interpolation="nearest")
        L["river"].plot(ax=ax, color="#08519c" if f != "dem_utm37s_30m" else "black", lw=1.2)
        L["aoi"].boundary.plot(ax=ax, color="black", lw=0.6, ls="--")
        fig.colorbar(im, ax=ax, shrink=0.8)
        ax.set_title(f"{title}\n{f}.tif — {s.width}×{s.height} cells @ {C.RASTER_RES_M} m", fontsize=9)
        decorate(ax, 1000, "1 km")
    fig.suptitle("Milestone 1 — Raster (field) representation of the study area, EPSG:32737",
                 fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(C.MAPS / "02_raster_layers.png", dpi=200)
    plt.close(fig)


def crs_comparison():
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    for ax, crs, lab in [(axes[0], C.CRS_STORAGE, "Geographic WGS 84 (EPSG:4326) — degrees"),
                         (axes[1], C.CRS_ANALYSIS, "Projected WGS 84 / UTM 37S (EPSG:32737) — metres")]:
        L["river_corridor"].to_crs(crs).plot(ax=ax, color="#4fa3e0", alpha=0.3)
        L["villages"].to_crs(crs).plot(ax=ax, color="#2b8a3e", alpha=0.4)
        L["river"].to_crs(crs).plot(ax=ax, color="#08519c", lw=2)
        L["aoi"].to_crs(crs).boundary.plot(ax=ax, color="black", ls="--")
        ax.grid(True, ls=":", lw=0.6)
        ax.set_title(lab, fontsize=10)
        ax.ticklabel_format(useOffset=False, style="plain")
        ax.tick_params(labelsize=7)
    corr = L["river_corridor"]
    deg_area = corr.to_crs(4326).geometry.iloc[0].area
    axes[0].set_xlabel("Longitude (°E)"); axes[0].set_ylabel("Latitude (°)")
    axes[1].set_xlabel("Easting (m)"); axes[1].set_ylabel("Northing (m)")
    axes[0].text(0.02, 0.03, f"Corridor 'area' = {deg_area:.6f} deg² (not meaningful)", transform=axes[0].transAxes,
                 fontsize=8, bbox=dict(fc="white", ec="grey"))
    axes[1].text(0.02, 0.03, f"Corridor area = {corr.area.iloc[0] / 1e6:.3f} km² (true metric)",
                 transform=axes[1].transAxes, fontsize=8, bbox=dict(fc="white", ec="grey"))
    fig.suptitle("Coordinate reference system comparison: storage CRS vs analysis CRS", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(C.MAPS / "03_crs_comparison.png", dpi=200)
    plt.close(fig)


def architecture_diagram():
    fig, ax = plt.subplots(figsize=(13, 6.2))
    ax.set_xlim(0, 13); ax.set_ylim(0, 6.2); ax.axis("off")
    tiers = [
        (0.2, "1. Data acquisition", "#deebf7",
         ["OpenStreetMap (Overpass API):\nriver, buildings, roads,\nland use, facilities",
          "DEM: AWS Terrain Tiles\n(SRTM-derived)", "Future: rainfall (CHIRPS),\nSentinel-1 flood extents,\nfield surveys"]),
        (2.75, "2. Ingestion & CRS\nharmonisation", "#e5f5e0",
         ["Validate geometry\n& attributes", "Reproject EPSG:4326\n→ EPSG:32737",
          "Clip to AOI;\nresample to 30 m grid"]),
        (5.3, "3. Spatial data store", "#fee6ce",
         ["GeoPackage (vector):\naoi, river, corridor,\nvillages, buildings, roads,\nfacilities", "GeoTIFF (raster):\nDEM, slope, distance,\nbuilding cover",
          "dataset_catalog.csv\n(metadata)"]),
        (7.85, "4. Spatial analysis\nengine (M2–M5)", "#efedf5",
         ["Buffers, overlays,\nproximity", "Terrain & hydrology\n(flow, HAND, TWI)", "Multi-criteria flood\nrisk model (AHP/WLC)"]),
        (10.4, "5. Decision support\n& visualisation", "#fde0dd",
         ["Static maps\n(matplotlib)", "Interactive web map\n(folium / Leaflet)", "Risk reports for\nplanners & residents"]),
    ]
    for x, title, col, items in tiers:
        ax.add_patch(mpatches.FancyBboxPatch((x, 0.2), 2.2, 5.6, boxstyle="round,pad=0.05", fc=col, ec="#555555"))
        ax.text(x + 1.1, 5.35, title, ha="center", va="center", fontsize=9.5, fontweight="bold")
        for i, it in enumerate(items):
            y = 4.0 - i * 1.55
            ax.add_patch(mpatches.FancyBboxPatch((x + 0.1, y - 0.6), 2.0, 1.25, boxstyle="round,pad=0.03",
                                                 fc="white", ec="#888888"))
            ax.text(x + 1.1, y + 0.02, it, ha="center", va="center", fontsize=7.4)
        if x < 10:
            ax.annotate("", xy=(x + 2.53, 3.0), xytext=(x + 2.23, 3.0),
                        arrowprops=dict(arrowstyle="-|>", lw=2, color="#333333"))
    ax.set_title("Mukuru Flood Risk Spatial Intelligence System — architecture overview",
                 fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(C.MAPS / "04_system_architecture.png", dpi=200)
    plt.close(fig)


def interactive_map():
    w = {k: v.to_crs(4326) for k, v in L.items()}
    c = w["aoi"].geometry.iloc[0].centroid
    m = folium.Map(location=[c.y, c.x], zoom_start=15, tiles=None, control_scale=True)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri, HERE, Garmin, © OpenStreetMap contributors", name="Light grey basemap").add_to(m)
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap").add_to(m)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Satellite imagery").add_to(m)
    folium.GeoJson(w["aoi"], name="AOI", style_function=lambda f: {"color": "black", "dashArray": "6", "fill": False}).add_to(m)
    folium.GeoJson(w["river_corridor"], name=f"{C.RIVER_CORRIDOR_M} m river corridor",
                   style_function=lambda f: {"color": "#1f6fb2", "fillColor": "#4fa3e0", "fillOpacity": 0.2, "weight": 1}).add_to(m)
    folium.GeoJson(w["villages"][["name", "area_ha", "geometry"]], name="Settlement villages",
                   style_function=lambda f: {"color": "#2b8a3e", "weight": 1.5, "fillOpacity": 0.05},
                   tooltip=folium.GeoJsonTooltip(["name", "area_ha"], aliases=["Village", "Area (ha)"])).add_to(m)
    bc = w["buildings"][w["buildings"].in_corridor][["area_m2", "dist_river_m", "geometry"]].copy()
    bc["geometry"] = bc.geometry.simplify(0.000005)
    folium.GeoJson(bc, name="Buildings in corridor",
                   style_function=lambda f: {"color": "#d7301f", "weight": 0.3, "fillOpacity": 0.6},
                   tooltip=folium.GeoJsonTooltip(["area_m2", "dist_river_m"], aliases=["Footprint (m²)", "Distance to river (m)"])).add_to(m)
    folium.GeoJson(w["river"], name="Ngong River", style_function=lambda f: {"color": "#08519c", "weight": 4}).add_to(m)
    fac = w["facilities"]
    fg = folium.FeatureGroup(name="Schools & health facilities")
    for _, r in fac[fac.amenity.isin(["school", "hospital", "clinic"])].iterrows():
        folium.CircleMarker([r.geometry.y, r.geometry.x], radius=4, weight=1, fill=True, fill_opacity=0.9,
                            color="black", fill_color="#ffd92f" if r.amenity == "school" else "#d7301f",
                            tooltip=f"{r.amenity}: {r['name'] if isinstance(r['name'], str) else 'unnamed'}").add_to(fg)
    fg.add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    m.save(C.MAPS / "mukuru_interactive_map.html")


if __name__ == "__main__":
    C.MAPS.mkdir(parents=True, exist_ok=True)
    study_area_map(); raster_panel(); crs_comparison(); architecture_diagram(); interactive_map()
    print("Maps written to", C.MAPS)
