"""Milestone 2 — Vector data modelling & spatial structure.

Builds data/processed/mukuru_geodatabase.gpkg: thematic feature datasets (prefix_), coded-value domains,
primary/foreign keys, a noded road network, river reaches, river crossings, automated topology rule
checks and a DE-9IM spatial relationship summary. Writes the feature schema and topology reports.
"""
import sqlite3
from datetime import date

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import linemerge, substring, unary_union

import config as C
from reporting import md_table, publish

SRC = C.GPKG
CRS = C.CRS_ANALYSIS
TOL = C.SNAP_TOL_M

# ---------------------------------------------------------------- domains
DOM_BUILDING = pd.DataFrame([
    ("yes", "Unclassified building", "unknown"), ("house", "House", "residential"),
    ("residential", "Residential", "residential"), ("apartments", "Apartments", "residential"),
    ("hut", "Hut / shack", "residential"), ("industrial", "Industrial", "industrial"),
    ("warehouse", "Warehouse", "industrial"), ("factory", "Factory", "industrial"),
    ("commercial", "Commercial", "commercial"), ("retail", "Retail", "commercial"),
    ("school", "School", "institutional"), ("hospital", "Hospital", "institutional"),
    ("church", "Church", "institutional"), ("mosque", "Mosque", "institutional"),
    ("public", "Public building", "institutional"), ("construction", "Under construction", "construction"),
    ("foundation", "Foundation only", "construction"), ("other", "Other", "other"),
], columns=["code", "label", "category"])

DOM_ROAD = pd.DataFrame([
    ("motorway", "Motorway", 1, "high"), ("motorway_link", "Motorway link", 1, "high"),
    ("trunk", "Trunk road", 2, "high"), ("trunk_link", "Trunk link", 2, "high"),
    ("primary", "Primary road", 3, "high"), ("primary_link", "Primary link", 3, "high"),
    ("secondary", "Secondary road", 4, "medium"), ("secondary_link", "Secondary link", 4, "medium"),
    ("tertiary", "Tertiary road", 5, "medium"), ("tertiary_link", "Tertiary link", 5, "medium"),
    ("residential", "Residential street", 6, "medium"), ("unclassified", "Unclassified road", 6, "medium"),
    ("service", "Service road / alley", 7, "low"), ("track", "Track", 8, "low"),
    ("path", "Path", 9, "pedestrian"), ("footway", "Footway", 9, "pedestrian"), ("other", "Other", 9, "low"),
], columns=["code", "label", "hierarchy", "evacuation_capacity"])

DOM_AMENITY = pd.DataFrame([
    ("school", "School", 1, "potential evacuation centre"), ("hospital", "Hospital", 1, "emergency health"),
    ("clinic", "Clinic", 1, "emergency health"), ("police", "Police post", 1, "emergency response"),
    ("community_centre", "Community centre", 1, "potential evacuation centre"),
    ("place_of_worship", "Place of worship", 0, "potential shelter"), ("other", "Other", 0, ""),
], columns=["code", "label", "critical", "flood_role"])

DOM_LANDUSE = pd.DataFrame([(v, v.replace("_", " ").capitalize()) for v in
                            ["residential", "industrial", "commercial", "construction", "landfill", "meadow",
                             "grass", "quarry", "railway", "openground", "garages", "unused", "other"]],
                           columns=["code", "label"])

DOM_WATERWAY = pd.DataFrame([("river", "River"), ("stream", "Stream"), ("drain", "Drain"), ("canal", "Canal")],
                            columns=["code", "label"])


def coded(series, domain):
    s = series.fillna("other").astype(str).str.strip().str.lower()
    return s.where(s.isin(domain.code), "other")


# ---------------------------------------------------------------- feature classes
def load(layer):
    return gpd.read_file(SRC, layer=layer).to_crs(CRS)


def build_feature_classes():
    aoi = load("aoi")[["name", "geometry"]]
    aoi.insert(0, "aoi_id", 1)
    aoi["area_km2"] = (aoi.area / 1e6).round(3)
    aoi_geom = aoi.geometry.iloc[0]

    vil = load("villages").reset_index(drop=True)
    vil = vil.explode(index_parts=False).reset_index(drop=True)
    vil = vil.dissolve(by="name", as_index=False)
    vil.insert(0, "village_id", np.arange(1, len(vil) + 1))
    vil["name"] = vil["name"].str.replace(r"\s*village\s*", " ", case=False, regex=True) \
        .str.replace(r"\(Mukuru\)", "", regex=True).str.strip().str.title()
    vil["area_ha"] = (vil.area / 1e4).round(2)
    vil = vil[["village_id", "name", "osm_id", "area_ha", "geometry"]]

    lu = load("landuse").reset_index(drop=True)
    lu.insert(0, "landuse_id", np.arange(1, len(lu) + 1))
    lu["lu_class"] = coded(lu["landuse"], DOM_LANDUSE)
    lu["area_ha"] = (lu.area / 1e4).round(2)
    lu = lu[["landuse_id", "osm_id", "name", "lu_class", "area_ha", "geometry"]]

    river_line = linemerge(load("river").geometry.iloc[0])
    river = gpd.GeoDataFrame({"river_id": [1], "name": ["Ngong River"], "waterway": ["river"]},
                             geometry=[river_line], crs=CRS)
    river["length_m"] = river.length.round(1)
    # orient downstream (west -> east, the river drains ENE to the Nairobi River)
    main = max(river_line.geoms, key=lambda g: g.length) if river_line.geom_type == "MultiLineString" else river_line
    if main.coords[0][0] > main.coords[-1][0]:
        main = LineString(main.coords[::-1])

    reaches = []
    n = int(np.ceil(main.length / C.REACH_LENGTH_M))
    for i in range(n):
        a, b = i * C.REACH_LENGTH_M, min((i + 1) * C.REACH_LENGTH_M, main.length)
        reaches.append({"reach_id": i + 1, "river_id": 1, "chainage_from_m": round(a, 1),
                        "chainage_to_m": round(b, 1), "geometry": substring(main, a, b)})
    reaches = gpd.GeoDataFrame(reaches, crs=CRS)
    reaches["length_m"] = reaches.length.round(1)

    st = load("streams").reset_index(drop=True)
    st.insert(0, "stream_id", np.arange(1, len(st) + 1))
    st["waterway"] = coded(st["waterway"], DOM_WATERWAY)
    st["length_m"] = st.length.round(1)
    st = st[["stream_id", "osm_id", "waterway", "length_m", "geometry"]]

    corr = load("river_corridor")
    corr.insert(0, "zone_id", 1)
    corr["zone_type"] = f"geometric buffer {C.RIVER_CORRIDOR_M} m"

    rd = load("roads").explode(index_parts=False).reset_index(drop=True)
    rd = rd[rd.geometry.geom_type == "LineString"]
    rd["road_class"] = coded(rd["highway"], DOM_ROAD)

    b = load("buildings").reset_index(drop=True)
    b.insert(0, "bldg_id", np.arange(1, len(b) + 1))
    b["bldg_type"] = coded(b["building"], DOM_BUILDING)
    b["levels"] = pd.to_numeric(b["building:levels"], errors="coerce").astype("Int64")
    b["area_m2"] = b.area.round(1)

    f = load("facilities").reset_index(drop=True)
    f.insert(0, "fac_id", np.arange(1, len(f) + 1))
    f["amenity"] = coded(f["amenity"].str.split(";").str[0], DOM_AMENITY)
    return dict(aoi=aoi, vil=vil, lu=lu, river=river, main=main, reaches=reaches, streams=st,
                corr=corr, roads_raw=rd, b=b, f=f, aoi_geom=aoi_geom)


def build_network(rd):
    """Node the road lines at every intersection -> edges + nodes with topology (from/to node ids)."""
    noded = unary_union(list(rd.geometry))
    segs = gpd.GeoDataFrame(geometry=list(noded.geoms), crs=CRS)
    segs = segs[segs.length > 0.01].reset_index(drop=True)
    mid = segs.copy()
    mid["geometry"] = segs.geometry.interpolate(0.5, normalized=True)
    j = gpd.sjoin_nearest(mid, rd[["osm_id", "name", "road_class", "surface", "geometry"]], how="left",
                          max_distance=0.5).drop_duplicates(subset=mid.index.name or None)
    j = j[~j.index.duplicated()]
    edges = segs.join(j[["osm_id", "name", "road_class", "surface"]])
    edges["road_class"] = edges["road_class"].fillna("other")

    def key(xy):
        return (round(xy[0], 2), round(xy[1], 2))
    node_ids, f_ids, t_ids = {}, [], []
    for g in edges.geometry:
        for coord, out in ((g.coords[0], f_ids), (g.coords[-1], t_ids)):
            k = key(coord)
            node_ids.setdefault(k, len(node_ids) + 1)
            out.append(node_ids[k])
    edges["from_node"], edges["to_node"] = f_ids, t_ids
    edges.insert(0, "edge_id", np.arange(1, len(edges) + 1))
    edges["length_m"] = edges.length.round(1)

    G = nx.Graph()
    G.add_edges_from(zip(edges.from_node, edges.to_node))
    comp = {n: i + 1 for i, cc in enumerate(sorted(nx.connected_components(G), key=len, reverse=True)) for n in cc}
    nodes = gpd.GeoDataFrame({"node_id": list(node_ids.values())},
                             geometry=[Point(k) for k in node_ids], crs=CRS)
    nodes["degree"] = nodes.node_id.map(dict(G.degree())).astype(int)
    nodes["node_type"] = np.select([nodes.degree == 1, nodes.degree == 2], ["dangle", "pseudo"], "junction")
    nodes["component_id"] = nodes.node_id.map(comp)
    edges["component_id"] = edges.from_node.map(comp)
    edges = edges[["edge_id", "osm_id", "name", "road_class", "surface", "from_node", "to_node", "length_m",
                   "component_id", "geometry"]]
    return edges, nodes, G


def link_keys(d, edges):
    b, f, vil, lu = d["b"], d["f"], d["vil"], d["lu"]
    pts = b.copy(); pts["geometry"] = b.representative_point()
    jv = gpd.sjoin(pts[["bldg_id", "geometry"]], vil[["village_id", "geometry"]], predicate="within", how="left")
    b["village_id"] = b.bldg_id.map(jv.drop_duplicates("bldg_id").set_index("bldg_id").village_id).astype("Int64")
    jl = gpd.sjoin(pts[["bldg_id", "geometry"]], lu[["landuse_id", "geometry"]], predicate="within", how="left")
    b["landuse_id"] = b.bldg_id.map(jl.drop_duplicates("bldg_id").set_index("bldg_id").landuse_id).astype("Int64")
    jr = gpd.sjoin_nearest(pts[["bldg_id", "geometry"]], edges[["edge_id", "geometry"]], how="left",
                           distance_col="d")
    jr = jr.drop_duplicates("bldg_id").set_index("bldg_id")
    b["nearest_edge_id"] = b.bldg_id.map(jr.edge_id).astype("Int64")
    b["dist_road_m"] = b.bldg_id.map(jr.d).round(1)
    b["dist_river_m"] = pts.distance(d["main"]).round(1)
    b["reach_id"] = b.bldg_id.map(gpd.sjoin_nearest(pts[["bldg_id", "geometry"]], d["reaches"][["reach_id", "geometry"]])
                                  .drop_duplicates("bldg_id").set_index("bldg_id").reach_id).astype("Int64")
    b["in_corridor"] = pts.within(d["corr"].geometry.iloc[0]).astype(int)
    d["b"] = b[["bldg_id", "osm_id", "bldg_type", "levels", "area_m2", "village_id", "landuse_id", "reach_id",
                "nearest_edge_id", "dist_road_m", "dist_river_m", "in_corridor", "geometry"]]

    jv = gpd.sjoin(f[["fac_id", "geometry"]], vil[["village_id", "geometry"]], predicate="within", how="left")
    f["village_id"] = f.fac_id.map(jv.drop_duplicates("fac_id").set_index("fac_id").village_id).astype("Int64")
    jb = gpd.sjoin(f[["fac_id", "geometry"]], d["b"][["bldg_id", "geometry"]], predicate="within", how="left")
    f["bldg_id"] = f.fac_id.map(jb.drop_duplicates("fac_id").set_index("fac_id").bldg_id).astype("Int64")
    f["dist_river_m"] = f.distance(d["main"]).round(1)
    d["f"] = f[["fac_id", "osm_id", "name", "amenity", "village_id", "bldg_id", "dist_river_m", "geometry"]]


def build_crossings(rd, main, edges):
    pts = []
    for _, r in rd.iterrows():
        x = r.geometry.intersection(main)
        for g in getattr(x, "geoms", [x]):
            if g.is_empty:
                continue
            p = g if g.geom_type == "Point" else g.centroid
            pts.append({"osm_id": r.osm_id, "road_class": r.road_class, "name": r["name"], "geometry": p})
    cr = gpd.GeoDataFrame(pts, crs=CRS)
    cr["k"] = cr.geometry.apply(lambda p: (round(p.x / 5), round(p.y / 5)))
    cr = cr.drop_duplicates("k").drop(columns="k").reset_index(drop=True)
    cr.insert(0, "crossing_id", np.arange(1, len(cr) + 1))
    cr["chainage_m"] = cr.geometry.apply(main.project).round(1)
    cr["crossing_type"] = np.where(cr.road_class.isin(["path", "footway"]), "footbridge", "road bridge/culvert")
    return cr


# ---------------------------------------------------------------- topology rules
def topology(d, edges, nodes, cr):
    errs, summary = [], []

    def rule(rid, name, layer, severity, bad_gdf, idcol, checked):
        n = len(bad_gdf)
        summary.append({"rule_id": rid, "rule": name, "feature_class": layer, "severity": severity,
                        "features_checked": checked, "violations": n, "status": "PASS" if n == 0 else
                        ("FAIL" if severity == "error" else "WARN")})
        if n:
            g = bad_gdf.copy()
            g["geometry"] = g.geometry.representative_point()
            for _, r in g.iterrows():
                errs.append({"rule_id": rid, "feature_class": layer, "feature_id": int(r[idcol]) if idcol else None,
                             "severity": severity, "detail": r.get("detail", ""), "geometry": r.geometry})

    b, vil, lu, f, aoi = d["b"], d["vil"], d["lu"], d["f"], d["aoi_geom"]

    bad = b[~b.is_valid].assign(detail="invalid polygon")
    rule("T01", "Buildings must be valid polygons", "bld_buildings", "error", bad, "bldg_id", len(b))

    s = gpd.sjoin(b[["bldg_id", "geometry"]], b[["bldg_id", "geometry"]], predicate="intersects")
    s = s[s.bldg_id_left < s.bldg_id_right]
    geo = b.set_index("bldg_id").geometry
    s["ov"] = [geo[i].intersection(geo[j]).area for i, j in zip(s.bldg_id_left, s.bldg_id_right)]
    s = s[s.ov > 1.0]
    ov = b.set_index("bldg_id").loc[s.bldg_id_left].reset_index()
    ov["detail"] = [f"overlaps bldg {j} by {a:.1f} m²" for j, a in zip(s.bldg_id_right, s.ov)]
    rule("T02", "Buildings must not overlap (> 1 m²)", "bld_buildings", "error", ov, "bldg_id", len(b))

    bad = b[b.intersects(d["main"])].assign(detail="footprint crosses river centreline")
    rule("T03", "Buildings must not intersect the river centreline", "bld_buildings", "error", bad, "bldg_id", len(b))

    bad = b[~b.representative_point().within(aoi)].assign(detail="outside AOI")
    rule("T04", "Buildings must lie inside the AOI", "bld_buildings", "error", bad, "bldg_id", len(b))

    bad = b[b.area < 4].assign(detail="area < 4 m² (sliver)")
    rule("T05", "Buildings must be larger than 4 m² (no slivers)", "bld_buildings", "warning", bad, "bldg_id", len(b))

    s = gpd.sjoin(vil, vil, predicate="intersects")
    s = s[s.village_id_left < s.village_id_right]
    vg = vil.set_index("village_id").geometry
    s["ov"] = [vg[i].intersection(vg[j]).area for i, j in zip(s.village_id_left, s.village_id_right)]
    s = s[s.ov > 1]
    bad = vil.set_index("village_id").loc[s.village_id_left].reset_index()
    bad["detail"] = [f"overlaps village {j} by {a:.0f} m²" for j, a in zip(s.village_id_right, s.ov)]
    rule("T06", "Villages must not overlap", "adm_villages", "error", bad, "village_id", len(vil))

    s = gpd.sjoin(lu, lu, predicate="intersects")
    s = s[s.landuse_id_left < s.landuse_id_right]
    lg = lu.set_index("landuse_id").geometry
    s["ov"] = [lg[i].intersection(lg[j]).area for i, j in zip(s.landuse_id_left, s.landuse_id_right)]
    s = s[s.ov > 10]
    bad = lu.set_index("landuse_id").loc[s.landuse_id_left].reset_index()
    bad["detail"] = [f"overlaps landuse {j} by {a:.0f} m²" for j, a in zip(s.landuse_id_right, s.ov)]
    rule("T07", "Land-use polygons must not overlap (> 10 m²)", "lu_landuse", "warning", bad, "landuse_id", len(lu))

    rv = d["river"].geometry.iloc[0]
    parts = list(rv.geoms) if rv.geom_type == "MultiLineString" else [rv]
    RG = nx.Graph()
    RG.add_nodes_from(range(len(parts)))
    RG.add_edges_from((i, j) for i in range(len(parts)) for j in range(i + 1, len(parts))
                      if parts[i].distance(parts[j]) <= TOL)
    cc = sorted(nx.connected_components(RG), key=lambda c: -sum(parts[i].length for i in c))
    gaps = [{"river_id": 1, "detail": f"river part group {sum(parts[i].length for i in c):.0f} m separated by "
             f"{min(parts[i].distance(parts[j]) for i in c for j in cc[0]):.1f} m", "geometry": parts[min(c)]}
            for c in cc[1:]]
    rule("T08", f"River parts must form one connected network (gaps > {TOL:g} m)", "hyd_river", "error",
         gpd.GeoDataFrame(gaps, geometry="geometry", crs=CRS) if gaps else b.iloc[0:0], "river_id" if gaps else None,
         len(parts))
    bad = d["reaches"][~d["reaches"].is_simple].assign(detail="self-intersection")
    rule("T09", "River reaches must not self-intersect", "hyd_river_reaches", "error", bad, "reach_id", len(d["reaches"]))

    st = d["streams"]
    bad = st[st.distance(d["main"]) > 5].assign(detail="stream does not connect to river (> 5 m)")
    rule("T10", "Streams must connect to the river (≤ 5 m)", "hyd_streams", "warning", bad, "stream_id", len(st))

    edge_of_aoi = aoi.boundary.buffer(5)
    dang = nodes[(nodes.node_type == "dangle") & ~nodes.within(edge_of_aoi)].assign(detail="dead-end node")
    rule("T11", "Road network should not have dangles (dead ends)", "trn_nodes", "warning", dang, "node_id", len(nodes))

    wk = edges.geometry.apply(lambda g: g.normalize().wkb)
    bad = edges[wk.duplicated()].assign(detail="duplicate edge geometry")
    rule("T12", "Road edges must not be duplicated", "trn_road_edges", "error", bad, "edge_id", len(edges))

    big = max(nodes.component_id.value_counts().index[:1])
    bad = edges[edges.component_id != big].assign(detail="edge not connected to main network")
    rule("T13", "Road edges should connect to the main network", "trn_road_edges", "warning", bad, "edge_id", len(edges))

    k = f.geometry.apply(lambda p: f"{round(p.x)}_{round(p.y)}") + "_" + f.amenity
    bad = f[k.duplicated()].assign(detail="duplicate facility within 1 m")
    rule("T14", "Facilities must not be duplicated", "fac_facilities", "error", bad, "fac_id", len(f))

    crit = f[f.amenity.isin(["school", "hospital", "clinic"])]
    bad = crit[crit.bldg_id.isna()].assign(detail="critical facility point not inside a building footprint")
    rule("T15", "Critical facilities should fall inside a building", "fac_facilities", "warning", bad, "fac_id", len(crit))

    terr = gpd.GeoDataFrame(errs, geometry="geometry", crs=CRS) if errs else gpd.GeoDataFrame(
        columns=["rule_id", "feature_class", "feature_id", "severity", "detail", "geometry"], geometry="geometry", crs=CRS)
    terr.insert(0, "error_id", np.arange(1, len(terr) + 1))
    return terr, pd.DataFrame(summary)


def de9im(d, edges):
    b, vil, corr, main, f = d["b"], d["vil"], d["corr"].geometry.iloc[0], d["main"], d["f"]
    vu = unary_union(vil.geometry)
    rows = []
    w = b.within(vu).sum(); i = b.intersects(vu).sum()
    rows += [("Building → Village", "within", w), ("Building → Village", "overlaps boundary", i - w),
             ("Building → Village", "disjoint", len(b) - i)]
    w = b.within(corr).sum(); i = b.intersects(corr).sum()
    rows += [("Building → River corridor", "within", w), ("Building → River corridor", "overlaps boundary", i - w),
             ("Building → River corridor", "disjoint", len(b) - i)]
    rows += [("Building → River line", "intersects (crosses)", int(b.intersects(main).sum()))]
    rows += [("Village → River line", "crossed by river", int(vil.crosses(main).sum())),
             ("Village → River line", "touches river", int(vil.touches(main).sum())),
             ("Village → River corridor", "intersects", int(vil.intersects(corr).sum()))]
    rows += [("Road edge → River line", "crosses", int(edges.crosses(main).sum())),
             ("Road edge → River line", "touches (ends on river)", int(edges.touches(main).sum()))]
    rows += [("Facility → Building", "within", int(f.bldg_id.notna().sum())),
             ("Facility → River corridor", "within", int(f.within(corr).sum()))]
    rows += [("Village ↔ Village", "touches (shared boundary)",
              int(sum(vil.touches(g).sum() for g in vil.geometry) // 2))]
    df = pd.DataFrame(rows, columns=["relationship", "predicate", "count"])
    df["de9im_pattern"] = df.predicate.map({
        "within": "T*F**F***", "overlaps boundary": "T*T******", "disjoint": "FF*FF****",
        "intersects (crosses)": "T********", "crossed by river": "T*T******", "touches river": "FT*******, F**T*****, F***T****",
        "intersects": "T********", "crosses": "0********", "touches (ends on river)": "FT*******, F**T*****, F***T****",
        "touches (shared boundary)": "F***1****"}).fillna("")
    return df


# ---------------------------------------------------------------- schema metadata
FC = [
    ("adm_aoi", "Administrative", "Polygon", "aoi_id", "Study area boundary (area of interest)"),
    ("adm_villages", "Administrative", "Polygon", "village_id", "Named Mukuru settlement villages (OSM residential)"),
    ("lu_landuse", "Land use", "Polygon", "landuse_id", "OSM land-use polygons"),
    ("hyd_river", "Hydrography", "MultiLineString", "river_id", "Ngong River centreline (merged)"),
    ("hyd_river_reaches", "Hydrography", "LineString", "reach_id", f"River split into {C.REACH_LENGTH_M} m reaches, oriented downstream"),
    ("hyd_streams", "Hydrography", "LineString", "stream_id", "Tributary streams"),
    ("hyd_river_corridor", "Hydrography", "Polygon", "zone_id", f"{C.RIVER_CORRIDOR_M} m river buffer zone"),
    ("hyd_crossings", "Hydrography", "Point", "crossing_id", "Road/path crossings of the river (bridges, culverts)"),
    ("bld_buildings", "Built environment", "Polygon", "bldg_id", "Building footprints with foreign keys and proximity attributes"),
    ("fac_facilities", "Built environment", "Point", "fac_id", "Schools, health, police, worship and community facilities"),
    ("trn_road_edges", "Transport network", "LineString", "edge_id", "Noded road network edges (split at every junction)"),
    ("trn_nodes", "Transport network", "Point", "node_id", "Road network nodes with degree and type"),
    ("topo_errors", "Quality control", "Point", "error_id", "Topology rule violations (location marker)"),
]
DESC = {
    "aoi_id": "Primary key", "village_id": "Primary key / FK → adm_villages", "landuse_id": "Primary key / FK → lu_landuse",
    "river_id": "Primary key / FK → hyd_river", "reach_id": "Primary key / FK → hyd_river_reaches",
    "stream_id": "Primary key", "zone_id": "Primary key", "crossing_id": "Primary key", "bldg_id": "Primary key / FK → bld_buildings",
    "fac_id": "Primary key", "edge_id": "Primary key", "node_id": "Primary key", "error_id": "Primary key",
    "osm_id": "OpenStreetMap way/node id (source lineage)", "name": "Name", "area_km2": "Area (km²)",
    "area_ha": "Area (ha)", "area_m2": "Footprint area (m²)", "length_m": "Length (m)",
    "lu_class": "Land-use class (domain dom_landuse)", "waterway": "Waterway type (domain dom_waterway)",
    "chainage_from_m": "Distance downstream from AOI entry, start (m)", "chainage_to_m": "Chainage end (m)",
    "chainage_m": "Distance downstream along river (m)", "buffer_m": "Buffer distance (m)", "zone_type": "Zone definition",
    "road_class": "Road class (domain dom_road_class)", "crossing_type": "Crossing type",
    "bldg_type": "Building type (domain dom_building_type)", "levels": "Number of storeys (OSM building:levels)",
    "nearest_edge_id": "FK → trn_road_edges (nearest road)", "dist_road_m": "Distance to nearest road (m)",
    "dist_river_m": "Distance to Ngong River (m)", "in_corridor": "1 if inside river corridor",
    "amenity": "Facility type (domain dom_amenity)", "surface": "Road surface (OSM)",
    "from_node": "FK → trn_nodes (start)", "to_node": "FK → trn_nodes (end)", "component_id": "Connected network component",
    "degree": "Number of incident edges", "node_type": "dangle / pseudo / junction", "rule_id": "FK → topo_rules",
    "feature_class": "Feature class with the violation", "feature_id": "Primary key of offending feature",
    "severity": "error / warning", "detail": "Description",
}
RELS = [
    ("adm_villages", "bld_buildings", "1:M", "village_id", "village_id", "spatial (point-in-polygon) → stored FK"),
    ("adm_villages", "fac_facilities", "1:M", "village_id", "village_id", "spatial → stored FK"),
    ("lu_landuse", "bld_buildings", "1:M", "landuse_id", "landuse_id", "spatial → stored FK"),
    ("hyd_river", "hyd_river_reaches", "1:M", "river_id", "river_id", "attribute"),
    ("hyd_river_reaches", "bld_buildings", "1:M", "reach_id", "reach_id", "spatial (nearest) → stored FK"),
    ("bld_buildings", "fac_facilities", "1:M", "bldg_id", "bldg_id", "spatial (point-in-polygon) → stored FK"),
    ("trn_road_edges", "bld_buildings", "1:M", "edge_id", "nearest_edge_id", "spatial (nearest) → stored FK"),
    ("trn_nodes", "trn_road_edges", "1:M", "node_id", "from_node / to_node", "network topology"),
    ("dom_building_type", "bld_buildings", "1:M", "code", "bldg_type", "coded-value domain"),
    ("dom_road_class", "trn_road_edges", "1:M", "code", "road_class", "coded-value domain"),
    ("dom_amenity", "fac_facilities", "1:M", "code", "amenity", "coded-value domain"),
    ("dom_landuse", "lu_landuse", "1:M", "code", "lu_class", "coded-value domain"),
    ("topo_rules", "topo_errors", "1:M", "rule_id", "rule_id", "attribute"),
]


def write_gdb(layers, tables):
    if C.GDB.exists():
        C.GDB.unlink()
    for name, g in layers.items():
        g.to_file(C.GDB, layer=name, driver="GPKG", layer_options={"FID": "fid", "SPATIAL_INDEX": "YES"})
    with sqlite3.connect(C.GDB) as con:
        for name, df in tables.items():
            df.to_sql(name, con, index=False, if_exists="replace")
            con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description) "
                        "VALUES (?, 'attributes', ?, ?)", (name, name, f"{name} table"))
        for name, g in layers.items():
            pk = {x[0]: x[3] for x in FC}.get(name)
            if pk:
                con.execute(f'CREATE UNIQUE INDEX IF NOT EXISTS ux_{name}_{pk} ON "{name}"({pk})')
        for name, col in [("bld_buildings", "village_id"), ("bld_buildings", "reach_id"), ("fac_facilities", "village_id"),
                          ("trn_road_edges", "from_node"), ("trn_road_edges", "to_node")]:
            con.execute(f'CREATE INDEX IF NOT EXISTS ix_{name}_{col} ON "{name}"({col})')


def field_table(layers):
    rows = []
    for name, *_ in FC:
        g = layers[name]
        for c in g.columns:
            if c == "geometry":
                continue
            dt = str(g[c].dtype)
            t = "INTEGER" if "int" in dt.lower() else "REAL" if "float" in dt else "TEXT"
            rows.append({"feature_class": name, "field": c, "type": t,
                         "nullable": "NO" if c == next(x[3] for x in FC if x[0] == name) else
                         ("YES" if g[c].isna().any() else "NO"),
                         "null_pct": round(100 * g[c].isna().mean(), 1), "description": DESC.get(c, "")})
    return pd.DataFrame(rows)


def write_reports(layers, tables, summary, rel, G, nodes, edges):
    C.REPORTS.mkdir(parents=True, exist_ok=True)
    fc = pd.DataFrame(FC, columns=["feature_class", "feature_dataset", "geometry", "primary_key", "description"])
    fc["features"] = fc.feature_class.map(lambda n: len(layers[n]))
    fields = tables["meta_fields"]
    md = [f"---\ntitle: \"Milestone 2 — Feature Schema Documentation\"\nsubtitle: \"Mukuru Flood Risk Geodatabase "
          f"(mukuru_geodatabase.gpkg)\"\ndate: \"Generated {date.today()}\"\n---\n",
          "All feature classes are stored in one OGC GeoPackage, CRS **EPSG:32737** (WGS 84 / UTM 37S, metres), "
          "with an R-tree spatial index and a unique index on every primary key. "
          "Feature datasets are expressed as name prefixes (`adm_`, `lu_`, `hyd_`, `bld_`, `fac_`, `trn_`, `topo_`); "
          "coded-value domains are stored as `dom_*` tables; schema metadata as `meta_*` tables.\n",
          "# 1. Feature classes\n", md_table(fc[["feature_dataset", "feature_class", "geometry", "primary_key",
                                                   "features", "description"]]),
          "\n# 2. Relationship classes (keys)\n",
          md_table(pd.DataFrame(RELS, columns=["origin", "destination", "cardinality", "origin_key", "foreign_key",
                                               "type"])),
          "\n# 3. Coded-value domains\n"]
    for t in ["dom_building_type", "dom_road_class", "dom_amenity", "dom_landuse", "dom_waterway"]:
        md += [f"\n**{t}**\n", md_table(tables[t])]
    md += ["\n# 4. Field definitions\n"]
    for name, *_ in FC:
        md += [f"\n## {name}\n", md_table(fields[fields.feature_class == name].drop(columns="feature_class"),
                                          floatfmt="{:.1f}")]
    p = C.REPORTS / "M2_Feature_Schema.md"
    p.write_text("\n".join(md))
    publish(p)

    n_comp = nx.number_connected_components(G)
    big = max(len(c) for c in nx.connected_components(G))
    nt = nodes.node_type.value_counts()
    md = [f"---\ntitle: \"Milestone 2 — Topology Rules Report\"\nsubtitle: \"Mukuru Flood Risk Geodatabase\"\n"
          f"date: \"Generated {date.today()}\"\n---\n",
          "Topology rules were evaluated with shapely/GEOS predicates in EPSG:32737. Each violation is written as a "
          "point to the `topo_errors` feature class (rule, feature class, feature id, detail), so it can be inspected "
          "and fixed in QGIS. *error* = must be fixed before analysis; *warning* = acceptable or needs review.\n",
          "# 1. Rule results\n", md_table(summary),
          "\n![Topology errors](../../outputs/maps/M2_topology_errors.png)\n",
          "\n# 2. Road network topology\n",
          md_table(pd.DataFrame([
              ("Edges (noded at every junction)", f"{len(edges):,}"), ("Nodes", f"{len(nodes):,}"),
              ("Junction nodes (degree ≥ 3)", f"{nt.get('junction', 0):,}"), ("Pseudo nodes (degree 2)", f"{nt.get('pseudo', 0):,}"),
              ("Dangles (degree 1)", f"{nt.get('dangle', 0):,}"), ("Connected components", f"{n_comp:,}"),
              ("Nodes in largest component", f"{big:,} ({big / len(nodes):.1%})"),
              ("Total network length", f"{edges.length_m.sum() / 1000:,.1f} km")], columns=["metric", "value"])),
          "\n# 3. Spatial relationships (DE-9IM)\n",
          "Counts of features satisfying each topological predicate. Patterns follow the "
          "Dimensionally Extended 9-Intersection Model (interior, boundary, exterior).\n", md_table(rel),
          "\n# 4. Interpretation\n",
          "* **T02 building overlaps** come mainly from OSM mapping of adjoining shacks and duplicated imports; "
          "they inflate footprint area and exposure counts and are resolved in Milestone 4 (cleaning).\n"
          "* **T03 buildings crossing the river centreline** are physically real encroachments on the riverbed "
          "*or* positional error in the river line; they are the highest-exposure structures and are flagged for "
          "field verification.\n"
          "* **T11/T13 dangles and disconnected edges** are expected in an informal settlement (dead-end alleys, "
          "unmapped links). They matter for evacuation routing in later milestones.\n"
          "* **T15** critical facilities mapped as points next to (not inside) a footprint are linked by "
          "nearest-building search in Milestone 4.\n"]
    p = C.REPORTS / "M2_Topology_Report.md"
    p.write_text("\n".join(md))
    publish(p)


def main():
    d = build_feature_classes()
    edges, nodes, G = build_network(d["roads_raw"])
    link_keys(d, edges)
    cr = build_crossings(d["roads_raw"], d["main"], edges)
    terr, summary = topology(d, edges, nodes, cr)
    rel = de9im(d, edges)
    layers = {"adm_aoi": d["aoi"], "adm_villages": d["vil"], "lu_landuse": d["lu"], "hyd_river": d["river"],
              "hyd_river_reaches": d["reaches"], "hyd_streams": d["streams"], "hyd_river_corridor": d["corr"],
              "hyd_crossings": cr, "bld_buildings": d["b"], "fac_facilities": d["f"], "trn_road_edges": edges,
              "trn_nodes": nodes, "topo_errors": terr}
    rules = summary[["rule_id", "rule", "feature_class", "severity"]]
    tables = {"dom_building_type": DOM_BUILDING, "dom_road_class": DOM_ROAD, "dom_amenity": DOM_AMENITY,
              "dom_landuse": DOM_LANDUSE, "dom_waterway": DOM_WATERWAY, "topo_rules": rules,
              "topo_summary": summary, "rel_spatial_predicates": rel,
              "meta_feature_classes": pd.DataFrame(FC, columns=["feature_class", "feature_dataset", "geometry",
                                                                "primary_key", "description"]),
              "meta_relationships": pd.DataFrame(RELS, columns=["origin", "destination", "cardinality", "origin_key",
                                                                "foreign_key", "type"])}
    tables["meta_fields"] = field_table(layers)
    write_gdb(layers, tables)
    import m2_maps
    m2_maps.render(layers)
    write_reports(layers, tables, summary, rel, G, nodes, edges)
    print(summary.to_string(index=False))
    print(rel.to_string(index=False))


if __name__ == "__main__":
    main()
