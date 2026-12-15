"""Milestone 6 (part 1) — Network intelligence.

Builds the road network graph from the clean database (trn_road_edges / trn_nodes), computes
network distances (not straight-line) from villages to critical facilities, allocates each village
to its nearest service facility, and flags road edges that fall inside each flood scenario.

Writes data/processed/mukuru_network.gpkg.
"""
import numpy as np
import pandas as pd
import geopandas as gpd
import networkx as nx
import rasterio
from scipy.spatial import cKDTree

import config as C
from m3_raster_data import GRID30, RD

CRS = C.CRS_ANALYSIS
CLEAN = C.CLEAN_GDB
NET_GPKG = C.PROCESSED / "mukuru_network.gpkg"
OUT = {}
CRITICAL = ["school", "hospital", "clinic"]


def build_graph():
    edges = gpd.read_file(CLEAN, layer="trn_road_edges")
    nodes = gpd.read_file(CLEAN, layer="trn_nodes")
    G = nx.Graph()
    for _, n in nodes.iterrows():
        G.add_node(int(n.node_id), x=n.geometry.x, y=n.geometry.y, degree=int(n.degree))
    for _, e in edges.iterrows():
        G.add_edge(int(e.from_node), int(e.to_node), edge_id=int(e.edge_id), length_m=float(e.length_m))
    comps = list(nx.connected_components(G))
    OUT["graph"] = G
    OUT["components"] = pd.DataFrame({"component": i, "n_nodes": len(c), "n_edges": G.subgraph(c).number_of_edges()}
                                     for i, c in enumerate(comps))
    return G, edges, nodes


def snap_to_node(G, x, y):
    """Nearest graph node to a point; returns (node_id, distance_m)."""
    pts = np.array([[G.nodes[n]["x"], G.nodes[n]["y"]] for n in G.nodes])
    ids = list(G.nodes)
    d, i = cKDTree(pts).query([x, y])
    return ids[i], float(d)


def network_distances(G, sources_xy):
    """Dijkstra from each source point (snapped to nearest node). Returns DataFrame node->dist."""
    rows = []
    for name, (x, y) in sources_xy.items():
        nid, snap_d = snap_to_node(G, x, y)
        # restrict to the source's connected component for speed/correctness
        comp = nx.node_connected_component(G, nid)
        sub = G.subgraph(comp)
        dist = nx.single_source_dijkstra_path_length(sub, nid, weight="length_m")
        for n, d in dist.items():
            rows.append({"source": name, "node_id": n, "dist_m": d + snap_d})
    return pd.DataFrame(rows)


def village_accessibility(G, vil, fac):
    crit = fac[fac.amenity.isin(CRITICAL)].copy()
    src = {f"fac_{int(r.fac_id)}": (r.geometry.x, r.geometry.y) for _, r in crit.iterrows()}
    dists = network_distances(G, src)
    # pivot: distance from each village centroid to each facility
    vil_pts = {f"vil_{int(v.village_id)}": (v.geometry.representative_point().x,
                                            v.geometry.representative_point().y) for _, v in vil.iterrows()}
    vd = network_distances(G, vil_pts)
    # distance village->facility = min over shared nodes of d(vil->n)+d(n->fac); approximate via node sums
    node_tab = dists.pivot_table(index="node_id", columns="source", values="dist_m")
    vtab = vd.pivot_table(index="node_id", columns="source", values="dist_m")
    common = node_tab.index.intersection(vtab.index)
    nt, vt = node_tab.loc[common], vtab.loc[common]
    pairs = []
    for vs in vt.columns:
        for fs in nt.columns:
            pairs.append((vs, fs, float((vt[vs] + nt[fs]).min())))
    pair = pd.DataFrame(pairs, columns=["village", "facility", "dist_m"])
    pair["village_id"] = pair.village.str.replace("vil_", "").astype(int)
    pair["fac_id"] = pair.facility.str.replace("fac_", "").astype(int)
    # per village: nearest school, nearest health facility, nearest critical, catchment counts
    crit_ids = set(crit.fac_id.astype(int))
    rows = []
    for vid, grp in pair.groupby("village_id"):
        g = grp.merge(crit[["fac_id", "amenity"]].assign(fac_id=crit.fac_id.astype(int)), on="fac_id")
        health = g[g.amenity.isin(["hospital", "clinic"])].dist_m.min()
        school = g[g.amenity == "school"].dist_m.min()
        anyc = g.dist_m.min()
        rows.append({"village_id": vid, "dist_health_m": round(health) if np.isfinite(health) else np.nan,
                     "dist_school_m": round(school) if np.isfinite(school) else np.nan,
                     "dist_critical_m": round(anyc) if np.isfinite(anyc) else np.nan})
    acc = pd.DataFrame(rows)
    # facility catchments: villages whose nearest critical facility is this one
    nearest = pair.sort_values("dist_m").drop_duplicates("village").copy()
    nearest["fac_id"] = nearest.facility.str.replace("fac_", "").astype(int)
    cat = nearest.merge(crit[["fac_id", "amenity", "name"]].assign(fac_id=crit.fac_id.astype(int)), on="fac_id")
    cat = cat.groupby(["fac_id", "amenity", "name"], as_index=False).agg(n_villages=("village", "size"))
    cat["village_list"] = cat.fac_id.map(
        nearest.groupby("fac_id").village.apply(lambda s: "; ".join(sorted(set(x.replace("vil_", "") for x in s)))))
    OUT["village_access"] = acc
    OUT["facility_catch"] = cat
    return acc, cat


def flood_flags(edges):
    """Sample each scenario inundation raster at edge midpoints; flag flooded edges."""
    e = edges.copy()
    mid = e.geometry.interpolate(0.5, normalized=True)
    xy = list(zip(mid.x, mid.y))
    for h in ("05", "10", "20"):
        with rasterio.open(RD / f"inund_scen_p{h}m_30m.tif") as r:
            v = np.array([s[0] for s in r.sample(xy)], dtype=float)
        e[f"flooded_p{h}m"] = (v > 0.05)
    OUT["edges_access"] = e[["edge_id", "osm_id", "name", "road_class", "surface_class", "length_m",
                             "from_node", "to_node", "geometry", "flooded_p05m", "flooded_p10m", "flooded_p20m"]]
    return OUT["edges_access"]


def facility_flood_risk(fac):
    """Flag critical facilities inside scenario inundation (sample raster at point)."""
    f = fac.copy()
    xy = list(zip(f.geometry.x, f.geometry.y))
    for h in ("05", "10", "20"):
        with rasterio.open(RD / f"inund_scen_p{h}m_30m.tif") as r:
            v = np.array([s[0] for s in r.sample(xy)], dtype=float)
        f[f"inund_p{h}m"] = v > 0.05
    OUT["fac_risk"] = f[["fac_id", "name", "amenity", "village_id", "dist_river_m", "geometry",
                         "inund_p05m", "inund_p10m", "inund_p20m"]]
    return OUT["fac_risk"]


def write_gpkg(vil, edges_acc):
    if NET_GPKG.exists():
        NET_GPKG.unlink()
    vil_acc = vil[["village_id", "name", "area_ha", "geometry"]].merge(OUT["village_access"], on="village_id", how="left")
    layers = {"adm_villages_access": vil_acc, "trn_road_edges_access": edges_acc,
              "facilities_flood_risk": OUT["fac_risk"]}
    for name, g in layers.items():
        g.to_file(NET_GPKG, layer=name, driver="GPKG", layer_options={"FID": "fid", "SPATIAL_INDEX": "YES"})
    import sqlite3
    con = sqlite3.connect(NET_GPKG)
    for t, df in (("village_accessibility", OUT["village_access"]), ("facility_catchments", OUT["facility_catch"]),
                  ("network_components", OUT["components"]),
                  ("network_summary", pd.DataFrame([{
                      "n_edges": len(edges_acc), "n_nodes": int(pd.concat([edges_acc.from_node, edges_acc.to_node]).nunique()),
                      "n_components": len(OUT["components"]),
                      "pct_edges_flooded_1m": round(float(edges_acc.flooded_p10m.mean() * 100), 2),
                      "pct_edges_flooded_2m": round(float(edges_acc.flooded_p20m.mean() * 100), 2)}]))):
        df.to_sql(t, con, index=False, if_exists="replace")
        con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier) VALUES (?, 'attributes', ?)",
                    (t, t))
    con.commit(); con.close()


def main():
    G, edges, nodes = build_graph()
    vil = gpd.read_file(CLEAN, layer="adm_villages")
    fac = gpd.read_file(CLEAN, layer="fac_facilities")
    acc, cat = village_accessibility(G, vil, fac)
    ea = flood_flags(edges)
    fr = facility_flood_risk(fac)
    write_gpkg(vil, ea)
    print(OUT["components"].to_string(index=False))
    print(acc.sort_values("dist_critical_m").head(10).to_string(index=False))
    print(f"edges flooded @+1m: {ea.flooded_p10m.sum()} / {len(ea)}")
    print(f"network geodatabase -> {NET_GPKG}")


if __name__ == "__main__":
    main()
