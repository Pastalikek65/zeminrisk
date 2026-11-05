"""Disaster Network Routing, Stochastic Isochrones & Location-Allocation Engine.

Implements emergency routing under debris blockage, post-disaster reachability
isochrones, and facility location-allocation (p-median / maximum coverage).
"""

import heapq
import math
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from shapely.geometry import MultiPoint, Point, Polygon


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
    ) -> None:
        edge1 = NetworkEdge(u, v, length_m, base_speed_kmh, pga_g, debris_collapse_count)
        self.adj[u].append(edge1)
        if bidirectional:
            edge2 = NetworkEdge(v, u, length_m, base_speed_kmh, pga_g, debris_collapse_count)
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
            f"{u}->{v}": round(count / n_success, 4)
            for (u, v), count in edge_traversals.items()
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
    """Generate a convex hull polygon contour representing the reachability zone."""
    cutoff_sec = cutoff_minutes * 60.0
    reachable_nodes = graph.compute_isochrone_nodes(origin_node, cutoff_sec)

    if len(reachable_nodes) < 3:
        return None

    points = [
        Point(graph.nodes[nid].lon, graph.nodes[nid].lat)
        for nid in reachable_nodes
        if nid in graph.nodes
    ]
    hull = MultiPoint(points).convex_hull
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
