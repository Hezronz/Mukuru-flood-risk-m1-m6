"""Milestone 3 maps, ISO 19115 metadata and reports (metadata report + data acquisition workflow)."""
import json
import uuid
from datetime import date
from xml.sax.saxutils import escape

import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import ListedColormap, BoundaryNorm
from pyproj import Transformer

import config as C
from render_map import decorate
from reporting import md_table, publish

TODAY = date.today().isoformat()
RD = C.RASTER_DIR
WC_COLORS = {10: "#006400", 20: "#ffbb22", 30: "#ffff4c", 40: "#f096ff", 50: "#fa0000", 60: "#b4b4b4",
             80: "#0064c8", 90: "#0096a0"}
from m3_raster_data import WC_CLASSES, GRID10, GRID30, INTEGRATED, STAC  # noqa: E402

LIC = {
    "cop": "Copernicus DEM licence (free, attribution): © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
           "2014-2018 provided under COPERNICUS by the European Union and ESA",
    "s2": "Copernicus Sentinel data 2025 (free, full and open; attribution required)",
    "wc": "CC BY 4.0 — © ESA WorldCover project 2021 / contains modified Copernicus Sentinel data (2021)",
    "osm": "ODbL 1.0 — © OpenStreetMap contributors",
    "srtm": "AWS Terrain Tiles (Mapzen/Tilezen; SRTM, public domain) — attribution per Tilezen docs",
    "derived": "Derived product of this project (inherits the most restrictive source licence)",
}


def extent_kw(grid):
    t = grid["transform"]
    return t.c, t.c + grid["width"] * t.a, t.f - grid["height"] * abs(t.e), t.f   # imshow: left, right, bottom, top


def stretch(a, lo=2, hi=98):
    v = a[np.isfinite(a) & (a > -1)]
    p0, p1 = np.percentile(v, [lo, hi])
    return np.clip((a - p0) / (p1 - p0), 0, 1)


def read(name):
    with rasterio.open(RD / f"{name}.tif") as r:
        a = r.read(masked=True).astype(float)
        return a.filled(np.nan).squeeze()


# ------------------------------------------------------------------ maps
def maps(log, R, layers):
    C.MAPS.mkdir(parents=True, exist_ok=True)
    gdb = lambda l: gpd.read_file(C.GDB, layer=l)  # noqa: E731
    aoi, river, vil = gdb("adm_aoi"), gdb("hyd_river"), gdb("adm_villages")
    ext10 = extent_kw(GRID10)
    s2 = log["items"]["sentinel2"]
    refl = read("s2_l2a_reflectance_10m")
    rgb = np.dstack([stretch(refl[i]) for i in (2, 1, 0)])
    fcc = np.dstack([stretch(refl[i]) for i in (3, 2, 1)])

    fig, axs = plt.subplots(1, 2, figsize=(15, 5.6))
    for ax, img, t in zip(axs, (rgb, fcc), ("True colour (B04-B03-B02)", "False colour infrared (B08-B04-B03)")):
        ax.imshow(img, extent=ext10)
        river.plot(ax=ax, color="cyan", lw=1.2)
        aoi.boundary.plot(ax=ax, color="white", lw=0.8, ls="--")
        ax.set_title(t, fontsize=10)
        decorate(ax)
    fig.suptitle(f"Milestone 3 — Sentinel-2 L2A {s2['scene_id']} ({s2['datetime'][:10]}, cloud {s2['cloud_cover_pct']:.2f}%), "
                 "10 m, EPSG:32737", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M3_sentinel2_composites.png", dpi=170); plt.close(fig)

    fig, axs = plt.subplots(2, 2, figsize=(14, 9.5))
    spec = [("ndvi", "NDVI (vegetation)", "RdYlGn", -0.2, 0.8), ("ndwi", "NDWI (McFeeters water)", "BrBG", -0.8, 0.4),
            ("mndwi", "MNDWI (Xu modified water)", "BrBG", -0.8, 0.4), ("ndbi", "NDBI (built-up)", "magma", -0.4, 0.5)]
    for ax, (k, t, cm, lo, hi) in zip(axs.flat, spec):
        im = ax.imshow(read(f"s2_{k}_10m"), extent=ext10, cmap=cm, vmin=lo, vmax=hi)
        river.plot(ax=ax, color="black", lw=0.8)
        ax.set_title(t, fontsize=10); decorate(ax)
        fig.colorbar(im, ax=ax, shrink=0.75)
    fig.suptitle("Milestone 3 — Spectral indices from Sentinel-2 L2A (10 m)", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M3_spectral_indices.png", dpi=150); plt.close(fig)

    wc = read("worldcover_10m")
    codes = sorted(WC_COLORS)
    cmap = ListedColormap([WC_COLORS[c] for c in codes])
    norm = BoundaryNorm([c - 0.5 for c in codes] + [codes[-1] + 0.5], len(codes))
    fig, ax = plt.subplots(figsize=(12, 7.6))
    ax.imshow(np.where(np.isin(wc, codes), wc, np.nan), extent=ext10, cmap=cmap, norm=norm, interpolation="nearest")
    vil.boundary.plot(ax=ax, color="black", lw=0.6)
    river.plot(ax=ax, color="#08306b", lw=2)
    present = [c for c in codes if (wc == c).any()]
    pct = {c: (wc == c).sum() / np.isfinite(wc).sum() * 100 for c in present}
    ax.legend(handles=[mpatches.Patch(color=WC_COLORS[c], label=f"{WC_CLASSES[c]} ({pct[c]:.1f}%)") for c in present]
              + [plt.Line2D([], [], color="#08306b", lw=2, label="Ngong River (OSM)"),
                 plt.Line2D([], [], color="black", lw=0.6, label="Villages (OSM)")], loc="upper left", fontsize=8)
    ax.set_title("Milestone 3 — ESA WorldCover 2021 land cover (10 m) with OSM vectors", fontweight="bold", loc="left")
    decorate(ax)
    fig.tight_layout(); fig.savefig(C.MAPS / "M3_worldcover_landcover.png", dpi=170); plt.close(fig)

    ext30 = extent_kw(GRID30)
    fig, axs = plt.subplots(2, 2, figsize=(14, 9.5))
    ax = axs[0, 0]
    ax.imshow(read("cop_hillshade_30m"), extent=ext30, cmap="gray")
    im = ax.imshow(read("cop_dem_30m"), extent=ext30, cmap="terrain", alpha=0.6)
    fig.colorbar(im, ax=ax, shrink=0.75, label="m (EGM2008)"); ax.set_title("Copernicus GLO-30 DEM + hillshade")
    ax = axs[0, 1]
    im = ax.imshow(read("dem_diff_cop_minus_srtm_30m"), extent=ext30, cmap="RdBu_r", vmin=-15, vmax=15)
    fig.colorbar(im, ax=ax, shrink=0.75, label="m"); ax.set_title("Copernicus minus SRTM (Terrain Tiles)")
    ax = axs[1, 0]
    im = ax.imshow(read("height_above_river_30m"), extent=ext30, cmap="Blues_r", vmin=0, vmax=20)
    fig.colorbar(im, ax=ax, shrink=0.75, label="m"); ax.set_title("Height above nearest river cell (HAND-like)")
    for a in (axs[0, 0], axs[0, 1], axs[1, 0]):
        river.plot(ax=a, color="#08306b", lw=1.2); vil.boundary.plot(ax=a, color="k", lw=0.4); decorate(a)
    ax = axs[1, 1]
    prof = pd.read_csv(RD / "river_long_profile.csv")
    ax.plot(prof.chainage_m, prof.dem_raw_m, color="#bbbbbb", lw=1, label="DEM sampled on OSM centreline")
    ax.plot(prof.chainage_m, prof.profile_m, color="#08519c", lw=2, label="Hydrologically enforced profile")
    ax.set_xlabel("Chainage downstream (m)"); ax.set_ylabel("Elevation (m)"); ax.legend(fontsize=8); ax.grid(alpha=0.3)
    ax.set_title("Ngong River longitudinal profile")
    fig.suptitle("Milestone 3 — Terrain integration (30 m, EPSG:32737)", fontweight="bold")
    fig.tight_layout(); fig.savefig(C.MAPS / "M3_terrain_integration.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(13, 8.2))
    ax.imshow(rgb, extent=ext10, alpha=0.85)
    layers["dig_open_land"].plot(ax=ax, facecolor="none", edgecolor="#ffff33", lw=0.7, hatch="..")
    layers["dig_green_space"].plot(ax=ax, color="#33a02c", alpha=0.55, lw=0)
    layers["dig_water_bodies"].plot(ax=ax, color="#1f78b4", alpha=0.9, lw=0)
    layers["dig_river_transects"].plot(ax=ax, color="white", lw=0.7)
    river.plot(ax=ax, color="cyan", lw=1.5)
    layers["dig_gcp_candidates"].plot(ax=ax, color="#e31a1c", edgecolor="white", marker="^", markersize=45, zorder=5)
    ax.legend(handles=[mpatches.Patch(color="#1f78b4", label="dig_water_bodies (MNDWI>0, roofs masked)"),
                       mpatches.Patch(color="#33a02c", alpha=0.55, label="dig_green_space (NDVI>0.45)"),
                       mpatches.Patch(facecolor="none", edgecolor="#ffff33", hatch="..", label="dig_open_land (WorldCover)"),
                       plt.Line2D([], [], color="white", lw=1, label="dig_river_transects (600 m, every 100 m)"),
                       plt.Line2D([], [], marker="^", color="#e31a1c", lw=0, label="dig_gcp_candidates")],
              loc="upper left", fontsize=8, facecolor="#dddddd")
    ax.set_title("Milestone 3 — Digitised / created vector layers over Sentinel-2", fontweight="bold", loc="left")
    decorate(ax)
    fig.tight_layout(); fig.savefig(C.MAPS / "M3_digitised_layers.png", dpi=170); plt.close(fig)

    v = layers["adm_villages_stats"].sort_values("pct_area_har_lt3m")
    v = v[v.n_buildings > 0]
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.barh(v.name, v.pct_area_har_lt3m, color="#2171b5")
    for y, (p, n) in enumerate(zip(v.pct_area_har_lt3m, v.n_low_lying)):
        ax.text(p + 1, y, f"{n:,} bldgs", va="center", fontsize=7)
    ax.set_xlabel("% of village area < 3 m above the river (HAND-like)")
    ax.set_title("Integrated raster–vector result: low-lying share per village", fontweight="bold", loc="left")
    fig.tight_layout(); fig.savefig(C.MAPS / "M3_village_low_lying.png", dpi=160); plt.close(fig)

    workflow_diagram()


def workflow_diagram():
    fig, ax = plt.subplots(figsize=(14, 6.5)); ax.axis("off"); ax.set_xlim(0, 14); ax.set_ylim(0, 6.5)
    col = {"src": "#deebf7", "acq": "#fee6ce", "proc": "#e5f5e0", "out": "#efedf5"}
    def box(x, y, w, h, t, c):
        ax.add_patch(mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05", fc=col[c], ec="#444"))
        ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=8)
    def arr(x0, y0, x1, y1):
        ax.annotate("", (x1, y1), (x0, y0), arrowprops=dict(arrowstyle="->", color="#444"))
    srcs = ["Copernicus DEM GLO-30\n(AWS S3 COG)", "Sentinel-2 L2A\n(Earth Search STAC)", "ESA WorldCover 2021\n(AWS S3 COG)",
            "OpenStreetMap\n(Overpass API)", "AWS Terrain Tiles\n(SRTM, M1)"]
    for i, s in enumerate(srcs):
        y = 5.3 - i * 1.15
        box(0.2, y, 2.4, 0.85, s, "src"); arr(2.65, y + 0.42, 3.3, 3.2)
    box(3.3, 2.5, 2.4, 1.4, "1. Discover\nSTAC search, tile index\n(bbox, date, cloud < 5%)", "acq")
    box(6.0, 2.5, 2.2, 1.4, "2. Acquire\nHTTP range read of COG\nwindow = AOI + 0.002°\nsha256 + JSON log", "acq")
    box(8.5, 4.2, 2.4, 1.3, "3. Harmonise\nreproject → EPSG:32737\n10 m / 30 m aligned grids", "proc")
    box(8.5, 2.5, 2.4, 1.3, "4. Derive\nNDVI, NDWI, MNDWI, NDBI\nslope, hillshade, HAND", "proc")
    box(8.5, 0.8, 2.4, 1.3, "5. Digitise / create\nraster→vector, transects,\nGCP candidates", "proc")
    box(11.3, 4.2, 2.5, 1.3, "rasters/*.tif\n(GeoTIFF, deflate)", "out")
    box(11.3, 2.5, 2.5, 1.3, "6. Integrate\nzonal stats → vectors\nmukuru_integrated.gpkg", "out")
    box(11.3, 0.8, 2.5, 1.3, "7. Document\nISO 19115 XML\nmetadata report", "out")
    arr(5.7, 3.2, 6.0, 3.2)
    for y in (4.85, 3.15, 1.45):
        arr(8.2, 3.2, 8.5, y); arr(10.9, y, 11.3, y)
    ax.set_title("Milestone 3 — Data acquisition and integration workflow", fontweight="bold", loc="left")
    fig.tight_layout(); fig.savefig(C.MAPS / "M3_acquisition_workflow.png", dpi=160); plt.close(fig)


# ------------------------------------------------------------------ metadata
def raster_props(name):
    p = RD / f"{name}.tif"
    with rasterio.open(p) as r:
        a = r.read(1, masked=True)
        return {"dataset": p.name, "bands": r.count, "dtype": r.dtypes[0], "res_m": abs(r.transform.a),
                "size_px": f"{r.width}×{r.height}", "nodata": r.nodata, "min": float(a.min()), "max": float(a.max()),
                "mean": float(a.mean()), "valid_pct": round(100 * (1 - np.ma.getmaskarray(a).mean()), 1),
                "crs": r.crs.to_string(), "band_desc": "; ".join(d or "" for d in r.descriptions)}


def wgs_extent():
    w, s, e, n = C.AOI_BBOX
    return w, e, s, n


def iso_xml(rec):
    w, e, s, n = wgs_extent()
    kw = "".join(f"<gmd:keyword><gco:CharacterString>{escape(k)}</gco:CharacterString></gmd:keyword>" for k in rec["keywords"])
    res = (f"<gmd:spatialResolution><gmd:MD_Resolution><gmd:distance><gco:Distance uom=\"m\">{rec['res_m']}</gco:Distance>"
           f"</gmd:distance></gmd:MD_Resolution></gmd:spatialResolution>") if rec.get("res_m") else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- ISO 19115-1 core metadata, encoded with the ISO 19139 gmd/gco schema. Generated by src/m3_docs.py -->
<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd" xmlns:gco="http://www.isotc211.org/2005/gco">
 <gmd:fileIdentifier><gco:CharacterString>{rec['uuid']}</gco:CharacterString></gmd:fileIdentifier>
 <gmd:language><gco:CharacterString>eng</gco:CharacterString></gmd:language>
 <gmd:hierarchyLevel><gmd:MD_ScopeCode codeListValue="dataset">dataset</gmd:MD_ScopeCode></gmd:hierarchyLevel>
 <gmd:contact><gmd:CI_ResponsibleParty><gmd:organisationName><gco:CharacterString>Mukuru Flood Risk project group</gco:CharacterString></gmd:organisationName>
  <gmd:role><gmd:CI_RoleCode codeListValue="pointOfContact">pointOfContact</gmd:CI_RoleCode></gmd:role></gmd:CI_ResponsibleParty></gmd:contact>
 <gmd:dateStamp><gco:Date>{TODAY}</gco:Date></gmd:dateStamp>
 <gmd:metadataStandardName><gco:CharacterString>ISO 19115-1:2014 (ISO 19139 encoding)</gco:CharacterString></gmd:metadataStandardName>
 <gmd:spatialRepresentationInfo><gco:CharacterString>{rec['repr']}</gco:CharacterString></gmd:spatialRepresentationInfo>
 <gmd:referenceSystemInfo><gmd:MD_ReferenceSystem><gmd:referenceSystemIdentifier><gmd:RS_Identifier>
  <gmd:code><gco:CharacterString>{rec['crs']}</gco:CharacterString></gmd:code></gmd:RS_Identifier></gmd:referenceSystemIdentifier></gmd:MD_ReferenceSystem></gmd:referenceSystemInfo>
 <gmd:identificationInfo><gmd:MD_DataIdentification>
  <gmd:citation><gmd:CI_Citation><gmd:title><gco:CharacterString>{escape(rec['title'])}</gco:CharacterString></gmd:title>
   <gmd:date><gmd:CI_Date><gmd:date><gco:Date>{rec['ref_date']}</gco:Date></gmd:date>
   <gmd:dateType><gmd:CI_DateTypeCode codeListValue="creation">creation</gmd:CI_DateTypeCode></gmd:dateType></gmd:CI_Date></gmd:date></gmd:CI_Citation></gmd:citation>
  <gmd:abstract><gco:CharacterString>{escape(rec['abstract'])}</gco:CharacterString></gmd:abstract>
  <gmd:descriptiveKeywords><gmd:MD_Keywords>{kw}</gmd:MD_Keywords></gmd:descriptiveKeywords>
  <gmd:resourceConstraints><gmd:MD_LegalConstraints><gmd:otherConstraints><gco:CharacterString>{escape(rec['licence'])}</gco:CharacterString></gmd:otherConstraints></gmd:MD_LegalConstraints></gmd:resourceConstraints>
  {res}
  <gmd:topicCategory><gmd:MD_TopicCategoryCode>{rec['topic']}</gmd:MD_TopicCategoryCode></gmd:topicCategory>
  <gmd:extent><gmd:EX_Extent><gmd:geographicElement><gmd:EX_GeographicBoundingBox>
   <gmd:westBoundLongitude><gco:Decimal>{w}</gco:Decimal></gmd:westBoundLongitude><gmd:eastBoundLongitude><gco:Decimal>{e}</gco:Decimal></gmd:eastBoundLongitude>
   <gmd:southBoundLatitude><gco:Decimal>{s}</gco:Decimal></gmd:southBoundLatitude><gmd:northBoundLatitude><gco:Decimal>{n}</gco:Decimal></gmd:northBoundLatitude>
  </gmd:EX_GeographicBoundingBox></gmd:geographicElement></gmd:EX_Extent></gmd:extent>
 </gmd:MD_DataIdentification></gmd:identificationInfo>
 <gmd:distributionInfo><gmd:MD_Distribution><gmd:distributionFormat><gmd:MD_Format><gmd:name><gco:CharacterString>{rec['format']}</gco:CharacterString></gmd:name>
  <gmd:version><gco:CharacterString>-</gco:CharacterString></gmd:version></gmd:MD_Format></gmd:distributionFormat>
  <gmd:transferOptions><gmd:MD_DigitalTransferOptions><gmd:onLine><gmd:CI_OnlineResource><gmd:linkage><gmd:URL>{escape(rec['path'])}</gmd:URL></gmd:linkage></gmd:CI_OnlineResource></gmd:onLine></gmd:MD_DigitalTransferOptions></gmd:transferOptions>
 </gmd:MD_Distribution></gmd:distributionInfo>
 <gmd:dataQualityInfo><gmd:DQ_DataQuality><gmd:scope><gmd:DQ_Scope><gmd:level><gmd:MD_ScopeCode codeListValue="dataset">dataset</gmd:MD_ScopeCode></gmd:level></gmd:DQ_Scope></gmd:scope>
  <gmd:report><gco:CharacterString>{escape(rec['quality'])}</gco:CharacterString></gmd:report>
  <gmd:lineage><gmd:LI_Lineage><gmd:statement><gco:CharacterString>{escape(rec['lineage'])}</gco:CharacterString></gmd:statement></gmd:LI_Lineage></gmd:lineage>
 </gmd:DQ_DataQuality></gmd:dataQualityInfo>
</gmd:MD_Metadata>
"""


def records(log, layers):
    s2 = log["items"]["sentinel2"]
    sd = s2["datetime"][:10]
    R = []
    def add(id_, title, repr_, path, src, lic, abstract, lineage, quality, ref_date, res=None, fmt="GeoTIFF",
            topic="elevation", kws=()):
        R.append(dict(id=id_, uuid=str(uuid.uuid5(uuid.NAMESPACE_URL, f"mukuru-flood-risk/{id_}")), title=title, repr=repr_,
                      path=path, source=src, licence=LIC[lic], abstract=abstract, lineage=lineage, quality=quality,
                      ref_date=ref_date, res_m=res, format=fmt, topic=topic, crs=C.CRS_ANALYSIS,
                      keywords=["Mukuru", "Ngong River", "Nairobi", "flood risk", *kws]))
    rp = "data/processed/rasters/"
    add("cop_dem_30m", "Copernicus GLO-30 DSM resampled to 30 m analysis grid", "grid", rp + "cop_dem_30m.tif",
        "Copernicus DEM", "cop", "Digital surface model (heights include buildings/trees), EGM2008 orthometric heights.",
        f"Windowed read of {log['items']['copernicus_dem']['source_url']} (1 arc-second, EPSG:4326); bilinear reprojection "
        "to EPSG:32737 30 m grid aligned with Milestone 1 (origin 261300 E, 9856230 N).",
        "Producer spec: absolute vertical accuracy < 4 m LE90. DSM — rooftops raise heights in dense settlements.",
        "2021-04-22", 30, kws=("DEM", "elevation"))
    add("cop_slope_deg_30m", "Slope (degrees) from Copernicus DEM", "grid", rp + "cop_slope_deg_30m.tif", "derived",
        "derived", "Terrain slope.", "numpy central differences on cop_dem_30m (30 m spacing).", "Inherits DEM error.",
        TODAY, 30, kws=("slope",))
    add("cop_hillshade_30m", "Hillshade from Copernicus DEM", "grid", rp + "cop_hillshade_30m.tif", "derived",
        "derived", "Analytical hillshade, azimuth 315°, altitude 45°.", "Computed from cop_dem_30m.", "Visual product.",
        TODAY, 30, kws=("hillshade",))
    add("dem_diff_cop_minus_srtm_30m", "DEM difference: Copernicus minus SRTM (Terrain Tiles)", "grid",
        rp + "dem_diff_cop_minus_srtm_30m.tif", "derived", "derived", "Inter-DEM vertical comparison surface.",
        "cop_dem_30m minus Milestone-1 SRTM-based DEM resampled to the same grid (bilinear).",
        "Relative check only; neither DEM is ground truth (assessed in M4).", TODAY, 30, kws=("DEM", "accuracy"))
    add("height_above_river_30m", "Height above nearest river cell (HAND-like)", "grid", rp + "height_above_river_30m.tif",
        "derived", "derived", "Elevation of each cell relative to the nearest Ngong River centreline cell; low values = "
        "flood-prone low-lying land.", "River profile sampled on OSM centreline every 10 m, forced non-increasing "
        "downstream (cumulative minimum), assigned to cells, propagated by Euclidean nearest-cell allocation.",
        "Euclidean (not flow-path) allocation; DSM rooftop bias. Negative values are artefacts.", TODAY, 30,
        kws=("HAND", "flood"))
    add("s2_l2a_reflectance_10m", f"Sentinel-2 L2A surface reflectance {s2['scene_id']}", "grid",
        rp + "s2_l2a_reflectance_10m.tif", "Sentinel-2", "s2", "5-band BOA reflectance stack: B02, B03, B04, B08 (10 m), "
        "B11 (20 m resampled bilinear to 10 m).", f"STAC search ({s2['candidates']} candidates, cloud < 5%); lowest-cloud "
        f"scene {s2['scene_id']} (baseline {s2['processing_baseline']}); COG window read; reflectance = DN × 0.0001 "
        "(BOA offset already removed by Earth Search).", f"Scene cloud cover {s2['cloud_cover_pct']:.3f}%. SCL cloud/shadow "
        "classes masked in indices.", sd, 10, topic="imageryBaseMapsEarthCover", kws=("Sentinel-2", "imagery"))
    add("s2_scl_10m", "Sentinel-2 scene classification layer", "grid", rp + "s2_scl_10m.tif", "Sentinel-2", "s2",
        "Sen2Cor scene classification (cloud, shadow, vegetation, water...).", "20 m SCL nearest-neighbour to 10 m.",
        "Used as cloud mask.", sd, 10, topic="imageryBaseMapsEarthCover", kws=("Sentinel-2", "cloud mask"))
    for k, t in [("ndvi", "NDVI = (B08−B04)/(B08+B04)"), ("ndwi", "NDWI = (B03−B08)/(B03+B08)"),
                 ("mndwi", "MNDWI = (B03−B11)/(B03+B11)"), ("ndbi", "NDBI = (B11−B08)/(B11+B08)")]:
        add(f"s2_{k}_10m", f"Sentinel-2 {k.upper()} (10 m)", "grid", rp + f"s2_{k}_10m.tif", "derived", "s2", t,
            "Band maths on s2_l2a_reflectance_10m; cloud/shadow (SCL 3, 8, 9, 10) set to NoData.", "Range −1…1.", sd, 10,
            topic="imageryBaseMapsEarthCover", kws=("spectral index", k.upper()))
    add("s2_ndvi_30m", "Mean NDVI aggregated to 30 m", "grid", rp + "s2_ndvi_30m.tif", "derived", "s2",
        "NDVI block mean 3×3 → 30 m analysis grid.", "Block average of s2_ndvi_10m.", "-", sd, 30,
        topic="imageryBaseMapsEarthCover", kws=("NDVI",))
    add("worldcover_10m", "ESA WorldCover 2021 v200 land cover (10 m)", "grid", rp + "worldcover_10m.tif",
        "ESA WorldCover", "wc", "11-class global land cover map at 10 m.", f"Windowed read of "
        f"{log['items']['esa_worldcover']['source_url']}; nearest-neighbour reprojection to the EPSG:32737 10 m grid.",
        "Producer-reported global overall accuracy ≈ 76.7% (v200); local agreement with OSM assessed in M4.",
        "2021-12-31", 10, topic="imageryBaseMapsEarthCover", kws=("land cover", "WorldCover"))
    add("worldcover_builtup_pct_30m", "WorldCover built-up share per 30 m cell", "grid",
        rp + "worldcover_builtup_pct_30m.tif", "derived", "wc", "Percentage of 10 m WorldCover pixels classed built-up "
        "(50) per 30 m cell.", "3×3 block mean of (worldcover_10m == 50).", "-", "2021-12-31", 30,
        topic="imageryBaseMapsEarthCover", kws=("built-up",))
    ip = "data/processed/mukuru_integrated.gpkg"
    vdesc = {
        "bld_buildings_raster_attrs": ("Buildings with raster attributes", "OSM building footprints (M2) with Copernicus "
                                       "elevation, HAND, slope, NDVI and WorldCover class sampled at the representative point.", "osm"),
        "adm_villages_stats": ("Village zonal statistics", "Villages (M2) with zonal HAND / built-up statistics and counts "
                               "of low-lying buildings (HAND < 3 m).", "osm"),
        "dig_water_bodies": ("Digitised water bodies", "Raster-to-vector extraction of MNDWI > 0 and NDVI < 0.3 outside OSM "
                             "building footprints (blue roofs), or WorldCover water; polygons ≥ 200 m², simplified 5 m.", "s2"),
        "dig_green_space": ("Digitised green space", "Raster-to-vector extraction of NDVI > 0.45; polygons ≥ 1000 m².", "s2"),
        "dig_open_land": ("Digitised open (non-built) land", "WorldCover non-built classes vectorised; polygons ≥ 2000 m².", "wc"),
        "dig_river_transects": ("River cross-section transects", "600 m transects perpendicular to the river at every reach "
                                "midpoint with a 10 m-spaced DEM profile, valley-floor offset and bank relief.", "derived"),
        "dig_gcp_candidates": ("Ground control point candidates", "Highest-degree road junction in each 600 m cell; used "
                               "for georeferencing in Milestone 4.", "osm"),
    }
    for k, (t, a, lic) in vdesc.items():
        g = layers[k]
        add(k, t, "vector", f"{ip}#{k}", lic, lic, a, a, f"{len(g):,} features; geometry {g.geom_type.iloc[0]}.", TODAY,
            None, fmt="OGC GeoPackage 1.3", topic="inlandWaters" if "river" in k or "water" in k else "planningCadastre",
            kws=("vector",))
    return R


def write_metadata(log, layers):
    C.METADATA.mkdir(exist_ok=True)
    R = records(log, layers)
    for r in R:
        (C.METADATA / f"{r['id']}.xml").write_text(iso_xml(r))
    cat = [{k: v for k, v in r.items() if k != "keywords"} for r in R]
    (C.METADATA / "catalog.json").write_text(json.dumps(cat, indent=2))
    pd.DataFrame(cat).to_csv(C.METADATA / "catalog.csv", index=False)
    return R


# ------------------------------------------------------------------ reports
def reports(log, rasters, R, layers, recs):
    C.REPORTS.mkdir(parents=True, exist_ok=True)
    s2 = log["items"]["sentinel2"]
    props = pd.DataFrame([raster_props(n) for n in rasters])
    props = props.round({"min": 3, "max": 3, "mean": 3})
    vec = pd.DataFrame([{"layer": k, "geometry": g.geom_type.iloc[0], "features": len(g),
                         "fields": ", ".join(c for c in g.columns if c != "geometry")} for k, g in layers.items()])
    t = Transformer.from_crs(C.CRS_STORAGE, C.CRS_ANALYSIS, always_xy=True)
    w, s, e, n = C.AOI_BBOX
    x0, y0 = t.transform(w, s); x1, y1 = t.transform(e, n)
    core = pd.DataFrame([
        ("Identification", "Title, abstract, keywords, topic category, citation date", "title / abstract / keywords"),
        ("Extent", "Geographic bounding box (WGS84)", f"{w}–{e} E, {s}–{n} N"),
        ("Reference system", "CRS identifier", f"{C.CRS_ANALYSIS} (projected, m); acquisition {C.CRS_STORAGE}"),
        ("Spatial representation", "grid (raster) / vector, resolution", "10 m and 30 m grids; vector GPKG"),
        ("Content", "Band descriptions, units, NoData, classes", "GeoTIFF band descriptions + tags"),
        ("Data quality", "Positional / thematic / completeness statements", "per-dataset quality statement"),
        ("Lineage", "Source URL, processing steps", "per-dataset lineage statement + acquisition_log.json"),
        ("Distribution", "Format, path", "GeoTIFF (deflate), OGC GeoPackage 1.3"),
        ("Constraints", "Licence / attribution", "per source (see §4)"),
        ("Metadata", "fileIdentifier (UUIDv5), dateStamp, standard", "ISO 19115-1 / ISO 19139 XML"),
    ], columns=["ISO 19115 package", "elements used", "value / where stored"])
    catalog = pd.DataFrame([(r["id"], r["title"], r["repr"], r["res_m"] or "", r["ref_date"],
                             f"metadata/{r['id']}.xml") for r in recs],
                           columns=["dataset", "title", "type", "res_m", "reference date", "ISO XML"])
    lic = pd.DataFrame([(k, v) for k, v in LIC.items()], columns=["source", "licence / attribution"])
    wc = R["wc"]
    wct = pd.DataFrame([(c, WC_CLASSES[c], round((wc == c).mean() * 100, 2)) for c in sorted(WC_CLASSES) if (wc == c).any()],
                       columns=["code", "class", "% of AOI"])
    diff = R["cop"] - R["srtm"]
    tr = layers["dig_river_transects"]
    vil = layers["adm_villages_stats"]
    top = vil.sort_values("pct_area_har_lt3m", ascending=False).head(8)[
        ["name", "area_ha", "har_mean_m", "pct_area_har_lt3m", "n_buildings", "n_low_lying", "builtup_pct_wc"]]
    b = layers["bld_buildings_raster_attrs"]

    md = f"""---
title: "Milestone 3 — Metadata Report"
subtitle: "Raster data & spatial data acquisition — Mukuru / Ngong River flood risk system"
date: "Generated {TODAY}"
---

# 1. Purpose and standard

Milestone 3 adds continuous spatial fields (elevation, multispectral imagery, land cover) to the discrete vector model of
Milestone 2 and documents every dataset with **ISO 19115-1 core metadata**, encoded as **ISO 19139 XML** (one file per
dataset in `metadata/`, plus `metadata/catalog.json` and `catalog.csv`). Every raster also carries band descriptions and
source tags inside the GeoTIFF, so metadata travels with the data into QGIS/ArcGIS.

{md_table(core)}

# 2. Dataset catalogue

{md_table(catalog)}

# 3. Raster properties (measured from the files)

All rasters share one CRS ({C.CRS_ANALYSIS}) and two nested, pixel-aligned grids anchored at **{GRID30['transform'].c:.0f} E,
{GRID30['transform'].f:.0f} N**: 10 m ({GRID10['width']} × {GRID10['height']} px) for imagery/land cover and 30 m
({GRID30['width']} × {GRID30['height']} px, identical to the Milestone 1 grid) for terrain. One 30 m cell contains exactly
3 × 3 10 m cells, so aggregation is exact. AOI in UTM: {x0:,.0f}–{x1:,.0f} E, {y0:,.0f}–{y1:,.0f} N.

{md_table(props.drop(columns=["crs", "band_desc"]), floatfmt="{:,.3f}")}

Band descriptions:

{md_table(props[["dataset", "band_desc"]])}

# 4. Source descriptions

**Copernicus DEM GLO-30** — TanDEM-X derived digital *surface* model, 1 arc-second, EGM2008 heights. Clipped window
{log['items']['copernicus_dem']['window_px'][0]}×{log['items']['copernicus_dem']['window_px'][1]} px. Range on the AOI grid
{np.nanmin(np.where(R['cop'] == -9999, np.nan, R['cop'])):.1f}–{np.nanmax(R['cop']):.1f} m. Mean difference to the
Milestone-1 SRTM DEM {np.mean(diff):+.2f} m (σ {np.std(diff):.2f} m) — detailed accuracy assessment follows in Milestone 4.

**Sentinel-2 L2A** — scene `{s2['scene_id']}`, acquired {s2['datetime'][:19]} UTC, MGRS tile {s2['mgrs_tile']},
processing baseline {s2['processing_baseline']}, cloud cover {s2['cloud_cover_pct']:.3f}% (selected from
{s2['candidates']} scenes with < 5% cloud, 2024–2025). Reflectance = DN × 0.0001; Earth Search reports
`boa_offset_applied = true`, so the baseline ≥ 04.00 offset of −1000 DN was **not** applied a second time (checking this
prevented NDVI values > 1 in a first run). Cloud/shadow pixels in AOI after SCL masking: {R['cloud'].mean() * 100:.2f}%.

**ESA WorldCover 2021 v200** — 10 m, 11 classes. Class shares in the AOI:

{md_table(wct)}

**OpenStreetMap** and **AWS Terrain Tiles** were acquired in Milestone 1 and are re-documented here.

{md_table(lic)}

![Sentinel-2 composites](../../outputs/maps/M3_sentinel2_composites.png)

![Spectral indices](../../outputs/maps/M3_spectral_indices.png)

![WorldCover](../../outputs/maps/M3_worldcover_landcover.png)

![Terrain](../../outputs/maps/M3_terrain_integration.png)

# 5. Digitised and created vector data (`mukuru_integrated.gpkg`)

{md_table(vec)}

* **Raster-to-vector digitisation** (`rasterio.features.shapes`, 8-connected boundary tracing, Douglas–Peucker
  simplification at half a pixel) turns the classified rasters into editable polygons: water ({len(layers['dig_water_bodies'])}
  polygons, {layers['dig_water_bodies'].area.sum() / 1e4:.1f} ha), green space ({len(layers['dig_green_space'])} polygons,
  {layers['dig_green_space'].area.sum() / 1e4:.1f} ha) and open land ({len(layers['dig_open_land'])} polygons).
* **Constructed geometry**: {len(tr)} river cross-sections (one per 100 m reach, 300 m each bank, DEM sampled every
  10 m). Median bank-to-valley relief {tr.relief_m.median():.1f} m; median offset between the OSM centreline and the DEM
  valley floor {tr.valley_offset_m.abs().median():.0f} m — a first sign of the DSM/centreline mismatch quantified in M4.
* **GCP candidates**: {len(layers['dig_gcp_candidates'])} well-distributed road junctions (one per 600 m cell) digitised from the
  M2 network for the M4 georeferencing experiment.

![Digitised layers](../../outputs/maps/M3_digitised_layers.png)

# 6. Raster–vector integration

Raster values were attached to vector features (point sampling at building representative points; zonal statistics over
village polygons with `all_touched`). {int(b.low_lying.sum()):,} of {len(b):,} buildings ({b.low_lying.mean() * 100:.1f}%) stand on
land less than 3 m above the nearest river cell. Villages with the largest low-lying share:

{md_table(top)}

![Village low-lying share](../../outputs/maps/M3_village_low_lying.png)

# 7. Limitations

* Both DEMs are surface models at ~30 m; in dense Mukuru they partly measure rooftops, so the HAND-like surface is a
  relative indicator. Negative values (min {np.nanmin(np.where(R['har'] == -9999, np.nan, R['har'])):.1f} m) are artefacts of this.
* The river is ~5–15 m wide, below the 10 m Sentinel-2 pixel in most places, so MNDWI water polygons capture ponds,
  wet ground and the wider channel sections rather than the full river.
* WorldCover (2021) and Sentinel-2 ({s2['datetime'][:4]}) are from different years than OSM edits; temporal mismatch is
  assessed in M4.
"""
    p = C.REPORTS / "M3_Metadata_Report.md"
    p.write_text(md); publish(p)

    bands = pd.DataFrame([(k, v["file"], f"{v['native_res'][0]:.0f} m", v["scale"], v["offset"], v["sha256"][:16])
                          for k, v in s2["bands"].items()], columns=["band", "file", "native res", "scale", "offset", "sha256 (16)"])
    srcs = pd.DataFrame([(k, v["repository"], v["file"], v.get("native_crs", "EPSG:4326"), v["sha256"][:16])
                         for k, v in log["items"].items() if k != "sentinel2"],
                        columns=["item", "repository", "raw file", "native CRS", "sha256 (16)"])
    resamp = pd.DataFrame([
        ("Copernicus DEM", "1″ EPSG:4326", "30 m", "bilinear", "continuous field"),
        ("SRTM Terrain Tiles", "~30 m EPSG:3857 tiles", "30 m", "bilinear", "continuous field"),
        ("S2 B02/B03/B04/B08", "10 m EPSG:32737", "10 m", "nearest (same grid phase)", "no resampling of values"),
        ("S2 B11", "20 m EPSG:32737", "10 m", "bilinear", "continuous reflectance"),
        ("S2 SCL", "20 m EPSG:32737", "10 m", "nearest", "categorical"),
        ("WorldCover", "0.0000833° EPSG:4326", "10 m", "nearest", "categorical — never average class codes"),
        ("WorldCover built-up %", "10 m", "30 m", "3×3 block mean of binary mask", "exact nested aggregation"),
    ], columns=["source", "native", "target", "resampling", "reason"])
    md = f"""---
title: "Milestone 3 — Data Acquisition Workflow"
subtitle: "Mukuru / Ngong River flood risk system"
date: "Generated {TODAY}"
---

# 1. Overview

![Workflow](../../outputs/maps/M3_acquisition_workflow.png)

All acquisition is scripted and reproducible (`python src/m3_raster_data.py`). Instead of downloading full tiles
(a Copernicus tile is ~1° × 1°, a Sentinel-2 band ~100–200 MB), the workflow performs **HTTP range requests against
cloud-optimised GeoTIFFs (COGs)** through GDAL's `/vsicurl/` driver and reads only the window covering the AOI plus a
0.002° margin. Each raw clip is saved in its **native CRS and resolution** in `data/raw/`, hashed (SHA-256) and logged
in `data/raw/acquisition_log.json`; harmonisation happens in a separate step so raw data are never altered.
Set `M3_REFETCH=1` to force re-download; otherwise the cached raw clips are reused.

# 2. Repositories and items

{md_table(srcs)}

# 3. Step-by-step

**Step 1 — Discover.**
* Copernicus DEM and WorldCover use deterministic tile naming: the AOI (1.30–1.33° S, 36.86–36.91° E) falls in
  Copernicus tile `S02_00_E036_00` (1° tiles named by their north-west corner latitude band) and WorldCover tile
  `S03E036` (3° tiles named by south-west corner).
* Sentinel-2 is searched through the **STAC API** `{STAC}`:

```json
{json.dumps(s2['stac_query'], indent=1)}
```

  {s2['candidates']} scenes matched; the lowest-cloud scene **{s2['scene_id']}** ({s2['cloud_cover_pct']:.3f}% cloud) was selected.

**Step 2 — Acquire (windowed COG read).** For each asset: open `/vsicurl/<href>`, transform the AOI bbox into the
asset CRS, compute the pixel window, read only that window, write a deflate-compressed GeoTIFF with the source URL in its tags.

{md_table(bands)}

**Step 3 — Harmonise.** Reproject everything to {C.CRS_ANALYSIS} onto two nested pixel-aligned grids.

{md_table(resamp)}

**Step 4 — Derive.** NDVI, NDWI, MNDWI, NDBI (cloud-masked with SCL classes 3, 8, 9, 10); slope, hillshade and the
DEM difference from Copernicus; a HAND-like *height above river* surface using a downstream-monotonic river profile.

**Step 5 — Digitise / create.** Threshold → raster-to-vector polygons (water, green space, open land); perpendicular
river transects with DEM profiles; GCP candidates from network junctions. For manual heads-up digitising in QGIS, load
`s2_l2a_reflectance_10m.tif` (bands 3-2-1), create a GeoPackage layer in EPSG:32737 and enable snapping (1 m) to
`trn_road_edges` and `bld_buildings`.

**Step 6 — Integrate.** Sample rasters at building points; zonal statistics per village; write
`data/processed/mukuru_integrated.gpkg`.

**Step 7 — Document.** Write ISO 19115/19139 XML per dataset, the catalogue and this workflow.

# 4. Equivalent manual workflow (QGIS / web portals)

| data | portal | manual steps |
|---|---|---|
| Copernicus DEM | Copernicus Data Space Browser or OpenTopography | search AOI → GLO-30 → download → *Clip raster by extent* → *Warp* to EPSG:32737, 30 m, bilinear |
| Sentinel-2 | Copernicus Browser / USGS EarthExplorer | filter L2A, cloud < 5% → download SAFE → load B02–B08, B11 → *Build virtual raster* → clip → *Raster calculator* for indices |
| WorldCover | esa-worldcover.org viewer / Zenodo | download tile S03E036 → clip → *Warp* nearest neighbour |
| OSM | QuickOSM plugin | as in Milestone 1 |

# 5. Validation checks performed by the script

* CRS of every output = {C.CRS_ANALYSIS}; all 30 m rasters share the Milestone-1 transform; all 10 m rasters nest exactly.
* NoData declared on every raster (−9999 float, 0 for categorical/uint8) — see the Metadata Report §3 for valid-pixel %.
* Index value ranges inside [−1, 1]; scene-level cloud fraction recorded; SHA-256 for every raw file.
"""
    p = C.REPORTS / "M3_Data_Acquisition_Workflow.md"
    p.write_text(md); publish(p)


def build(log, rasters, R, layers):
    maps(log, R, layers)
    recs = write_metadata(log, layers)
    reports(log, rasters, R, layers, recs)
