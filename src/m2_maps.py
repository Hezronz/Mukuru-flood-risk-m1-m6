"""Maps for Milestone 2."""
import contextily as cx
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.lines import Line2D

import config as C
from render_map import decorate


def render(L):
    C.MAPS.mkdir(parents=True, exist_ok=True)
    # 1. Feature classes / network
    fig, ax = plt.subplots(figsize=(13, 8.5))
    L["adm_aoi"].boundary.plot(ax=ax, color="black", ls="--", lw=1)
    L["adm_villages"].plot(ax=ax, color="#a1d99b", alpha=0.35, edgecolor="#2b8a3e", lw=0.8)
    L["bld_buildings"].plot(ax=ax, color="#bdbdbd", lw=0)
    e = L["trn_road_edges"]
    e[e.component_id == 1].plot(ax=ax, color="#555555", lw=0.6)
    e[e.component_id != 1].plot(ax=ax, color="#e7298a", lw=1.2)
    r = L["hyd_river_reaches"]
    r.plot(ax=ax, column="reach_id", cmap="winter", lw=3)
    n = L["trn_nodes"]
    n[n.node_type == "junction"].plot(ax=ax, color="#252525", markersize=2)
    n[n.node_type == "dangle"].plot(ax=ax, color="#ff7f00", markersize=3)
    L["hyd_crossings"].plot(ax=ax, color="#e31a1c", edgecolor="white", markersize=60, marker="D", zorder=5)
    L["fac_facilities"].plot(ax=ax, color="#ffd92f", edgecolor="black", markersize=12, marker="s", lw=0.3)
    for _, rr in r.iloc[::10].iterrows():
        p = rr.geometry.interpolate(0.5, normalized=True)
        ax.annotate(f"R{rr.reach_id}", (p.x, p.y), xytext=(0, 9), textcoords="offset points", fontsize=6.5,
                    color="#08306b", ha="center")
    cx.add_basemap(ax, crs=C.CRS_ANALYSIS, source=cx.providers.Esri.WorldGrayCanvas, zoom=15, attribution_size=6)
    minx, miny, maxx, maxy = L["adm_aoi"].total_bounds
    ax.set_xlim(minx - 100, maxx + 100); ax.set_ylim(miny - 100, maxy + 100)
    decorate(ax)
    ax.legend(handles=[
        Line2D([], [], color="teal", lw=3, label=f"River reaches ({C.REACH_LENGTH_M} m, R# = reach id)"),
        Line2D([], [], marker="D", ls="", mfc="#e31a1c", mec="white", ms=8, label="River crossings (bridges/culverts)"),
        Line2D([], [], color="#555555", lw=0.8, label="Road edges — main network"),
        Line2D([], [], color="#e7298a", lw=1.2, label="Road edges — disconnected components"),
        Line2D([], [], marker="o", ls="", color="#252525", ms=3, label="Junction nodes"),
        Line2D([], [], marker="o", ls="", color="#ff7f00", ms=3, label="Dangle nodes"),
        mpatches.Patch(color="#bdbdbd", label="bld_buildings"),
        mpatches.Patch(facecolor="#a1d99b", edgecolor="#2b8a3e", label="adm_villages"),
        Line2D([], [], marker="s", ls="", mfc="#ffd92f", mec="black", label="fac_facilities"),
    ], loc="upper left", fontsize=7.5, framealpha=0.92)
    ax.set_title("Milestone 2 — Feature classes and network topology (EPSG:32737)", fontsize=12,
                 fontweight="bold", loc="left")
    fig.tight_layout(); fig.savefig(C.MAPS / "M2_feature_classes_network.png", dpi=200); plt.close(fig)

    # 2. Topology errors
    fig, ax = plt.subplots(figsize=(13, 8.5))
    L["adm_aoi"].boundary.plot(ax=ax, color="black", ls="--", lw=1)
    L["bld_buildings"].plot(ax=ax, color="#d9d9d9", lw=0)
    L["hyd_river"].plot(ax=ax, color="#08519c", lw=2)
    L["trn_road_edges"].plot(ax=ax, color="#969696", lw=0.4)
    t = L["topo_errors"]
    cmap = plt.get_cmap("tab10")
    handles = []
    for i, (rid, g) in enumerate(t.groupby("rule_id")):
        g.plot(ax=ax, color=cmap(i % 10), markersize=10 if len(g) > 50 else 30,
               marker="x" if g.severity.iloc[0] == "error" else "o", lw=1)
        handles.append(Line2D([], [], marker="x" if g.severity.iloc[0] == "error" else "o", ls="", color=cmap(i % 10),
                              label=f"{rid} ({g.severity.iloc[0]}): {len(g):,}"))
    cx.add_basemap(ax, crs=C.CRS_ANALYSIS, source=cx.providers.Esri.WorldGrayCanvas, zoom=15, attribution_size=6)
    minx, miny, maxx, maxy = L["adm_aoi"].total_bounds
    ax.set_xlim(minx - 100, maxx + 100); ax.set_ylim(miny - 100, maxy + 100)
    decorate(ax)
    ax.legend(handles=handles, loc="upper left", fontsize=8, title="Topology violations", framealpha=0.92)
    ax.set_title("Milestone 2 — Topology rule violations (topo_errors)", fontsize=12, fontweight="bold", loc="left")
    fig.tight_layout(); fig.savefig(C.MAPS / "M2_topology_errors.png", dpi=200); plt.close(fig)
