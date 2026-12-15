"""Milestone 6 (part 2) — Spatial decision rules and the spatial intelligence model.

1. Geocoding / spatial referencing: a gazetteer table giving every named feature a place name,
   type and coordinate (EPSG:4326), so any location can be written as e.g. 'Mombasa village'.
2. Binary decision rules: transparent pass/fail flags (inundated building, facility at risk,
   village priority, road access blocked).
3. Weighted risk index per building (0-100) from Milestone-5 inputs, rolled up to villages, with a
   weight-perturbation sensitivity check on the village ranking.
4. Recommendations per village derived from the rules that fire.

Reads data/processed/mukuru_analysis.gpkg (M5) and data/processed/mukuru_network.gpkg (M6a).
Writes data/processed/mukuru_decision_system.gpkg — the decision-support database.
"""
import json
import sqlite3

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from scipy.stats import spearmanr
from shapely.geometry import Point

import config as C
from m3_raster_data import GRID30, RD

CRS = C.CRS_ANALYSIS
ANALYSIS = C.PROCESSED / "mukuru_analysis.gpkg"
NET = C.PROCESSED / "mukuru_network.gpkg"
DECISION = C.PROCESSED / "mukuru_decision_system.gpkg"
OUT = {}

# risk index weights (documented; sensitivity-tested below)
W = {"hazard": 0.45, "exposure": 0.25, "inundation": 0.20, "access": 0.10}
RULES = [
    ("R1", "building_inundated_1m", "bld_buildings", "inund_depth_p10m > 0",
     "building inside +1 m scenario flood", "evacuate / raise floor in event"),
    ("R2", "building_inundated_2m", "bld_buildings", "inund_depth_p20m > 0",
     "building inside +2 m scenario flood", "relocation candidate"),
    ("R3", "facility_at_risk", "fac_facilities", "inund_p10m = 1 OR dist_river_m <= 300 OR linked building HAR < 3",
     "school/clinic/hospital exposed", "protect or relocate facility"),
    ("R4", "village_priority", "adm_villages", "mean_risk_index >= 60 AND access_score <= 40",
     "high risk and poor access to help", "priority intervention village"),
    ("R5", "road_cut_by_flood", "trn_road_edges", "flooded_p10m = 1",
     "road segment inside +1 m scenario", "flag on evacuation/access map"),
]


def scores(b, vil_acc, edges_acc):
    """Per-building risk index 0-100 and binary flags."""
    b = b.copy()
    # component scores already 0-100 or normalised
    b["s_hazard"] = b.hazard_index.clip(0, 100).fillna(0)
    b["s_exposure"] = b.exposure_index.clip(0, 100).fillna(0)
    depth_max = b[["inund_depth_p05m", "inund_depth_p10m", "inund_depth_p20m"]].max(axis=1).fillna(0)
    b["s_inundation"] = (depth_max.clip(0, 2) / 2 * 100).round(1)
    # access penalty: buildings inherit their village's network distance to nearest critical facility
    # (higher = farther from help = worse, so it adds to risk)
    vd = vil_acc.set_index("village_id")["dist_critical_m"]
    b["dist_critical_m"] = b.village_id.map(vd)
    b["s_access"] = (b.dist_critical_m.fillna(3000) / 30).clip(0, 100).round(1)
    b["risk_index"] = (W["hazard"] * b.s_hazard + W["exposure"] * b.s_exposure +
                       W["inundation"] * b.s_inundation + W["access"] * b.s_access).round(1)
    b["risk_class"] = pd.cut(b.risk_index, [-1, 30, 55, 75, 100],
                             labels=["low", "moderate", "high", "very high"], right=True)
    b["rule_inund_1m"] = b.inund_1m.astype(int)
    b["rule_inund_2m"] = (b.inund_depth_p20m > 0).astype(int)
    b["rule_high_risk"] = (b.risk_index >= 75).astype(int)
    OUT["bld_scores"] = b
    return b


def village_rollup(b, vil, vil_acc, fac_risk):
    vil = vil[["village_id", "name", "area_ha", "geometry"]].merge(vil_acc, on="village_id", how="left")
    g = b.dropna(subset=["village_id"]).groupby("village_id")
    agg = g.agg(n_buildings=("bldg_id", "size"), mean_risk=("risk_index", "mean"),
                pct_inund_1m=("inund_1m", lambda s: round(s.mean() * 100, 1)),
                n_high_risk=("rule_high_risk", "sum"), mean_har=("har_m", "mean")).reset_index()
    vil = vil.merge(agg, on="village_id", how="left").fillna({"n_buildings": 0, "mean_risk": 0,
                                                            "pct_inund_1m": 0, "n_high_risk": 0})
    vil["mean_risk"] = vil.mean_risk.round(1); vil["mean_har"] = vil.mean_har.round(2)
    vil["access_score"] = (100 - (vil.dist_critical_m.fillna(3000) / 30).clip(0, 100)).round(1)
    # recommendations from rules
    def recommend(r):
        recs = []
        if r["mean_risk"] >= 60 and r["access_score"] <= 40:
            recs.append("Priority intervention: high risk + poor access — drainage clearing, early-warning point")
        elif r["mean_risk"] >= 60:
            recs.append("High hazard: targeted drainage and household preparedness")
        if r["pct_inund_1m"] >= 25:
            recs.append("Large inundated share at +1 m — review relocation/vertical solutions")
        if pd.notna(r.get("n_crit_at_risk")) and r["n_crit_at_risk"] > 0:
            recs.append("Critical facilities exposed — protect or relocate")
        return "; ".join(recs) if recs else "Monitor — risk below intervention threshold"
    crit_risk = fac_risk[fac_risk.inund_p10m].groupby("village_id").size().rename("n_crit_at_risk")
    vil = vil.merge(crit_risk, on="village_id", how="left").fillna({"n_crit_at_risk": 0})
    vil["n_crit_at_risk"] = vil.n_crit_at_risk.astype(int)
    vil["recommendation"] = vil.apply(recommend, axis=1)
    vil["priority_rank"] = vil.mean_risk.rank(ascending=False, method="min").astype(int)
    OUT["vil_risk"] = vil.sort_values("priority_rank")
    return vil


def sensitivity(vil):
    """Perturb weights ±20 % and re-rank villages from building scores; report rank correlation."""
    b = OUT["bld_scores"]
    base = b.groupby("village_id").risk_index.mean()
    rng = np.random.default_rng(7)
    rhos = []
    for _ in range(200):
        w = {k: max(0.01, v * (1 + rng.uniform(-0.2, 0.2))) for k, v in W.items()}
        s = w["hazard"] * b.s_hazard + w["exposure"] * b.s_exposure + w["inundation"] * b.s_inundation + \
            w["access"] * b.s_access
        alt = s.groupby(b.village_id).mean()
        common = base.index.intersection(alt.index)
        rhos.append(spearmanr(base.loc[common].rank(), alt.loc[common].rank()).statistic)
    OUT["sensitivity"] = pd.DataFrame([{"weight_perturbation": "uniform +/-20%", "n_trials": len(rhos),
                                        "mean_spearman_rho": round(float(np.mean(rhos)), 3),
                                        "min_spearman_rho": round(float(np.min(rhos)), 3)}])
    return OUT["sensitivity"]


def gazetteer(vil, fac, river):
    rows = []
    for _, v in vil.iterrows():
        p = v.geometry.representative_point()
        rows.append({"name": v["name"], "feat_type": "village", "sublabel": f"{v.area_ha:.0f} ha",
                     "x": round(p.x, 6), "y": round(p.y, 6), "crs": "EPSG:4326"})
    f_named = fac[fac["name"].notna()]
    for _, f in f_named.iterrows():
        pt = f.geometry if f.geometry.geom_type == "Point" else f.geometry.representative_point()
        c = gpd.GeoSeries([pt], crs=CRS).to_crs(4326).iloc[0]
        rows.append({"name": str(f["name"]), "feat_type": f.amenity, "sublabel": "facility",
                     "x": round(c.x, 6), "y": round(c.y, 6), "crs": "EPSG:4326"})
    r = river.union_all()
    c = gpd.GeoSeries([r.interpolate(0.5, normalized=True)], crs=CRS).to_crs(4326).iloc[0]
    rows.append({"name": "Ngong River", "feat_type": "river", "sublabel": f"{river.length_m.iloc[0]/1000:.1f} km in AOI",
                 "x": round(c.x, 6), "y": round(c.y, 6), "crs": "EPSG:4326"})
    OUT["gazetteer"] = pd.DataFrame(rows)
    return OUT["gazetteer"]


def write_gpkg(vil_risk, b, edges_acc):
    if DECISION.exists():
        DECISION.unlink()
    b_out = b[["bldg_id", "village_id", "reach_id", "har_m", "dist_river_m", "slope_deg", "flood_class",
               "hazard_index", "exposure_index", "s_hazard", "s_exposure", "s_inundation", "s_access",
               "inund_depth_p05m", "inund_depth_p10m", "inund_depth_p20m", "inund_1m", "risk_index", "risk_class",
               "rule_inund_1m", "rule_inund_2m", "rule_high_risk", "geometry"]]
    layers = {"bld_risk_scores": b_out, "adm_villages_risk": vil_risk,
              "trn_road_edges_access": edges_acc[["edge_id", "name", "road_class", "length_m", "geometry",
                                                  "flooded_p05m", "flooded_p10m", "flooded_p20m"]]}
    for name, g in layers.items():
        g.to_file(DECISION, layer=name, driver="GPKG", layer_options={"FID": "fid", "SPATIAL_INDEX": "YES"})
    con = sqlite3.connect(DECISION)
    for v, sql in {
        "v_priority_villages": """SELECT village_id, name, priority_rank, mean_risk, pct_inund_1m, n_high_risk,
            access_score, dist_critical_m, n_crit_at_risk, recommendation
            FROM adm_villages_risk ORDER BY priority_rank""",
        "v_high_risk_buildings": """SELECT b.bldg_id, v.name AS village, b.har_m, b.risk_index, b.risk_class,
            b.inund_depth_p10m FROM bld_risk_scores b LEFT JOIN adm_villages_risk v USING (village_id)
            WHERE b.risk_index >= 75 ORDER BY b.risk_index DESC""",
    }.items():
        con.execute(f"DROP VIEW IF EXISTS {v}")
        con.execute(f"CREATE VIEW {v} AS {sql}")
        con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description) "
                    "VALUES (?, 'attributes', ?, 'SQL view')", (v, v))
    for t, df in (("gazetteer", OUT["gazetteer"]), ("risk_rules", pd.DataFrame(RULES, columns=[
            "rule_id", "rule_name", "applies_to", "condition", "meaning", "action"])),
            ("model_weights", pd.DataFrame([{"component": k, "weight": v} for k, v in W.items()])),
            ("village_accessibility", pd.read_sql("SELECT * FROM village_accessibility",
                                                   sqlite3.connect(str(NET)))),
            ("facility_catchments", pd.read_sql("SELECT * FROM facility_catchments",
                                                 sqlite3.connect(str(NET)))),
            ("sensitivity_check", OUT["sensitivity"])):
        df.to_sql(t, con, index=False, if_exists="replace")
        con.execute("INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier) VALUES (?, 'attributes', ?)",
                    (t, t))
    con.commit(); con.close()


def main():
    b = gpd.read_file(ANALYSIS, layer="bld_risk_inputs")
    vil = gpd.read_file(ANALYSIS, layer="adm_villages_metrics")[["village_id", "name", "area_ha", "geometry"]]
    vil_acc = pd.read_sql("SELECT * FROM village_accessibility", sqlite3.connect(str(NET)))
    edges_acc = gpd.read_file(NET, layer="trn_road_edges_access")
    fac_risk = gpd.read_file(NET, layer="facilities_flood_risk")
    fac = gpd.read_file(C.CLEAN_GDB, layer="fac_facilities")
    river = gpd.read_file(C.CLEAN_GDB, layer="hyd_river")

    scores(b, vil_acc, edges_acc)
    village_rollup(OUT["bld_scores"], vil, vil_acc, fac_risk)
    sensitivity(OUT["bld_scores"])
    gazetteer(OUT["vil_risk"], fac, river)
    write_gpkg(OUT["vil_risk"], OUT["bld_scores"], edges_acc)
    print(OUT["sensitivity"].to_string(index=False))
    print(OUT["vil_risk"][["priority_rank", "name", "mean_risk", "pct_inund_1m", "access_score",
                           "n_crit_at_risk"]].head(10).to_string(index=False))
    print(f"decision system -> {DECISION}")


if __name__ == "__main__":
    main()
