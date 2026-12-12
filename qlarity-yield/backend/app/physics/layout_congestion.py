"""layout_congestion.py — Deterministic 2D VLSI macro block density & routing congestion model.

Models a 2D chip macro block partitioned into a configurable tile grid (default 4x4 = 16 tiles)
for physical-design placement density analysis (Challenge 1) and RUDY/edge-track routing
congestion prediction + delay export (Challenge 2).

All designs in this module are deterministic, seeded, synthetic physical-design benchmarks
intended for hardware-feasible QAOA prototyping (6-10 qubits) alongside exact/greedy baselines.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
import math
import random


EdgeKey = Tuple[Tuple[int, int], Tuple[int, int]]


def canonical_edge(u: Tuple[int, int], v: Tuple[int, int]) -> EdgeKey:
    """Return an undirected tile-adjacency edge in canonical row-major order."""
    return (u, v) if u <= v else (v, u)


def manhattan_path_edges(waypoints: Sequence[Tuple[int, int]]) -> List[EdgeKey]:
    """Expand orthogonal tile waypoints into a contiguous list of canonical grid edges."""
    edges: List[EdgeKey] = []
    for a, b in zip(waypoints[:-1], waypoints[1:]):
        r, c = a
        tr, tc = b
        while r != tr:
            nr = r + (1 if tr > r else -1)
            edges.append(canonical_edge((r, c), (nr, c)))
            r = nr
        while c != tc:
            nc = c + (1 if tc > c else -1)
            edges.append(canonical_edge((r, c), (r, nc)))
            c = nc
    return edges


@dataclass
class MovableCell:
    cell_id: str
    area_um2: float
    tile_row: int
    tile_col: int
    x_um: float
    y_um: float
    candidate_tile_row: int
    candidate_tile_col: int
    move_wl_penalty_um: float
    net_ids: List[str] = field(default_factory=list)


@dataclass
class Tile:
    tile_id: str
    row: int
    col: int
    x_um: float
    y_um: float
    width_um: float
    height_um: float
    a_max_um2: float
    fixed_area_um2: float
    movable_area_um2: float = 0.0
    total_cell_area_um2: float = 0.0
    utilization: float = 0.0
    density_overflow: float = 0.0
    movable_cell_count: int = 0
    local_edge_overflow: float = 0.0
    congestion_delay_multiplier: float = 1.0


@dataclass
class RoutingEdge:
    edge_id: str
    orientation: str  # "horizontal" (crosses vertical tile boundary) or "vertical"
    u: Tuple[int, int]
    v: Tuple[int, int]
    capacity_tracks: float
    fixed_demand_tracks: float
    signal_demand_tracks: float = 0.0
    total_demand_tracks: float = 0.0
    congestion_ratio: float = 0.0
    overflow_tracks: float = 0.0


@dataclass
class SignalNet:
    net_id: str
    source: Tuple[int, int]
    sink: Tuple[int, int]
    fanout: int
    track_weight: float
    route0_edges: List[EdgeKey]
    route1_edges: List[EdgeKey]
    route0_wl_um: float
    route1_wl_um: float
    detour_cost_um: float
    selected_route: int = 0
    active_overflow_tracks: float = 0.0
    congestion_delay_multiplier: float = 1.0


@dataclass
class LayoutBlock:
    preset_id: str
    name: str
    description: str
    rows: int
    cols: int
    core_width_um: float
    core_height_um: float
    tile_width_um: float
    tile_height_um: float
    a_max_um2: float
    target_util: float
    beta_delay: float
    seed: int
    tiles: Dict[Tuple[int, int], Tile]
    cells: List[MovableCell]
    edges: Dict[EdgeKey, RoutingEdge]
    nets: List[SignalNet]


PRESET_SPECS: Dict[str, Dict[str, object]] = {
    "center_hotspot": {
        "preset_id": "center_hotspot",
        "name": "Center Hotspot Macro",
        "description": (
            "Synthetic 400x400 um 4x4 macro block with overloaded central tiles "
            "(86-94% utilization) and crossing signal nets creating severe inner routing overflow."
        ),
        "default_target_util": 0.72,
        "rows": 4,
        "cols": 4,
        "core_width_um": 400.0,
        "core_height_um": 400.0,
    },
    "bus_chokepoint": {
        "preset_id": "bus_chokepoint",
        "name": "Bus Chokepoint Corridor",
        "description": (
            "Synthetic 400x400 um 4x4 macro block with a dense spine corridor, "
            "localized macro-adjacent cell clustering (>84% utilization), and multi-bit bus overflow."
        ),
        "default_target_util": 0.72,
        "rows": 4,
        "cols": 4,
        "core_width_um": 400.0,
        "core_height_um": 400.0,
    },
    "nominal_block": {
        "preset_id": "nominal_block",
        "name": "Nominal Balanced Block",
        "description": (
            "Synthetic 400x400 um 4x4 balanced block (~55-68% utilization, low baseline "
            "congestion) useful for testing stricter target density constraints."
        ),
        "default_target_util": 0.72,
        "rows": 4,
        "cols": 4,
        "core_width_um": 400.0,
        "core_height_um": 400.0,
    },
}


def get_presets() -> List[Dict[str, object]]:
    """Return metadata for all supported physical-design presets."""
    return [dict(spec) for spec in PRESET_SPECS.values()]


def _adjacent_tiles(r: int, c: int, rows: int, cols: int) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        nr, nc = r + dr, c + dc
        if 0 <= nr < rows and 0 <= nc < cols:
            out.append((nr, nc))
    return out


def _build_l_and_z_routes(
    src: Tuple[int, int],
    dst: Tuple[int, int],
    rows: int,
    cols: int,
    prefer_outer_row: Optional[int] = None,
    prefer_outer_col: Optional[int] = None,
) -> Tuple[List[EdgeKey], List[EdgeKey]]:
    """Build Route 0 (shortest L-route through interior) and Route 1 (Z-detour avoiding center)."""
    sr, sc = src
    dr, dc = dst
    # Route 0: shortest L-route bending through the inner core when possible
    mid_inner = (sr, dc) if (abs(sr - 1.5) + abs(dc - 1.5)) <= (abs(dr - 1.5) + abs(sc - 1.5)) else (dr, sc)
    route0 = manhattan_path_edges([src, mid_inner, dst])

    # Route 1: Z-detour via a preferred outer row or column
    if prefer_outer_row is not None and 0 <= prefer_outer_row < rows:
        waypoints = [src, (prefer_outer_row, sc), (prefer_outer_row, dc), dst]
    elif prefer_outer_col is not None and 0 <= prefer_outer_col < cols:
        waypoints = [src, (sr, prefer_outer_col), (dr, prefer_outer_col), dst]
    else:
        detour_r = 0 if sr + dr <= 2 else rows - 1
        waypoints = [src, (detour_r, sc), (detour_r, dc), dst]
    # Remove consecutive duplicate waypoints
    clean_wp: List[Tuple[int, int]] = []
    for wp in waypoints:
        if not clean_wp or clean_wp[-1] != wp:
            clean_wp.append(wp)
    route1 = manhattan_path_edges(clean_wp)
    if route1 == route0:
        # Fallback opposite L-bend if detour collapsed to same path
        alt_mid = (dr, sc) if mid_inner == (sr, dc) else (sr, dc)
        route1 = manhattan_path_edges([src, alt_mid, dst])
    return route0, route1


def build_layout_scenario(
    preset_id: str = "center_hotspot",
    target_util: float = 0.72,
    seed: int = 42,
    beta_delay: float = 0.18,
) -> LayoutBlock:
    """Construct a deterministic 4x4 physical design block for the requested preset."""
    if preset_id not in PRESET_SPECS:
        raise ValueError(f"Unknown preset_id {preset_id!r}. Available: {list(PRESET_SPECS)}")

    spec = PRESET_SPECS[preset_id]
    rows = int(spec["rows"])
    cols = int(spec["cols"])
    core_w = float(spec["core_width_um"])
    core_h = float(spec["core_height_um"])
    tile_w = core_w / cols
    tile_h = core_h / rows
    a_max = tile_w * tile_h  # 10,000 um^2 per tile
    rng = random.Random(seed)

    # 1. Fixed baseline cell/macro utilization per tile
    if preset_id == "center_hotspot":
        fixed_util_grid = [
            [0.34, 0.40, 0.42, 0.36],
            [0.41, 0.56, 0.58, 0.43],
            [0.42, 0.59, 0.55, 0.40],
            [0.35, 0.41, 0.39, 0.33],
        ]
        movable_counts = [
            [1, 1, 1, 1],
            [1, 4, 4, 1],
            [1, 4, 4, 1],
            [1, 1, 1, 1],
        ]
        edge_cap_inner = 12.0
        edge_cap_outer = 18.0
    elif preset_id == "bus_chokepoint":
        fixed_util_grid = [
            [0.38, 0.52, 0.54, 0.36],
            [0.39, 0.57, 0.56, 0.38],
            [0.37, 0.55, 0.58, 0.39],
            [0.35, 0.49, 0.50, 0.34],
        ]
        movable_counts = [
            [1, 3, 3, 1],
            [1, 4, 4, 1],
            [1, 4, 4, 1],
            [1, 2, 2, 1],
        ]
        edge_cap_inner = 11.0
        edge_cap_outer = 18.0
    else:  # nominal_block
        fixed_util_grid = [
            [0.36, 0.42, 0.41, 0.35],
            [0.40, 0.48, 0.47, 0.41],
            [0.41, 0.47, 0.49, 0.40],
            [0.35, 0.40, 0.41, 0.34],
        ]
        movable_counts = [
            [1, 1, 1, 1],
            [1, 2, 2, 1],
            [1, 2, 2, 1],
            [1, 1, 1, 1],
        ]
        edge_cap_inner = 16.0
        edge_cap_outer = 18.0

    tiles: Dict[Tuple[int, int], Tile] = {}
    for r in range(rows):
        for c in range(cols):
            jitter = rng.uniform(-0.015, 0.015)
            fixed_area = max(0.20, min(0.68, fixed_util_grid[r][c] + jitter)) * a_max
            tiles[(r, c)] = Tile(
                tile_id=f"T_{r}_{c}",
                row=r,
                col=c,
                x_um=c * tile_w,
                y_um=r * tile_h,
                width_um=tile_w,
                height_um=tile_h,
                a_max_um2=a_max,
                fixed_area_um2=round(fixed_area, 2),
            )

    # 2. Populate movable standard cells
    cells: List[MovableCell] = []
    cell_idx = 0
    for r in range(rows):
        for c in range(cols):
            n_cells = movable_counts[r][c]
            is_hotspot = (1 <= r <= 2 and 1 <= c <= 2) if preset_id != "bus_chokepoint" else (1 <= c <= 2)
            for m in range(n_cells):
                base_area = rng.uniform(760.0, 960.0) if is_hotspot else rng.uniform(480.0, 660.0)
                if preset_id == "nominal_block":
                    base_area = rng.uniform(550.0, 780.0)
                cell_idx += 1
                cx = (c + 0.25 + 0.5 * ((m % 2) + rng.uniform(0.0, 0.2))) * tile_w
                cy = (r + 0.25 + 0.5 * (((m // 2) % 2) + rng.uniform(0.0, 0.2))) * tile_h
                cells.append(
                    MovableCell(
                        cell_id=f"C{cell_idx:03d}",
                        area_um2=round(base_area, 2),
                        tile_row=r,
                        tile_col=c,
                        x_um=round(min(core_w - 2.0, cx), 2),
                        y_um=round(min(core_h - 2.0, cy), 2),
                        candidate_tile_row=r,
                        candidate_tile_col=c,
                        move_wl_penalty_um=0.0,
                    )
                )

    # Compute initial tile area before choosing lowest-density neighbors
    for c_obj in cells:
        t = tiles[(c_obj.tile_row, c_obj.tile_col)]
        t.movable_area_um2 += c_obj.area_um2
        t.movable_cell_count += 1
    for t in tiles.values():
        t.total_cell_area_um2 = t.fixed_area_um2 + t.movable_area_um2
        t.utilization = t.total_cell_area_um2 / t.a_max_um2

    # Assign each cell's pre-selected lowest-density neighbor tile
    for c_obj in cells:
        nbrs = _adjacent_tiles(c_obj.tile_row, c_obj.tile_col, rows, cols)
        best_nbr = min(nbrs, key=lambda rc: (tiles[rc].utilization, rc))
        c_obj.candidate_tile_row, c_obj.candidate_tile_col = best_nbr
        # Displacement HPWL penalty in um (~half tile pitch + small pin-pull term)
        c_obj.move_wl_penalty_um = round(
            0.5 * (abs(best_nbr[0] - c_obj.tile_row) * tile_h + abs(best_nbr[1] - c_obj.tile_col) * tile_w)
            + rng.uniform(8.0, 18.0),
            2,
        )

    # 3. Routing edges between adjacent tiles (4x4 => 24 edges)
    edges: Dict[EdgeKey, RoutingEdge] = {}
    for r in range(rows):
        for c in range(cols):
            if c + 1 < cols:
                ek = canonical_edge((r, c), (r, c + 1))
                is_inner = (1 <= r <= 2) or (c == 1)
                cap = edge_cap_inner if is_inner else edge_cap_outer
                fixed_d = 4.0 if (preset_id != "nominal_block" and is_inner) else 3.0
                edges[ek] = RoutingEdge(
                    edge_id=f"EH_{r}_{c}",
                    orientation="horizontal",
                    u=ek[0],
                    v=ek[1],
                    capacity_tracks=cap,
                    fixed_demand_tracks=fixed_d,
                )
            if r + 1 < rows:
                ek = canonical_edge((r, c), (r + 1, c))
                is_inner = (1 <= c <= 2) or (r == 1)
                cap = edge_cap_inner if is_inner else edge_cap_outer
                fixed_d = 4.0 if (preset_id != "nominal_block" and is_inner) else 3.0
                edges[ek] = RoutingEdge(
                    edge_id=f"EV_{r}_{c}",
                    orientation="vertical",
                    u=ek[0],
                    v=ek[1],
                    capacity_tracks=cap,
                    fixed_demand_tracks=fixed_d,
                )

    # 4. Signal nets with L-route (Route 0) vs Z-detour (Route 1)
    if preset_id == "center_hotspot":
        net_defs = [
            # (src, dst, fanout, weight, outer_row, outer_col)
            ((1, 0), (2, 2), 4, 4.0, 0, None),
            ((1, 1), (2, 3), 5, 4.0, 0, None),
            ((0, 1), (2, 2), 4, 4.0, None, 0),
            ((1, 0), (1, 3), 6, 4.5, 0, None),
            ((2, 0), (2, 3), 5, 4.5, 3, None),
            ((0, 1), (3, 2), 4, 4.0, None, 0),
            ((0, 2), (3, 1), 4, 4.0, None, 3),
            ((1, 1), (3, 2), 5, 4.0, 3, None),
            ((0, 0), (1, 2), 3, 2.5, 0, None),
            ((2, 1), (3, 3), 3, 2.5, 3, None),
        ]
    elif preset_id == "bus_chokepoint":
        net_defs = [
            ((0, 1), (3, 2), 6, 5.0, None, 0),
            ((0, 2), (3, 1), 6, 5.0, None, 3),
            ((1, 1), (3, 2), 5, 4.5, None, 3),
            ((0, 1), (2, 2), 5, 4.5, None, 0),
            ((1, 0), (1, 3), 4, 4.0, 0, None),
            ((2, 0), (2, 3), 4, 4.0, 3, None),
            ((1, 1), (2, 3), 4, 4.0, 3, None),
            ((0, 2), (2, 1), 4, 4.0, None, 0),
            ((0, 0), (0, 3), 3, 2.0, 0, None),
            ((3, 0), (3, 3), 3, 2.0, 3, None),
        ]
    else:  # nominal_block
        net_defs = [
            ((0, 0), (1, 2), 3, 2.5, 0, None),
            ((1, 0), (2, 2), 3, 2.5, 3, None),
            ((0, 1), (2, 1), 2, 2.0, None, 0),
            ((0, 2), (2, 2), 2, 2.0, None, 3),
            ((1, 1), (2, 3), 3, 2.5, 0, None),
            ((2, 1), (3, 3), 3, 2.5, 3, None),
            ((1, 0), (1, 3), 2, 2.5, 0, None),
            ((2, 0), (2, 3), 2, 2.5, 3, None),
        ]

    nets: List[SignalNet] = []
    pitch = (tile_w + tile_h) / 2.0
    for idx, (src, dst, fanout, weight, o_row, o_col) in enumerate(net_defs, start=1):
        r0, r1 = _build_l_and_z_routes(src, dst, rows, cols, o_row, o_col)
        wl0 = len(r0) * pitch
        wl1 = len(r1) * pitch
        nets.append(
            SignalNet(
                net_id=f"N{idx:02d}",
                source=src,
                sink=dst,
                fanout=fanout,
                track_weight=weight,
                route0_edges=r0,
                route1_edges=r1,
                route0_wl_um=round(wl0, 2),
                route1_wl_um=round(wl1, 2),
                detour_cost_um=round(max(10.0, wl1 - wl0), 2),
                selected_route=0,
            )
        )

    block = LayoutBlock(
        preset_id=preset_id,
        name=str(spec["name"]),
        description=str(spec["description"]),
        rows=rows,
        cols=cols,
        core_width_um=core_w,
        core_height_um=core_h,
        tile_width_um=tile_w,
        tile_height_um=tile_h,
        a_max_um2=a_max,
        target_util=target_util,
        beta_delay=beta_delay,
        seed=seed,
        tiles=tiles,
        cells=cells,
        edges=edges,
        nets=nets,
    )
    evaluate_layout(block)
    return block


def evaluate_layout(
    block: LayoutBlock,
    cell_moves: Optional[Dict[str, Tuple[int, int]]] = None,
    net_routes: Optional[Dict[str, int]] = None,
) -> Dict[str, object]:
    """Recompute all tile utilizations, routing edge congestion, and delay multipliers in-place."""
    if cell_moves:
        for c_obj in block.cells:
            if c_obj.cell_id in cell_moves:
                nr, nc = cell_moves[c_obj.cell_id]
                c_obj.tile_row = nr
                c_obj.tile_col = nc
                c_obj.x_um = round((nc + 0.5) * block.tile_width_um, 2)
                c_obj.y_um = round((nr + 0.5) * block.tile_height_um, 2)

    if net_routes:
        for n_obj in block.nets:
            if n_obj.net_id in net_routes:
                n_obj.selected_route = int(net_routes[n_obj.net_id])

    # Reset tiles
    for t in block.tiles.values():
        t.movable_area_um2 = 0.0
        t.movable_cell_count = 0

    for c_obj in block.cells:
        t = block.tiles[(c_obj.tile_row, c_obj.tile_col)]
        t.movable_area_um2 += c_obj.area_um2
        t.movable_cell_count += 1

    for t in block.tiles.values():
        t.movable_area_um2 = round(t.movable_area_um2, 2)
        t.total_cell_area_um2 = round(t.fixed_area_um2 + t.movable_area_um2, 2)
        t.utilization = round(t.total_cell_area_um2 / t.a_max_um2, 4)
        t.density_overflow = round(max(0.0, t.utilization - block.target_util), 4)

    # Reset edge demands
    for e in block.edges.values():
        e.signal_demand_tracks = 0.0

    for n_obj in block.nets:
        active_edges = n_obj.route1_edges if n_obj.selected_route == 1 else n_obj.route0_edges
        for ek in active_edges:
            if ek in block.edges:
                block.edges[ek].signal_demand_tracks += n_obj.track_weight

    for e in block.edges.values():
        e.total_demand_tracks = round(e.fixed_demand_tracks + e.signal_demand_tracks, 3)
        e.congestion_ratio = round(e.total_demand_tracks / max(e.capacity_tracks, 1e-6), 4)
        e.overflow_tracks = round(max(0.0, e.total_demand_tracks - e.capacity_tracks), 3)

    # Compute congestion-to-wire-delay multiplier: 1 + beta * overflow
    for t in block.tiles.values():
        incident = [
            e.overflow_tracks
            for e in block.edges.values()
            if e.u == (t.row, t.col) or e.v == (t.row, t.col)
        ]
        avg_ov = sum(incident) / max(len(incident), 1)
        t.local_edge_overflow = round(avg_ov, 3)
        t.congestion_delay_multiplier = round(1.0 + block.beta_delay * avg_ov, 4)

    total_wl = 0.0
    for n_obj in block.nets:
        active_edges = n_obj.route1_edges if n_obj.selected_route == 1 else n_obj.route0_edges
        wl = n_obj.route1_wl_um if n_obj.selected_route == 1 else n_obj.route0_wl_um
        total_wl += wl
        ov_sum = sum(block.edges[ek].overflow_tracks for ek in active_edges if ek in block.edges)
        n_obj.active_overflow_tracks = round(ov_sum, 3)
        n_obj.congestion_delay_multiplier = round(1.0 + block.beta_delay * ov_sum, 4)

    return snapshot_layout(block, total_wl)


def snapshot_layout(block: LayoutBlock, total_wl: Optional[float] = None) -> Dict[str, object]:
    """Serialize current physical layout metrics, tiles, edges, and net delay multipliers."""
    tile_list = [asdict(block.tiles[(r, c)]) for r in range(block.rows) for c in range(block.cols)]
    edge_list = []
    for e in block.edges.values():
        d = asdict(e)
        d["u"] = list(e.u)
        d["v"] = list(e.v)
        edge_list.append(d)

    net_list = []
    calc_wl = 0.0
    for n_obj in block.nets:
        wl = n_obj.route1_wl_um if n_obj.selected_route == 1 else n_obj.route0_wl_um
        calc_wl += wl
        net_list.append(
            {
                "net_id": n_obj.net_id,
                "source": list(n_obj.source),
                "sink": list(n_obj.sink),
                "fanout": n_obj.fanout,
                "track_weight": n_obj.track_weight,
                "selected_route": n_obj.selected_route,
                "route0_wl_um": n_obj.route0_wl_um,
                "route1_wl_um": n_obj.route1_wl_um,
                "active_wl_um": wl,
                "active_overflow_tracks": n_obj.active_overflow_tracks,
                "congestion_delay_multiplier": n_obj.congestion_delay_multiplier,
                "active_edges": [
                    [list(ek[0]), list(ek[1])]
                    for ek in (n_obj.route1_edges if n_obj.selected_route == 1 else n_obj.route0_edges)
                ],
            }
        )

    utils = [t.utilization for t in block.tiles.values()]
    density_ovs = [t.density_overflow for t in block.tiles.values()]
    edge_ovs = [e.overflow_tracks for e in block.edges.values()]
    edge_ratios = [e.congestion_ratio for e in block.edges.values()]
    net_mults = [n_obj.congestion_delay_multiplier for n_obj in block.nets]

    return {
        "schema_version": "1.0.0",
        "provenance": "Synthetic deterministic 4x4 physical macro block (standalone simulation mode)",
        "preset_id": block.preset_id,
        "rows": block.rows,
        "cols": block.cols,
        "core_width_um": block.core_width_um,
        "core_height_um": block.core_height_um,
        "target_util": block.target_util,
        "beta_delay": block.beta_delay,
        "metrics": {
            "peak_utilization": round(max(utils), 4),
            "mean_utilization": round(sum(utils) / len(utils), 4),
            "overloaded_tile_count": sum(1 for u in utils if u > block.target_util),
            "total_density_overflow": round(sum(density_ovs), 4),
            "total_routing_overflow_tracks": round(sum(edge_ovs), 3),
            "max_edge_overflow_tracks": round(max(edge_ovs), 3),
            "peak_edge_congestion_ratio": round(max(edge_ratios), 4),
            "congested_edge_count": sum(1 for e in block.edges.values() if e.overflow_tracks > 0.0),
            "total_wirelength_um": round(total_wl if total_wl is not None else calc_wl, 2),
            "mean_congestion_delay_multiplier": round(sum(net_mults) / max(len(net_mults), 1), 4),
            "max_congestion_delay_multiplier": round(max(net_mults) if net_mults else 1.0, 4),
        },
        "tiles": tile_list,
        "edges": edge_list,
        "nets": net_list,
    }
