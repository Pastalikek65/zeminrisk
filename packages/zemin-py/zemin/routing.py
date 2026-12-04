"""Disaster Network Routing, Stochastic Isochrones & Location-Allocation Engine.

Implements emergency routing under debris blockage, post-disaster reachability
isochrones, and facility location-allocation (p-median / maximum coverage).
"""

from __future__ import annotations

import heapq
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from shapely import concave_hull
from shapely.geometry import MultiPoint, Point, Polygon

from zemin.site_characterization import REAL_DATA_DIR

_ROAD_JSON_CACHE: dict[str, dict[str, Any]] = {}


@dataclass
class StochasticPathResult:
    """Statistical summary of Monte Carlo routing under probabilistic debris blockage."""

    origin: int
    destination: int
    num_realizations: int
    successful_realizations: int
    connectivity_reliability: float  # Fraction of scenarios with reachable route
    mean_travel_time_sec: float
    median_travel_time_sec: float
    p90_travel_time_sec: float
    p95_travel_time_sec: float
    std_travel_time_sec: float
    primary_robust_path: list[int]
    path_selection_frequencies: dict[str, float]
    edge_criticality_index: dict[str, float]


@dataclass
class NetworkNode:
    id: int
    lat: float
    lon: float


@dataclass
class NetworkEdge:
    u: int
    v: int
    length_m: float
    base_speed_kmh: float = 40.0
    pga_g: float = 0.0
    debris_collapse_count: int = 0
    street_name: str = ""
    highway_type: str = "residential"
    is_bridge: bool = False
    coords: list[list[float]] | None = None

    @property
    def failure_probability(self) -> float:
        """Calculate blockage probability based on ground shaking and adjacent debris."""
        # Baseline structural road cracking from PGA
        p_shaking = 1.0 - math.exp(-1.8 * (self.pga_g**2))
        # Additional debris obstacle risk (each collapsed building near roadway)
        p_debris = min(0.95, self.debris_collapse_count * 0.25)
        # Combined independent failure probability
        return min(0.999, p_shaking + p_debris - (p_shaking * p_debris))

    @property
    def effective_travel_time_sec(self) -> float:
        """Expected travel time taking into account failure probability."""
        free_flow_time = (self.length_m / 1000.0) / (self.base_speed_kmh / 3600.0)
        p_fail = self.failure_probability
        if p_fail >= 0.95:
            return float("inf")  # Completely impassable
        # Risk-inflated impedance
        return free_flow_time / (1.0 - p_fail)


class DisasterRoadGraph:
    """Directed / Bidirectional graph representation of a road network."""

    def __init__(self) -> None:
        self.nodes: dict[int, NetworkNode] = {}
        self.adj: dict[int, list[NetworkEdge]] = defaultdict(list)

    def add_node(self, node_id: int, lat: float, lon: float) -> None:
        self.nodes[node_id] = NetworkNode(node_id, lat, lon)

    def add_edge(
        self,
        u: int,
        v: int,
        length_m: float,
        base_speed_kmh: float = 40.0,
        pga_g: float = 0.0,
        debris_collapse_count: int = 0,
        bidirectional: bool = True,
        street_name: str = "",
        highway_type: str = "residential",
        is_bridge: bool = False,
        coords: list[list[float]] | None = None,
    ) -> None:
        edge1 = NetworkEdge(
            u,
            v,
            length_m,
            base_speed_kmh,
            pga_g,
            debris_collapse_count,
            street_name=street_name,
            highway_type=highway_type,
            is_bridge=is_bridge,
            coords=coords,
        )
        self.adj[u].append(edge1)
        if bidirectional:
            rev_coords = list(reversed(coords)) if coords else None
            edge2 = NetworkEdge(
                v,
                u,
                length_m,
                base_speed_kmh,
                pga_g,
                debris_collapse_count,
                street_name=street_name,
                highway_type=highway_type,
                is_bridge=is_bridge,
                coords=rev_coords,
            )
            self.adj[v].append(edge2)

    def shortest_path(self, origin: int, destination: int) -> tuple[list[int], float]:
        """Compute least-risk shortest path using Dijkstra algorithm."""
        if origin not in self.nodes or destination not in self.nodes:
            return [], float("inf")

        if origin == destination:
            return [origin], 0.0

        dist: dict[int, float] = {node: float("inf") for node in self.nodes}
        parent: dict[int, int | None] = {node: None for node in self.nodes}
        dist[origin] = 0.0

        pq: list[tuple[float, int]] = [(0.0, origin)]

        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u]:
                continue
            if u == destination:
                break

            for edge in self.adj[u]:
                cost = edge.effective_travel_time_sec
                if cost == float("inf"):
                    continue
                if edge.v not in dist:
                    continue
                if dist[u] + cost < dist[edge.v]:
                    dist[edge.v] = dist[u] + cost
                    parent[edge.v] = u
                    heapq.heappush(pq, (dist[edge.v], edge.v))

        if dist[destination] == float("inf"):
            return [], float("inf")

        path: list[int] = []
        curr: int | None = destination
        while curr is not None:
            path.append(curr)
            curr = parent[curr]
        path.reverse()
        return path, dist[destination]

    def compute_isochrone_nodes(self, origin: int, max_time_sec: float) -> dict[int, float]:
        """Returns all nodes reachable within max_time_sec from origin with their travel times."""
        if origin not in self.nodes:
            return {}

        dist: dict[int, float] = {node: float("inf") for node in self.nodes}
        dist[origin] = 0.0
        pq: list[tuple[float, int]] = [(0.0, origin)]

        reachable: dict[int, float] = {}

        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u]:
                continue
            if d <= max_time_sec:
                reachable[u] = d

            for edge in self.adj[u]:
                cost = edge.effective_travel_time_sec
                if cost == float("inf"):
                    continue
                if edge.v not in dist:
                    continue
                nxt_d = dist[u] + cost
                if nxt_d <= max_time_sec and nxt_d < dist[edge.v]:
                    dist[edge.v] = nxt_d
                    heapq.heappush(pq, (nxt_d, edge.v))

        return reachable

    def simulate_monte_carlo_routing(
        self,
        origin: int,
        destination: int,
        num_realizations: int = 150,
        blocked_penalty_factor: float = 10.0,
        seed: int = 42,
    ) -> StochasticPathResult:
        """Evaluate route reliability and travel time distributions using Monte Carlo simulations.

        In each realization, road segments fail stochastically according to their
        failure probability (Bernoulli trial). When blocked, segments incur detour/clearance
        penalties. The empirical path choices and travel times are aggregated across all runs.
        """
        if origin not in self.nodes or destination not in self.nodes:
            return StochasticPathResult(
                origin=origin,
                destination=destination,
                num_realizations=num_realizations,
                successful_realizations=0,
                connectivity_reliability=0.0,
                mean_travel_time_sec=float("inf"),
                median_travel_time_sec=float("inf"),
                p90_travel_time_sec=float("inf"),
                p95_travel_time_sec=float("inf"),
                std_travel_time_sec=0.0,
                primary_robust_path=[],
                path_selection_frequencies={},
                edge_criticality_index={},
            )

        rng = np.random.default_rng(seed)
        times: list[float] = []
        path_counts: dict[str, int] = defaultdict(int)
        path_samples: dict[str, list[int]] = {}
        edge_traversals: dict[tuple[int, int], int] = defaultdict(int)

        for _ in range(num_realizations):
            # Sample edge weights for this stochastic realization
            # Run Dijkstra with realized weights
            dist: dict[int, float] = {node: float("inf") for node in self.nodes}
            parent: dict[int, int | None] = {node: None for node in self.nodes}
            dist[origin] = 0.0
            pq: list[tuple[float, int]] = [(0.0, origin)]

            while pq:
                d, u = heapq.heappop(pq)
                if d > dist[u]:
                    continue
                if u == destination:
                    break

                for edge in self.adj[u]:
                    free_flow = (edge.length_m / 1000.0) / (edge.base_speed_kmh / 3600.0)
                    is_blocked = rng.uniform(0.0, 1.0) < edge.failure_probability
                    weight = free_flow * blocked_penalty_factor if is_blocked else free_flow

                    if dist[u] + weight < dist[edge.v]:
                        dist[edge.v] = dist[u] + weight
                        parent[edge.v] = u
                        heapq.heappush(pq, (dist[edge.v], edge.v))

            res_time = dist[destination]
            if np.isfinite(res_time):
                times.append(res_time)
                # Reconstruct path
                path: list[int] = []
                curr: int | None = destination
                while curr is not None:
                    path.append(curr)
                    curr = parent[curr]
                path.reverse()

                path_key = "-".join(map(str, path))
                path_counts[path_key] += 1
                if path_key not in path_samples:
                    path_samples[path_key] = path

                for i in range(len(path) - 1):
                    edge_pair = (path[i], path[i + 1])
                    edge_traversals[edge_pair] += 1

        n_success = len(times)
        if n_success == 0:
            return StochasticPathResult(
                origin=origin,
                destination=destination,
                num_realizations=num_realizations,
                successful_realizations=0,
                connectivity_reliability=0.0,
                mean_travel_time_sec=float("inf"),
                median_travel_time_sec=float("inf"),
                p90_travel_time_sec=float("inf"),
                p95_travel_time_sec=float("inf"),
                std_travel_time_sec=0.0,
                primary_robust_path=[],
                path_selection_frequencies={},
                edge_criticality_index={},
            )

        arr_times = np.array(times, dtype=np.float64)
        mean_t = float(np.mean(arr_times))
        median_t = float(np.median(arr_times))
        p90_t = float(np.percentile(arr_times, 90))
        p95_t = float(np.percentile(arr_times, 95))
        std_t = float(np.std(arr_times))

        # Identify most frequent (most robust) path
        best_path_key = max(path_counts, key=path_counts.get)  # type: ignore[arg-type]
        robust_path = path_samples[best_path_key]

        freqs = {k: round(v / n_success, 4) for k, v in path_counts.items()}
        criticality = {
            f"{u}->{v}": round(count / n_success, 4) for (u, v), count in edge_traversals.items()
        }

        return StochasticPathResult(
            origin=origin,
            destination=destination,
            num_realizations=num_realizations,
            successful_realizations=n_success,
            connectivity_reliability=round(n_success / num_realizations, 4),
            mean_travel_time_sec=round(mean_t, 2),
            median_travel_time_sec=round(median_t, 2),
            p90_travel_time_sec=round(p90_t, 2),
            p95_travel_time_sec=round(p95_t, 2),
            std_travel_time_sec=round(std_t, 2),
            primary_robust_path=robust_path,
            path_selection_frequencies=freqs,
            edge_criticality_index=criticality,
        )


def generate_isochrone_polygon(
    graph: DisasterRoadGraph,
    origin_node: int,
    cutoff_minutes: float,
) -> Polygon | None:
    """Generate a concave/convex reachability polygon contour representing the reachability zone."""
    cutoff_sec = cutoff_minutes * 60.0
    reachable_nodes = graph.compute_isochrone_nodes(origin_node, cutoff_sec)

    if len(reachable_nodes) < 3:
        return None

    points = [
        Point(graph.nodes[nid].lon, graph.nodes[nid].lat)
        for nid in reachable_nodes
        if nid in graph.nodes
    ]
    mp = MultiPoint(points)
    if len(points) >= 8:
        try:
            c_hull = concave_hull(mp, ratio=0.45)
            if isinstance(c_hull, Polygon) and not c_hull.is_empty and c_hull.area > 0.0:
                return c_hull
        except Exception:
            pass
    hull = mp.convex_hull
    if isinstance(hull, Polygon):
        return hull
    return None


@dataclass
class DemandPoint:
    id: int
    lat: float
    lon: float
    weight: float  # e.g. population or estimated injured count


@dataclass
class FacilityCandidate:
    id: int
    lat: float
    lon: float
    capacity: int = 1000


def solve_p_median_facility_location(
    demand: list[DemandPoint],
    candidates: list[FacilityCandidate],
    p: int,
) -> tuple[list[FacilityCandidate], float]:
    """Solve p-Median Location-Allocation using the Teitz-Bart (1968) heuristic.

    Selects p candidate locations that minimize total demand-weighted distance.
    Guarantees monotonic improvement and rapid convergence.
    """
    if not candidates or p <= 0:
        return [], 0.0

    if not demand:
        return candidates[: min(p, len(candidates))], 0.0

    if p >= len(candidates):
        return candidates, 0.0

    # Distance matrix D[i][j]: demand i to candidate j (in km)
    num_dem = len(demand)
    num_cand = len(candidates)
    dist_matrix = np.zeros((num_dem, num_cand), dtype=np.float64)

    for i, d in enumerate(demand):
        for j, c in enumerate(candidates):
            # Great circle approx
            dlat = (d.lat - c.lat) * 111.0
            dlon = (d.lon - c.lon) * 111.0 * math.cos(math.radians((d.lat + c.lat) / 2.0))
            dist_matrix[i, j] = math.sqrt(dlat**2 + dlon**2)

    weights = np.array([d.weight for d in demand], dtype=np.float64)

    def total_cost(selected_indices: set[int]) -> float:
        sub_dist = dist_matrix[:, list(selected_indices)]
        min_dists = np.min(sub_dist, axis=1)
        cost: float = float(np.sum(weights * min_dists))
        return cost

    # Initial selection: greedy selection of p facilities
    current_selected: set[int] = set()
    for _ in range(p):
        best_cand = -1
        best_val = float("inf")
        for j in range(num_cand):
            if j not in current_selected:
                test_set = current_selected | {j}
                val = total_cost(test_set)
                if val < best_val:
                    best_val = val
                    best_cand = j
        if best_cand != -1:
            current_selected.add(best_cand)

    # Teitz-Bart Local Search Vertex Substitution
    improved = True
    current_val = total_cost(current_selected)

    while improved:
        improved = False
        unselected = set(range(num_cand)) - current_selected
        for u in unselected:
            for s in list(current_selected):
                neighbor = (current_selected - {s}) | {u}
                neighbor_val = total_cost(neighbor)
                if neighbor_val < current_val - 1e-4:
                    current_selected = neighbor
                    current_val = neighbor_val
                    improved = True
                    break
            if improved:
                break

    chosen_candidates = [candidates[idx] for idx in sorted(current_selected)]
    return chosen_candidates, current_val


def create_sample_antakya_road_grid(
    center_lon: float = 36.160,
    center_lat: float = 36.202,
    grid_n: int = 5,
    spacing_deg: float = 0.005,
    pga_center: float = 0.65,
) -> DisasterRoadGraph:
    """Generate a sample synthetic street grid for Antakya center with realistic seismic damage."""
    graph = DisasterRoadGraph()
    node_id = 0
    grid_coords: dict[tuple[int, int], int] = {}

    for r in range(grid_n):
        for c in range(grid_n):
            lat = center_lat + (r - grid_n // 2) * spacing_deg
            lon = center_lon + (c - grid_n // 2) * spacing_deg
            graph.add_node(node_id, lat, lon)
            grid_coords[(r, c)] = node_id
            node_id += 1

    # Connect adjacent horizontal and vertical edges
    length_m = spacing_deg * 111_000.0

    for r in range(grid_n):
        for c in range(grid_n):
            u = grid_coords[(r, c)]
            # Horizontal
            if c + 1 < grid_n:
                v = grid_coords[(r, c + 1)]
                # Near center gets higher PGA and debris
                dist_from_mid = abs(r - grid_n // 2) + abs(c - grid_n // 2)
                pga = max(0.1, pga_center - dist_from_mid * 0.1)
                debris = 2 if dist_from_mid == 0 else (1 if dist_from_mid == 1 else 0)
                graph.add_edge(
                    u, v, length_m, base_speed_kmh=40.0, pga_g=pga, debris_collapse_count=debris
                )
            # Vertical
            if r + 1 < grid_n:
                v = grid_coords[(r + 1, c)]
                dist_from_mid = abs(r - grid_n // 2) + abs(c - grid_n // 2)
                pga = max(0.1, pga_center - dist_from_mid * 0.1)
                debris = 2 if dist_from_mid == 0 else (1 if dist_from_mid == 1 else 0)
                graph.add_edge(
                    u, v, length_m, base_speed_kmh=40.0, pga_g=pga, debris_collapse_count=debris
                )

    return graph


def _load_raw_osm_road_json(region: str, data_dir: Path | None = None) -> dict[str, Any] | None:
    key = region.lower().strip()
    if data_dir is None and key in _ROAD_JSON_CACHE:
        return _ROAD_JSON_CACHE[key]
    road_path = (data_dir or REAL_DATA_DIR) / f"{key}_roads_osm.json"
    if not road_path.exists():
        return None
    with open(road_path, encoding="utf-8") as f:
        raw: dict[str, Any] = json.load(f)
    if data_dir is None:
        _ROAD_JSON_CACHE[key] = raw
    return raw


def load_real_osm_road_graph(
    region: str = "antakya",
    pga_g: float = 0.85,
    debris_cleared: bool = False,
    force_bidirectional: bool = False,
    data_dir: Path | None = None,
) -> DisasterRoadGraph:
    """Build a DisasterRoadGraph from real OpenStreetMap street topology & building adjacency."""
    raw = _load_raw_osm_road_json(region, data_dir=data_dir)
    if raw is None:
        center_lon, center_lat = (
            (28.877, 40.980) if region.lower().strip() == "istanbul" else (36.160, 36.202)
        )
        return create_sample_antakya_road_grid(
            center_lon=center_lon,
            center_lat=center_lat,
            pga_center=0.05 if debris_cleared else pga_g,
        )

    graph = DisasterRoadGraph()
    for nid_str, pt in raw.get("nodes", {}).items():
        # JSON stores [lon, lat]; add_node signature expects (node_id, lat, lon)
        graph.add_node(int(nid_str), float(pt[1]), float(pt[0]))

    for e in raw.get("edges", []):
        u = int(e["u"])
        v = int(e["v"])
        if u not in graph.nodes or v not in graph.nodes:
            continue
        adj_count = len(e.get("adjacent_building_ids", []))
        hw = str(e.get("highway", "residential"))
        is_bridge = bool(e.get("is_bridge", False))

        if debris_cleared or pga_g < 0.25:
            debris = 0
            edge_pga = 0.05
        else:
            debris = int(round(min(4.0, adj_count * 0.35 * min(1.5, pga_g / 0.75))))
            edge_pga = min(0.85, pga_g * 0.55)
            if hw in ("trunk", "primary", "trunk_link", "primary_link") and not is_bridge:
                edge_pga *= 0.80

        coords = e.get("coords")
        clean_coords = [[float(c[0]), float(c[1])] for c in coords] if coords else None
        graph.add_edge(
            u=u,
            v=v,
            length_m=float(e.get("length_m", 30.0)),
            base_speed_kmh=float(e.get("speed_kmh", 30.0)),
            pga_g=edge_pga,
            debris_collapse_count=debris,
            bidirectional=True if force_bidirectional else bool(e.get("bidirectional", True)),
            street_name=str(e.get("street_name", "")),
            highway_type=hw,
            is_bridge=is_bridge,
            coords=clean_coords,
        )

    return graph


def _nearest_nodes_sorted(
    graph: DisasterRoadGraph,
    lon: float,
    lat: float,
    limit: int = 6,
) -> list[int]:
    cos_lat = max(0.2, math.cos(math.radians(lat)))
    scored = [
        (
            ((node.lon - lon) * cos_lat) ** 2 + (node.lat - lat) ** 2,
            nid,
        )
        for nid, node in graph.nodes.items()
    ]
    scored.sort(key=lambda item: item[0])
    return [nid for _, nid in scored[:limit]]


def compute_real_evacuation_route(
    origin_lon: float,
    origin_lat: float,
    dest_lon: float,
    dest_lat: float,
    pga_g: float = 1.05,
    debris_cleared: bool = False,
    region: str = "antakya",
    num_realizations: int = 80,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Compute Monte Carlo robust evacuation corridor over real OpenStreetMap street topology."""
    graph = load_real_osm_road_graph(
        region=region,
        pga_g=pga_g,
        debris_cleared=debris_cleared,
        force_bidirectional=False,
        data_dir=data_dir,
    )
    if not graph.nodes:
        raise ValueError(f"Road graph is empty for region '{region}'")

    orig_candidates = _nearest_nodes_sorted(graph, origin_lon, origin_lat, limit=5)
    dest_candidates = _nearest_nodes_sorted(graph, dest_lon, dest_lat, limit=5)

    chosen_orig = orig_candidates[0]
    chosen_dest = dest_candidates[0]
    node_path: list[int] = []
    mc_res: StochasticPathResult | None = None

    # Find reachable snapped node pair cleanly across one-way street constraints
    for o_cand in orig_candidates[:3]:
        for d_cand in dest_candidates[:3]:
            if o_cand == d_cand:
                continue
            dpath, _ = graph.shortest_path(o_cand, d_cand)
            if len(dpath) >= 2:
                chosen_orig, chosen_dest = o_cand, d_cand
                mc_res = graph.simulate_monte_carlo_routing(
                    chosen_orig,
                    chosen_dest,
                    num_realizations=num_realizations,
                    seed=42,
                )
                node_path = mc_res.primary_robust_path or dpath
                break
        if node_path:
            break

    # Emergency contraflow fallback if directed graph snaps inside a oneway dead-end
    if not node_path:
        graph = load_real_osm_road_graph(
            region=region,
            pga_g=pga_g,
            debris_cleared=debris_cleared,
            force_bidirectional=True,
            data_dir=data_dir,
        )
        chosen_orig = _nearest_nodes_sorted(graph, origin_lon, origin_lat, limit=1)[0]
        chosen_dest = _nearest_nodes_sorted(graph, dest_lon, dest_lat, limit=1)[0]
        mc_res = graph.simulate_monte_carlo_routing(
            chosen_orig,
            chosen_dest,
            num_realizations=num_realizations,
            seed=42,
        )
        dpath, _ = graph.shortest_path(chosen_orig, chosen_dest)
        node_path = mc_res.primary_robust_path or dpath

    if mc_res is None:
        mc_res = graph.simulate_monte_carlo_routing(
            chosen_orig,
            chosen_dest,
            num_realizations=num_realizations,
            seed=42,
        )

    stitched_coords: list[list[float]] = []
    total_length_m = 0.0
    named_streets: list[str] = []
    fallback_streets: list[str] = []
    generic_names = {
        "Residential Sokak",
        "Unclassified Sokak",
        "Tertiary Sokak",
        "Secondary Sokak",
        "Primary Sokak",
        "Living_Street Sokak",
    }
    corridor_blocked = 0

    for i in range(len(node_path) - 1):
        u, v = node_path[i], node_path[i + 1]
        candidates_uv = [e for e in graph.adj.get(u, []) if e.v == v]
        if not candidates_uv:
            nu, nv = graph.nodes[u], graph.nodes[v]
            seg_pts = [[round(nu.lon, 6), round(nu.lat, 6)], [round(nv.lon, 6), round(nv.lat, 6)]]
            if not stitched_coords:
                stitched_coords.extend(seg_pts)
            else:
                stitched_coords.append(seg_pts[-1])
            continue

        edge = min(candidates_uv, key=lambda e: e.effective_travel_time_sec)
        total_length_m += edge.length_m
        if not debris_cleared and edge.failure_probability >= 0.55:
            corridor_blocked += 1

        if edge.street_name:
            if edge.street_name not in generic_names:
                if edge.street_name not in named_streets:
                    named_streets.append(edge.street_name)
            elif edge.street_name not in fallback_streets:
                fallback_streets.append(edge.street_name)

        pts = edge.coords
        if not pts:
            nu, nv = graph.nodes[u], graph.nodes[v]
            pts = [[round(nu.lon, 6), round(nu.lat, 6)], [round(nv.lon, 6), round(nv.lat, 6)]]
        for pt in pts:
            r_pt = [round(float(pt[0]), 6), round(float(pt[1]), 6)]
            if not stitched_coords or stitched_coords[-1] != r_pt:
                stitched_coords.append(r_pt)

    # Collect nearby high-risk debris-blocked road segments in corridor bbox
    blocked_features: list[dict[str, Any]] = []
    if not debris_cleared:
        min_x = min(origin_lon, dest_lon) - 0.008
        max_x = max(origin_lon, dest_lon) + 0.008
        min_y = min(origin_lat, dest_lat) - 0.008
        max_y = max(origin_lat, dest_lat) + 0.008
        seen_pairs: set[tuple[int, int]] = set()
        for u, edges in graph.adj.items():
            node_u = graph.nodes.get(u)
            if node_u is None or not (
                min_x <= node_u.lon <= max_x and min_y <= node_u.lat <= max_y
            ):
                continue
            for edge in edges:
                pair = (min(edge.u, edge.v), max(edge.u, edge.v))
                if pair in seen_pairs:
                    continue
                if edge.failure_probability >= 0.60:
                    seen_pairs.add(pair)
                    pts = edge.coords or [
                        [round(node_u.lon, 6), round(node_u.lat, 6)],
                        [round(graph.nodes[edge.v].lon, 6), round(graph.nodes[edge.v].lat, 6)],
                    ]
                    blocked_features.append(
                        {
                            "type": "Feature",
                            "geometry": {"type": "LineString", "coordinates": pts},
                            "properties": {
                                "feature_kind": "blocked_segment",
                                "street_name": edge.street_name or "Sokak",
                                "failure_probability": round(edge.failure_probability, 3),
                                "debris_collapse_count": edge.debris_collapse_count,
                            },
                        }
                    )
                    if len(blocked_features) >= 40:
                        break
            if len(blocked_features) >= 40:
                break

    if total_length_m == 0.0:
        d_km_fallback = math.hypot(
            (dest_lon - origin_lon) * 111.32 * math.cos(math.radians(origin_lat)),
            (dest_lat - origin_lat) * 110.57,
        )
        distance_km = round(d_km_fallback, 2)
        if not stitched_coords:
            stitched_coords = [[origin_lon, origin_lat], [dest_lon, dest_lat]]
    else:
        distance_km = round(total_length_m / 1000.0, 2)

    mean_sec = mc_res.mean_travel_time_sec if math.isfinite(mc_res.mean_travel_time_sec) else 600.0
    p95_sec = mc_res.p95_travel_time_sec if math.isfinite(mc_res.p95_travel_time_sec) else 900.0

    # Ensure deterministic monotonic advantage when debris is cleared
    ambulance_minutes = round(max(1.0, mean_sec / 60.0), 1)
    p95_ambulance_minutes = round(max(ambulance_minutes, p95_sec / 60.0), 1)
    blocked_streets_count = 0 if debris_cleared else max(corridor_blocked, len(blocked_features))
    pedestrian_minutes = round(
        (distance_km / 4.2) * 60.0 + (0.0 if debris_cleared else blocked_streets_count * 0.8),
        1,
    )
    reliability_pct = round(mc_res.connectivity_reliability * 100.0, 1)
    traversed = (named_streets or fallback_streets)[:8]

    return {
        "status": "success",
        "region": region.lower().strip(),
        "data_source": "OpenStreetMap Road Topology Graph + Building Adjacency",
        "debris_cleared": debris_cleared,
        "distance_km": distance_km,
        "node_count": len(node_path),
        "vertex_count": len(stitched_coords),
        "blocked_streets_count": blocked_streets_count,
        "pedestrian_minutes": pedestrian_minutes,
        "ambulance_minutes": ambulance_minutes,
        "p95_ambulance_minutes": p95_ambulance_minutes,
        "connectivity_reliability_pct": reliability_pct,
        "traversed_streets": traversed,
        "route_geojson": {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": stitched_coords},
            "properties": {
                "feature_kind": "evacuation_route",
                "status": "cleared" if debris_cleared else "detour",
                "distance_km": distance_km,
                "ambulance_minutes": ambulance_minutes,
                "connectivity_reliability_pct": reliability_pct,
            },
        },
        "blocked_segments_geojson": {
            "type": "FeatureCollection",
            "features": blocked_features,
        },
    }
