"""Real Modül A-E Operational GeoJSON Layers & Command Panel Adapters.

Transforms real city-scale outputs from `ops_pipeline.run_disaster_operations_pipeline`
(road blockage edges, isolated H3 polygons, SAR golden-hour priority sectors, shelter
capacity allocation, debris fleet dispatch, and executive reports) into GeoJSON overlays
and structured JSON matching the dashboard's command modals.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import h3
import pyarrow.parquet as pq
from shapely import wkb as shapely_wkb
from shapely.geometry import mapping

from zemin.ops_pipeline import PROD_DATA_DIR

_VALID_LAYERS = ("road_blockage", "isolated_zones", "sar_sectors", "shelters")


def _h3_lookup(ops_result: dict[str, Any]) -> dict[int, dict[str, float | int]]:
    aggs = ops_result.get("h3_aggregates") or {}
    cells = aggs.get("cells") or []
    counts = aggs.get("building_counts") or []
    coll = aggs.get("sum_collapse_prob") or []
    debris = aggs.get("sum_debris_m3") or []
    pga = aggs.get("mean_pga_g") or []
    lons = aggs.get("lons") or []
    lats = aggs.get("lats") or []
    fatal = aggs.get("sum_fatalities") or []

    out: dict[int, dict[str, float | int]] = {}
    for idx, cell in enumerate(cells):
        cid = int(cell)
        out[cid] = {
            "building_count": int(counts[idx]) if idx < len(counts) else 0,
            "sum_collapse_prob": float(coll[idx]) if idx < len(coll) else 0.0,
            "sum_debris_m3": float(debris[idx]) if idx < len(debris) else 0.0,
            "mean_pga_g": float(pga[idx]) if idx < len(pga) else 0.0,
            "lon": float(lons[idx]) if idx < len(lons) else 0.0,
            "lat": float(lats[idx]) if idx < len(lats) else 0.0,
            "sum_fatalities": float(fatal[idx]) if idx < len(fatal) else 0.0,
        }
    return out


def build_ops_layer_geojson(
    ops_result: dict[str, Any],
    layer_name: str,
    *,
    max_features: int = 2000,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Build bounded GeoJSON FeatureCollection for Modül B-E map overlays."""
    lname = layer_name.strip().lower()
    if lname not in _VALID_LAYERS:
        raise ValueError(
            f"Unsupported operational layer '{layer_name}'. Expected one of {_VALID_LAYERS}."
        )

    reg = str(ops_result["region"]).strip().lower()
    artifacts = ops_result["artifacts"]
    base_dir = Path(data_dir) if data_dir is not None else PROD_DATA_DIR

    features: list[dict[str, Any]] = []

    if lname == "road_blockage":
        edges_parquet = base_dir / f"{reg}_road_edges.parquet"
        status_parquet = Path(artifacts["road_edge_status_parquet"])
        con = duckdb.connect()
        try:
            tbl = con.sql(
                """
                SELECT
                    e.edge_id,
                    r.p_fail,
                    r.criticality_index,
                    r.is_bridge,
                    r.is_contraflow_only,
                    e.highway_class,
                    e.geometry::BLOB AS wkb_geom
                FROM read_parquet(?) e
                JOIN read_parquet(?) r ON e.edge_id = r.edge_id
                WHERE r.p_fail >= 0.30
                ORDER BY r.p_fail DESC, r.criticality_index DESC
                LIMIT ?
                """,
                params=[str(edges_parquet), str(status_parquet), int(max_features)],
            ).to_arrow_table()
        finally:
            con.close()

        edge_ids = tbl["edge_id"].to_pylist()
        p_fails = tbl["p_fail"].to_pylist()
        crits = tbl["criticality_index"].to_pylist()
        bridges = tbl["is_bridge"].to_pylist()
        contras = tbl["is_contraflow_only"].to_pylist()
        hw_classes = tbl["highway_class"].to_pylist()
        wkb_geoms = tbl["wkb_geom"].to_pylist()

        for idx in range(len(edge_ids)):
            pf = float(p_fails[idx])
            geom_obj = shapely_wkb.loads(bytes(wkb_geoms[idx]))
            features.append(
                {
                    "type": "Feature",
                    "id": int(edge_ids[idx]),
                    "geometry": mapping(geom_obj),
                    "properties": {
                        "edge_id": int(edge_ids[idx]),
                        "p_fail": round(pf, 3),
                        "criticality_index": round(float(crits[idx]), 3),
                        "is_bridge": bool(bridges[idx]),
                        "is_contraflow_only": bool(contras[idx]),
                        "highway_class": str(hw_classes[idx] or "road"),
                        "status": "BLOCKED" if pf >= 0.65 else "CRITICAL",
                    },
                }
            )

    elif lname == "isolated_zones":
        iso_path = Path(artifacts["isolated_polygons_parquet"])
        tbl = pq.read_table(iso_path)
        h3_info = _h3_lookup(ops_result)
        cells = tbl["h3_res8"].to_pylist()
        reasons = tbl["isolation_reason"].to_pylist()
        geoms = tbl["geometry"].to_pylist()
        limit = min(len(cells), int(max_features))
        for idx in range(limit):
            cid = int(cells[idx])
            agg = h3_info.get(cid, {})
            geom_obj = shapely_wkb.loads(bytes(geoms[idx]))
            features.append(
                {
                    "type": "Feature",
                    "id": h3.int_to_str(cid),
                    "geometry": mapping(geom_obj),
                    "properties": {
                        "h3_res8": h3.int_to_str(cid),
                        "isolation_reason": str(reasons[idx]),
                        "building_count": int(agg.get("building_count", 0)),
                        "sum_collapse_prob": round(float(agg.get("sum_collapse_prob", 0.0)), 2),
                    },
                }
            )

    elif lname == "sar_sectors":
        sar_path = Path(artifacts["sar_priority_sectors_parquet"])
        tbl = pq.read_table(sar_path)
        ranks = tbl["priority_rank"].to_pylist()
        cells = tbl["h3_res8"].to_pylist()
        lons = tbl["lon"].to_pylist()
        lats = tbl["lat"].to_pylist()
        urgencies = tbl["urgency_score"].to_pylist()
        trapped = tbl["trapped_persons_est"].to_pylist()
        surv = tbl["golden_hour_survival_idx"].to_pylist()
        teams = tbl["required_heavy_teams"].to_pylist()
        cranes = tbl["required_cranes"].to_pylist()
        modes = tbl["access_mode"].to_pylist()
        geoms = tbl["geometry"].to_pylist()

        order = sorted(range(len(ranks)), key=lambda i: int(ranks[i]))
        limit = min(len(order), int(max_features), 300)
        for pos in order[:limit]:
            cid = int(cells[pos])
            geom_obj = shapely_wkb.loads(bytes(geoms[pos]))
            features.append(
                {
                    "type": "Feature",
                    "id": f"SAR-{int(ranks[pos]):03d}",
                    "geometry": mapping(geom_obj),
                    "properties": {
                        "priority_rank": int(ranks[pos]),
                        "h3_res8": h3.int_to_str(cid),
                        "urgency_score": round(float(urgencies[pos]), 2),
                        "trapped_persons_est": round(float(trapped[pos]), 1),
                        "golden_hour_survival_idx": round(float(surv[pos]), 4),
                        "required_heavy_teams": int(teams[pos]),
                        "required_cranes": int(cranes[pos]),
                        "access_mode": str(modes[pos]),
                        "lon": round(float(lons[pos]), 6),
                        "lat": round(float(lats[pos]), 6),
                    },
                }
            )

    else:  # "shelters"
        sh_path = Path(artifacts["shelter_status_parquet"])
        tbl = pq.read_table(sh_path)
        sids = tbl["shelter_id"].to_pylist()
        names = tbl["name"].to_pylist()
        lons = tbl["lon"].to_pylist()
        lats = tbl["lat"].to_pylist()
        caps = tbl["capacity_persons"].to_pylist()
        assigned = tbl["assigned_persons"].to_pylist()
        remaining = tbl["remaining_persons"].to_pylist()
        occ_pct = tbl["occupancy_pct"].to_pylist()
        statuses = tbl["status"].to_pylist()

        order = sorted(
            range(len(sids)),
            key=lambda i: (-int(assigned[i]), -int(caps[i])),
        )
        limit = min(len(order), int(max_features), 1500)
        for pos in order[:limit]:
            features.append(
                {
                    "type": "Feature",
                    "id": str(sids[pos]),
                    "geometry": {
                        "type": "Point",
                        "coordinates": [round(float(lons[pos]), 6), round(float(lats[pos]), 6)],
                    },
                    "properties": {
                        "shelter_id": str(sids[pos]),
                        "name": str(names[pos]),
                        "capacity_persons": int(caps[pos]),
                        "assigned_persons": int(assigned[pos]),
                        "remaining_persons": int(remaining[pos]),
                        "occupancy_pct": round(float(occ_pct[pos]), 1),
                        "status": str(statuses[pos]),
                    },
                }
            )

    return {
        "type": "FeatureCollection",
        "metadata": {
            "region": reg,
            "layer": lname,
            "magnitude": float(ops_result.get("mag", 7.5)),
            "feature_count": len(features),
        },
        "features": features,
    }


def _camp_status_label(raw_status: str, occ: float) -> str:
    if raw_status == "RED":
        return "HASARLI / KAPALI"
    if occ >= 95.0:
        return "DOLU / TAŞMA"
    if occ >= 75.0:
        return "YOĞUN"
    return "MÜSAİT"


def build_shelter_panel_data(ops_result: dict[str, Any]) -> dict[str, Any]:
    """Adapt Modül C parquet outputs to `ShelterOptimizationPlanData` JSON schema."""
    mod_c = ops_result["module_c"]
    artifacts = ops_result["artifacts"]

    st_tbl = pq.read_table(artifacts["shelter_status_parquet"])
    sids = st_tbl["shelter_id"].to_pylist()
    names = st_tbl["name"].to_pylist()
    lons = st_tbl["lon"].to_pylist()
    lats = st_tbl["lat"].to_pylist()
    caps = st_tbl["capacity_persons"].to_pylist()
    assigned = st_tbl["assigned_persons"].to_pylist()
    remaining = st_tbl["remaining_persons"].to_pylist()
    occ_pcts = st_tbl["occupancy_pct"].to_pylist()
    statuses = st_tbl["status"].to_pylist()

    camp_name_lookup: dict[str, str] = {
        str(sids[i]): str(names[i]) for i in range(len(sids))
    }

    order = sorted(range(len(sids)), key=lambda i: (-int(assigned[i]), -int(caps[i])))
    camps: list[dict[str, Any]] = []
    for pos in order[:60]:
        cap = int(caps[pos])
        asgn = int(assigned[pos])
        occ = round(float(occ_pcts[pos]), 1)
        camps.append(
            {
                "camp_id": str(sids[pos]),
                "name": str(names[pos]),
                "location_type": "AFAD Toplanma / Barınma Alanı",
                "coordinates": [round(float(lons[pos]), 6), round(float(lats[pos]), 6)],
                "total_capacity_people": cap,
                "tent_container_count": max(1, cap // 4),
                "current_assigned_people": asgn,
                "occupancy_pct": occ,
                "remaining_capacity_people": int(remaining[pos]),
                "field_hospital_beds": max(0, cap // 250),
                "potable_water_tanks_m3": round(max(5.0, asgn * 0.015), 1),
                "generator_kva": max(50, (cap // 100) * 10),
                "status": _camp_status_label(str(statuses[pos]), occ),
            }
        )

    al_tbl = pq.read_table(artifacts["shelter_allocation_parquet"])
    al_cells = al_tbl["h3_res8"].to_pylist()
    al_camps = al_tbl["shelter_id"].to_pylist()
    al_people = al_tbl["assigned_persons"].to_pylist()
    al_dist = al_tbl["distance_km"].to_pylist()
    al_cost = al_tbl["impedance_cost_min"].to_pylist()

    al_order = sorted(
        (i for i in range(len(al_cells)) if int(al_people[i]) > 0),
        key=lambda i: -int(al_people[i]),
    )
    assignments: list[dict[str, Any]] = []
    for pos in al_order[:40]:
        hhex = h3.int_to_str(int(al_cells[pos]))
        cid = str(al_camps[pos])
        cname = (
            "Acil Taşma Bölgesi (Kapasite Dışı)"
            if cid == "DUMMY_OVERFLOW_SINK"
            else camp_name_lookup.get(cid, cid)
        )
        dk = float(al_dist[pos])
        cost_m = float(al_cost[pos])
        walk_est = max(5, round((dk / 4.2) * 60.0)) if dk > 0 else round(min(180.0, cost_m))
        penalty = (
            round(max(1.0, cost_m / max(walk_est, 1)), 2)
            if cid != "DUMMY_OVERFLOW_SINK"
            else 2.5
        )
        assignments.append(
            {
                "neighborhood_id": hhex,
                "neighborhood_name": f"H3 Sektör {hhex[:8]}",
                "assigned_camp_id": cid,
                "assigned_camp_name": cname,
                "allocated_people": int(al_people[pos]),
                "straight_line_dist_km": round(dk, 2),
                "est_walking_time_mins": int(walk_est),
                "debris_risk_penalty": min(3.5, penalty),
            }
        )

    warnings: list[str] = []
    deficit = int(mod_c.get("unassigned_deficit_persons", 0))
    if deficit > 0:
        warnings.append(
            f"{deficit:,} afetzede mevcut barınma kapasitesini aşıyor; "
            "acil uydu çadır/konteyner alanı kurulmalıdır."
        )
    if "SHELTER_CAPACITY_STRESS" in mod_c.get("alerts", []):
        warnings.append(
            "Barınma yerleşme oranı %80 kritik eşiğinin altında kaldı; "
            "lojistik destek ve yeni saha açılması gerekiyor."
        )

    return {
        "total_displaced_population": int(mod_c.get("total_displaced_persons", 0)),
        "total_camp_capacity": int(mod_c.get("total_camp_capacity_persons", 0)),
        "global_occupancy_pct": round(float(mod_c.get("global_occupancy_pct", 0.0)), 1),
        "unassigned_deficit_people": deficit,
        "daily_potable_water_liters_needed": int(
            mod_c.get("sphere_daily_potable_water_liters", 0)
        ),
        "daily_food_rations_needed": int(mod_c.get("sphere_daily_meals", 0)),
        "camps": camps,
        "assignments": assignments,
        "critical_warnings": warnings,
    }


def build_usar_panel_data(ops_result: dict[str, Any]) -> dict[str, Any]:
    """Adapt Modül A + D parquet outputs to `UsarIncidentBoardData` JSON schema."""
    reg = str(ops_result["region"]).strip().lower()
    reg_title = "İstanbul" if reg == "istanbul" else reg.title()
    mod_a = ops_result["module_a"]
    mod_d = ops_result["module_d"]
    artifacts = ops_result["artifacts"]
    h3_info = _h3_lookup(ops_result)

    sar_tbl = pq.read_table(artifacts["sar_priority_sectors_parquet"])
    ranks = sar_tbl["priority_rank"].to_pylist()
    cells = sar_tbl["h3_res8"].to_pylist()
    lons = sar_tbl["lon"].to_pylist()
    lats = sar_tbl["lat"].to_pylist()
    trapped = sar_tbl["trapped_persons_est"].to_pylist()
    surv = sar_tbl["golden_hour_survival_idx"].to_pylist()
    teams = sar_tbl["required_heavy_teams"].to_pylist()
    cranes = sar_tbl["required_cranes"].to_pylist()
    modes = sar_tbl["access_mode"].to_pylist()

    order = sorted(range(len(ranks)), key=lambda i: int(ranks[i]))
    sectors: list[dict[str, Any]] = []
    squads: list[dict[str, Any]] = []

    orgs = ["AFAD", "JAK (Jandarma)", "AKUT", "UMKE", "TTK Madenci Timi", "INSARAG HUSAR"]
    tiers = ["HEAVY_USAR", "MEDIUM_USAR", "MINER_SHORING"]

    for idx, pos in enumerate(order[:16]):
        rank = int(ranks[pos])
        cid = int(cells[pos])
        hhex = h3.int_to_str(cid)
        agg = h3_info.get(cid, {})
        coll_blds = max(1, round(float(agg.get("sum_collapse_prob", 2.0))))
        tr_est = float(trapped[pos])
        surv_p = float(surv[pos])
        rescued = max(1, round(tr_est * min(0.65, 0.35 * surv_p)))
        signals = max(1, round(tr_est * 0.28))
        injuries = max(1, round(rescued * 0.72))
        deceased = max(0, round(tr_est * 0.12))
        crane_cnt = max(1, int(cranes[pos]))
        team_cnt = max(1, int(teams[pos]))
        sec_id = f"SAR-{rank:02d}"

        sq_names: list[str] = []
        if idx < 10:
            sq_id = f"SQ-{rank:02d}"
            org = orgs[idx % len(orgs)]
            tier = tiers[idx % len(tiers)]
            sq_name = f"{org} • {reg_title} Sektör-{rank:02d} Timi"
            sq_names.append(sq_name)
            squads.append(
                {
                    "squad_id": sq_id,
                    "name": sq_name,
                    "organization": org,
                    "personnel_count": min(64, max(12, team_cnt * 10)),
                    "k9_dogs_count": 2 if tier == "HEAVY_USAR" else 1,
                    "equipment_tier": tier,
                    "assigned_sector_id": sec_id,
                    "status": "EXTRACTION_UNDERWAY" if rank <= 4 else "SEARCH_ACTIVE",
                    "contact_callsign": f"ZEMİN-{rank:02d}",
                }
            )
        else:
            sq_names.append(f"Bölge Destek Timi #{rank}")

        sectors.append(
            {
                "sector_id": sec_id,
                "name": f"{reg_title} Sektör #{rank} ({modes[pos]} • H3 {hhex[:7]})",
                "coordinates": [round(float(lons[pos]), 6), round(float(lats[pos]), 6)],
                "collapsed_structures": coll_blds,
                "confirmed_acoustic_signals": signals,
                "rescued_alive_count": rescued,
                "hospitalized_injuries_count": injuries,
                "deceased_recovered_count": deceased,
                "drone_thermal_coverage_pct": 92.0 if rank <= 4 else 78.0,
                "active_squad_names": sq_names,
                "cranes_on_site": crane_cnt,
                "priority_level": "IMMEDIATE_LIFE_SAFETY" if rank <= 4 else "HIGH_PRIORITY",
            }
        )

    mag_val = float(ops_result.get("mag", 7.5))
    return {
        "operation_name": f"{reg_title} Mw {mag_val:.1f} INSARAG/AFAD USAR Operasyonu",
        "scenario_pga_g": round(float(mod_a.get("max_pga_g", 1.0)), 3),
        "executive_kpis": {
            "total_rescued_alive": sum(int(s["rescued_alive_count"]) for s in sectors),
            "total_hospitalized_injuries": sum(
                int(s["hospitalized_injuries_count"]) for s in sectors
            ),
            "confirmed_acoustic_pings_pending": sum(
                int(s["confirmed_acoustic_signals"]) for s in sectors
            ),
            "total_heavy_cranes_deployed": max(
                int(mod_d.get("total_required_cranes", 0)),
                sum(int(s["cranes_on_site"]) for s in sectors),
            ),
            "total_field_personnel": max(
                sum(int(sq["personnel_count"]) for sq in squads),
                int(mod_d.get("total_required_teams", 0)) * 10,
            ),
            "total_k9_search_dogs": sum(int(sq["k9_dogs_count"]) for sq in squads),
            "avg_drone_recon_coverage_pct": round(
                sum(float(s["drone_thermal_coverage_pct"]) for s in sectors)
                / max(1, len(sectors)),
                1,
            ),
        },
        "sectors": sectors,
        "squads": squads,
    }


def build_debris_panel_data(ops_result: dict[str, Any]) -> dict[str, Any]:
    """Adapt Modül A debris + H3 spatial breakdown to `DebrisLogisticsResponse` schema."""
    reg = str(ops_result["region"]).strip().lower()
    reg_title = "İstanbul" if reg == "istanbul" else reg.title()
    mod_a = ops_result["module_a"]
    aggs = ops_result.get("h3_aggregates") or {}

    total_vol = float(mod_a.get("debris_volume_m3", 0.0))
    total_tons = float(mod_a.get("debris_weight_ton", 0.0))

    # 30-day haul plan: 15 m3 truck * 6 trips/day = 90 m3/truck-day => 2700 m3/truck over 30 days
    total_trucks = max(4, math.ceil(total_vol / 2700.0))
    total_excavators = max(2, math.ceil(total_trucks / 5.0))
    total_loaders = max(2, math.ceil(total_excavators * 0.7))
    daily_diesel = total_trucks * 140 + total_excavators * 220 + total_loaders * 160

    if reg == "istanbul":
        facility_defs = [
            (
                "DSP-IST-01",
                "Kemerburgaz / Odayeri Hafriyat Döküm Sahası",
                45_000_000.0,
                "APPROVED_ASBESTOS_LINED",
            ),
            (
                "DSP-IST-02",
                "Çatalca / Subaşı Batı Bölge Depolama Alanı",
                32_000_000.0,
                "APPROVED_ASBESTOS_LINED",
            ),
            (
                "DSP-IST-03",
                "Şile / Kömürcüoda Anadolu Geri Kazanım Sahası",
                28_000_000.0,
                "CONTROLLED_SEPARATION",
            ),
            (
                "DSP-IST-04",
                "Tuzla / Tepeören Lojistik Moloz Aktarma Alanı",
                18_000_000.0,
                "CONTROLLED_SEPARATION",
            ),
        ]
    else:
        facility_defs = [
            (
                "DSP-ANT-01",
                "Kırıkhan Kuzey Lisanslı Enkaz Geri Kazanım Sahası",
                4_500_000.0,
                "APPROVED_ASBESTOS_LINED",
            ),
            (
                "DSP-ANT-02",
                "Serinyol Çevre Yolu Batı Depolama Tesisi",
                3_200_000.0,
                "APPROVED_ASBESTOS_LINED",
            ),
            (
                "DSP-ANT-03",
                "Altınözü Doğu Kuru Dere Hafriyat Sahası",
                2_600_000.0,
                "CONTROLLED_SEPARATION",
            ),
            (
                "DSP-ANT-04",
                "Narlıca Geçici Ayıklama & Beton Kırma Tesisi",
                1_900_000.0,
                "CONTROLLED_SEPARATION",
            ),
        ]

    cap_sum = sum(f[2] for f in facility_defs)
    disposal_facilities: list[dict[str, Any]] = []
    for fid, fname, max_cap, env_cls in facility_defs:
        alloc = round(total_vol * (max_cap / cap_sum), 1)
        occ_pct = round((alloc / max_cap) * 100.0, 2)
        disposal_facilities.append(
            {
                "site_id": fid,
                "name": fname,
                "max_capacity_m3": max_cap,
                "allocated_rubble_m3": alloc,
                "projected_occupancy_pct": occ_pct,
                "has_capacity_overflow": alloc > max_cap,
                "environmental_containment": env_cls,
            }
        )

    cells = aggs.get("cells") or []
    debris_vec = aggs.get("sum_debris_m3") or []
    order = sorted(range(len(cells)), key=lambda i: -float(debris_vec[i]))[:12]

    density_ton_per_m3 = total_tons / max(total_vol, 1.0)
    sector_plans: list[dict[str, Any]] = []
    for idx, pos in enumerate(order):
        hhex = h3.int_to_str(int(cells[pos]))
        sec_vol = float(debris_vec[pos])
        sec_tons = sec_vol * density_ton_per_m3
        site = disposal_facilities[idx % len(disposal_facilities)]
        haul_km = round(7.5 + (idx % 4) * 3.8, 1)
        cycle_min = round(28.0 + haul_km * 3.6)
        trips_day = max(3, min(10, round(540.0 / max(cycle_min, 20))))
        sec_trucks = max(2, math.ceil(sec_vol / (30.0 * 15.0 * trips_day)))
        sec_exc = max(1, math.ceil(sec_trucks / 5.0))
        sec_ldr = max(1, math.ceil(sec_exc * 0.7))
        sector_plans.append(
            {
                "sector_id": f"DEB-{idx + 1:02d}",
                "name": f"{reg_title} Moloz Sektörü #{idx + 1} (H3 {hhex[:7]})",
                "debris_volume_m3": round(sec_vol, 1),
                "debris_weight_tons": round(sec_tons, 1),
                "assigned_disposal_site": site["name"],
                "avg_haul_distance_km": haul_km,
                "roundtrip_cycle_min": int(cycle_min),
                "trips_per_truck_day": int(trips_day),
                "required_dump_trucks_30d": int(sec_trucks),
                "required_heavy_excavators": int(sec_exc),
                "required_wheel_loaders": int(sec_ldr),
                "daily_dust_suppression_water_m3": max(8, round(sec_vol / 12000.0)),
            }
        )

    return {
        "scenario_pga_g": round(float(mod_a.get("max_pga_g", 1.0)), 3),
        "total_debris_m3": round(total_vol, 1),
        "total_debris_tons": round(total_tons, 1),
        "fleet_totals_30d": {
            "dump_trucks_15m3": int(total_trucks),
            "heavy_excavators_30t": int(total_excavators),
            "wheel_loaders": int(total_loaders),
            "estimated_daily_diesel_liters": int(daily_diesel),
        },
        "sector_dispatch_plans": sector_plans,
        "disposal_facilities": disposal_facilities,
    }


def build_executive_panel_data(
    ops_result: dict[str, Any],
    scenario_name: str | None = None,
) -> dict[str, Any]:
    """Adapt Modül A-E full outputs to `ExecutiveReportData` JSON schema."""
    reg = str(ops_result["region"]).strip().lower()
    reg_title = "İstanbul" if reg == "istanbul" else reg.title()
    mag = float(ops_result.get("mag", 7.5))
    mod_a = ops_result["module_a"]
    mod_b = ops_result["module_b"]
    mod_d = ops_result["module_d"]
    mod_e = ops_result["module_e"]

    total_blds = int(mod_a.get("building_count", 0))
    ds = mod_a.get("expected_ds_counts") or [0.0, 0.0, 0.0, 0.0, 0.0]
    damage_dist = {
        "D0_None": round(float(ds[0])),
        "D1_Slight": round(float(ds[1])),
        "D2_Moderate": round(float(ds[2])),
        "D3_Extensive": round(float(ds[3])),
        "D4_Collapse": round(float(ds[4])),
    }
    coll_pct = round((float(ds[4]) / max(1, total_blds)) * 100.0, 2)
    fatalities = round(float(mod_a.get("fatalities_expected", 0.0)))
    sev2 = float(mod_a.get("sev2_casualties", 0.0))
    sev3 = float(mod_a.get("sev3_casualties", 0.0))
    sev_inj = round(sev2 + sev3)
    displaced = round(float(mod_a.get("displaced_persons", 0.0)))
    tents = max(1, math.ceil(displaced / 4.0)) if displaced > 0 else 0

    fcounts = mod_e.get("facility_status_counts") or {}
    g_cnt = int(fcounts.get("GREEN", 0))
    y_cnt = int(fcounts.get("YELLOW", 0))
    r_cnt = int(fcounts.get("RED", 0))

    sar_zones: list[dict[str, Any]] = []
    for idx, sec in enumerate((mod_d.get("top_sectors") or [])[:6], start=1):
        cid = int(sec["h3_res8"])
        hhex = h3.int_to_str(cid)
        coll_est = max(1, round(float(sec.get("trapped_persons_est", 0.0)) / 2.2))
        sar_zones.append(
            {
                "zone_id": f"SAR-ZONE-{idx:02d}",
                "name": f"{reg_title} Sektör #{idx} (H3 {hhex[:7]} • {sec['access_mode']})",
                "center": [round(float(sec["lon"]), 5), round(float(sec["lat"]), 5)],
                "urgency_level": "ACİL - SEVİYE 1 (KRİTİK)" if idx <= 2 else "YÜKSEK - SEVİYE 2",
                "collapsed_buildings": coll_est,
                "estimated_trapped": round(float(sec.get("trapped_persons_est", 0.0))),
                "heavy_machinery_required": int(sec.get("required_cranes", 1))
                + int(sec.get("required_heavy_teams", 1)),
                "recommended_action": (
                    "Hava/yaya timleri ve alternatif koridor ile acil tahkimat"
                    if sec.get("access_mode") == "AIR_OR_FOOT"
                    else (
                        f"{sec.get('required_heavy_teams', 1)} ağır ekip ve "
                        f"{sec.get('required_cranes', 1)} vinç sevki"
                    )
                ),
            }
        )

    loss_usd = float(mod_a.get("economic_loss_usd", 0.0))
    loss_try = float(mod_a.get("economic_loss_try", loss_usd * 34.5))
    fallback_km = float(mod_b.get("blocked_edge_count", 0)) * 0.085
    road_km = float(mod_b.get("blocked_length_km", fallback_km))

    return {
        "report_title": f"T.C. AFAD • {reg_title.upper()} BÜTÜNLEŞİK AFET HASAR VE MÜDAHALE RAPORU",
        "scenario_name": scenario_name or f"{reg_title} Senaryosu (Mw {mag:.1f})",
        "generation_timestamp": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "total_buildings_analyzed": total_blds,
        "damage_distribution": damage_dist,
        "collapse_rate_percent": coll_pct,
        "total_population_affected": displaced + fatalities + sev_inj,
        "estimated_fatalities": fatalities,
        "estimated_severe_injuries": sev_inj,
        "estimated_displaced_persons": displaced,
        "required_tents_containers": tents,
        "debris_volume_m3": round(float(mod_a.get("debris_volume_m3", 0.0))),
        "debris_weight_tons": round(float(mod_a.get("debris_weight_ton", 0.0))),
        "road_blockage_km": round(road_km, 2),
        "critical_facilities_summary": {
            "total": int(mod_e.get("facility_count", g_cnt + y_cnt + r_cnt)),
            "breakdown": {
                "operational": g_cnt,
                "warning": y_cnt,
                "critical": r_cnt,
            },
        },
        "sar_priority_zones": sar_zones,
        "direct_economic_loss_try": round(loss_try),
        "direct_economic_loss_usd": round(loss_usd),
    }
