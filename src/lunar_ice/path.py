from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush

import numpy as np


@dataclass(frozen=True)
class RouteResult:
    path: list[tuple[int, int]]
    total_cost: float
    distance_m: float


def build_cost_surface(
    slope_deg: np.ndarray,
    hazard_mask: np.ndarray | None = None,
    illumination: np.ndarray | None = None,
    max_slope_deg: float = 15.0,
) -> np.ndarray:
    """Create a rover traversal cost surface from terrain and solar constraints."""
    slope_deg = np.asarray(slope_deg, dtype="float64")
    # Replace NaN with 0 (flat) — allows traversal where slope data is missing
    slope_clean = np.where(np.isfinite(slope_deg), slope_deg, 0.0)
    slope_cost = 1.0 + np.square(np.clip(slope_clean, 0, max_slope_deg) / max_slope_deg)
    cost = slope_cost

    if illumination is not None:
        illum = np.clip(np.asarray(illumination, dtype="float64"), 0, 1)
        cost = cost + 2.0 * (1.0 - illum)

    if hazard_mask is not None:
        cost = np.where(np.asarray(hazard_mask, dtype=bool), np.inf, cost)
    return cost


def dijkstra_to_mask(
    cost: np.ndarray,
    start: tuple[int, int],
    target_mask: np.ndarray,
    pixel_size_m: float,
) -> RouteResult:
    """Find lowest-cost 8-neighbor route from start to any target pixel using A*."""
    cost = np.asarray(cost, dtype="float64")
    target_mask = np.asarray(target_mask, dtype=bool)
    rows, cols = cost.shape
    sr, sc = start
    if not (0 <= sr < rows and 0 <= sc < cols):
        raise ValueError("start is outside raster bounds")
    if not np.isfinite(cost[sr, sc]):
        raise ValueError("start is on an impassable pixel")
    if not target_mask.any():
        raise ValueError("target_mask has no reachable target candidates")

    # Find nearest target pixel for heuristic center
    target_rows, target_cols = np.where(target_mask)
    tr_mean = float(target_rows.mean())
    tc_mean = float(target_cols.mean())

    def heuristic(r: int, c: int) -> float:
        return ((r - tr_mean) ** 2 + (c - tc_mean) ** 2) ** 0.5

    g = np.full(cost.shape, np.inf)
    prev: dict[tuple[int, int], tuple[int, int]] = {}
    g[sr, sc] = 0.0
    heap: list[tuple[float, float, int, int]] = [(heuristic(sr, sc), 0.0, sr, sc)]
    reached: tuple[int, int] | None = None

    moves = [
        (-1, 0, 1.0),
        (1, 0, 1.0),
        (0, -1, 1.0),
        (0, 1, 1.0),
        (-1, -1, 2**0.5),
        (-1, 1, 2**0.5),
        (1, -1, 2**0.5),
        (1, 1, 2**0.5),
    ]

    while heap:
        _f, d, r, c = heappop(heap)
        if d != g[r, c]:
            continue
        if target_mask[r, c]:
            reached = (r, c)
            break
        for dr, dc, step_len in moves:
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols) or not np.isfinite(cost[nr, nc]):
                continue
            step_cost = 0.5 * (cost[r, c] + cost[nr, nc]) * step_len
            nd = d + step_cost
            if nd < g[nr, nc]:
                g[nr, nc] = nd
                prev[(nr, nc)] = (r, c)
                heappush(heap, (nd + heuristic(nr, nc), nd, nr, nc))

    if reached is None:
        raise RuntimeError("no traversable path found to target mask")

    path = [reached]
    while path[-1] != (sr, sc):
        path.append(prev[path[-1]])
    path.reverse()

    distance_m = 0.0
    for (r0, c0), (r1, c1) in zip(path, path[1:]):
        distance_m += pixel_size_m * ((r1 - r0) ** 2 + (c1 - c0) ** 2) ** 0.5

    return RouteResult(path=path, total_cost=float(g[reached]), distance_m=float(distance_m))
