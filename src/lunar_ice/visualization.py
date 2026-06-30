from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from .io import normalize_uint8, write_png

if TYPE_CHECKING:
    from .geometry import GeometryGrid


def ice_class_map(score: np.ndarray, mask: np.ndarray) -> np.ndarray:
    score = np.asarray(score, dtype="float64")
    mask = np.asarray(mask, dtype=bool)
    base = normalize_uint8(score)
    rgb = np.dstack([base, base, base])
    low = mask & (score < 0.45)
    medium = mask & (score >= 0.45) & (score < 0.7)
    high = mask & (score >= 0.7)
    rgb[low] = np.array([255, 230, 80], dtype=np.uint8)
    rgb[medium] = np.array([255, 145, 35], dtype=np.uint8)
    rgb[high] = np.array([220, 20, 45], dtype=np.uint8)
    return rgb


def save_detection_pngs(out_dir: str | Path, cpr: np.ndarray, dop: np.ndarray, score: np.ndarray, mask: np.ndarray) -> None:
    out = Path(out_dir)
    write_png(out / "01_cpr_grayscale.png", np.dstack([normalize_uint8(cpr)] * 3))
    write_png(out / "02_dop_grayscale.png", np.dstack([normalize_uint8(dop)] * 3))
    write_png(out / "03_ice_probability_classes.png", ice_class_map(score, mask))


def _draw_glyph(canvas: np.ndarray, x: int, y: int, parts: list[tuple[int, int, int, int]], color: np.ndarray, scale: int = 1) -> int:
    w = 0
    for px, py, pw, ph in parts:
        for dx in range(pw * scale):
            for dy in range(ph * scale):
                yy = y + (py * scale) + dy
                xx = x + (px * scale) + dx
                if 0 <= yy < canvas.shape[0] and 0 <= xx < canvas.shape[1]:
                    canvas[yy, xx] = color
        w = max(w, (px + pw) * scale)
    return w + 1


GLYPHS: dict[str, list[tuple[int, int, int, int]]] = {
    "0": [(0, 0, 1, 3), (1, 0, 1, 1), (0, 2, 1, 3)],
    "1": [(1, 0, 1, 3)],
    "2": [(0, 0, 1, 1), (1, 1, 1, 2), (0, 2, 1, 1), (0, 3, 1, 1), (1, 3, 1, 1)],
    "3": [(0, 0, 1, 1), (1, 1, 1, 2), (0, 2, 1, 1), (1, 2, 1, 1), (0, 3, 1, 1)],
    "4": [(0, 0, 1, 2), (1, 2, 1, 1), (0, 3, 1, 1)],
    "5": [(1, 0, 1, 1), (0, 0, 1, 1), (0, 1, 1, 1), (1, 1, 1, 1), (0, 2, 1, 1), (1, 2, 1, 1), (0, 3, 1, 1)],
    "6": [(1, 0, 1, 1), (0, 1, 1, 2), (1, 1, 1, 1), (1, 2, 1, 1), (0, 3, 1, 1)],
    "7": [(0, 0, 1, 1), (1, 0, 1, 3)],
    "8": [(0, 0, 1, 3), (1, 0, 1, 1), (1, 1, 1, 1), (1, 2, 1, 1), (0, 2, 1, 1), (1, 3, 1, 1)],
    "9": [(0, 0, 1, 1), (1, 0, 1, 2), (0, 2, 1, 1), (1, 2, 1, 1)],
    "-": [(0, 1, 1, 1)],
    ".": [(0, 3, 1, 1)],
}


def _draw_string(canvas: np.ndarray, x: int, y: int, text: str, color: np.ndarray, scale: int = 1) -> int:
    cx = x
    for ch in text:
        if ch in GLYPHS:
            w = _draw_glyph(canvas, cx, y, GLYPHS[ch], color, scale)
        else:
            w = 3 * scale
        cx += w
    return cx - x


def save_ice_map_with_latlon(
    out_dir: str | Path,
    score: np.ndarray,
    mask: np.ndarray,
    geometry: GeometryGrid | None,
    hotspots: list[dict] | None = None,
    psr_mask: np.ndarray | None = None,
) -> None:
    """Final map: ice candidates, PSR boundaries, lat/lon grid, and ranked hotspot landing sites."""
    rgb = ice_class_map(score, mask)
    rows, cols, _ = rgb.shape

    # Overlay PSR boundaries if available (draw blue contour around PSR regions)
    if psr_mask is not None and psr_mask.shape == (rows, cols):
        psr_boundary = np.zeros((rows, cols), dtype=bool)
        # Erode and XOR to get boundary pixels
        for r in range(1, rows - 1):
            for c in range(1, cols - 1):
                if psr_mask[r, c]:
                    # Check if any neighbor is NOT PSR
                    if not (psr_mask[r-1, c] and psr_mask[r+1, c] and
                            psr_mask[r, c-1] and psr_mask[r, c+1]):
                        psr_boundary[r, c] = True
        # Draw PSR boundary in cyan
        rgb[psr_boundary] = np.array([0, 180, 255], dtype=np.uint8)

    margin_left = 90
    margin_top = 100
    margin_right = 15
    margin_bot = 25
    total_h = margin_top + rows + margin_bot
    total_w = margin_left + cols + margin_right
    canvas = np.full((total_h, total_w, 3), 255, dtype=np.uint8)
    canvas[margin_top:margin_top + rows, margin_left:margin_left + cols] = rgb

    bc = np.array([60, 60, 60], dtype=np.uint8)
    tc = np.array([30, 30, 30], dtype=np.uint8)
    img_t, img_b = margin_top, margin_top + rows
    img_l, img_r = margin_left, margin_left + cols

    canvas[img_t - 1:img_b + 1, img_l - 1] = bc
    canvas[img_t - 1:img_b + 1, img_r] = bc
    canvas[img_t - 1, img_l:img_r] = bc
    canvas[img_b, img_l:img_r] = bc

    n_lat = min(8, max(2, rows // 80))
    n_lon = min(10, max(2, cols // 80))

    for i in range(n_lat + 1):
        y = img_t + int(i * rows / n_lat)
        if y < total_h:
            canvas[y, img_l - 5:img_l] = tc
            canvas[y, img_r:img_r + 5] = tc
    for i in range(n_lon + 1):
        x = img_l + int(i * cols / n_lon)
        if x < total_w:
            canvas[img_t - 5:img_t, x] = tc
            canvas[img_b:img_b + 5, x] = tc

    if geometry is not None:
        lat_top = float(geometry.lat_grid[0, 0])
        lat_bot = float(geometry.lat_grid[-1, 0])
        lon_left = float(geometry.lon_grid[0, 0])
        lon_right = float(geometry.lon_grid[0, -1])

        for i in range(n_lat + 1):
            frac = i / n_lat
            lat_val = lat_top + frac * (lat_bot - lat_top)
            y = img_t + int(i * rows / n_lat)
            _draw_string(canvas, 2, y - 3, f"{lat_val:.1f}", tc, scale=1)

        for i in range(n_lon + 1):
            frac = i / n_lon
            lon_val = lon_left + frac * (lon_right - lon_left)
            x = img_l + int(i * cols / n_lon)
            label = f"{lon_val:.1f}"
            _draw_string(canvas, max(0, x - len(label) * 2), img_t - 18, label, tc, scale=1)

        _draw_string(canvas, img_l + 10, 6, "ICE/WATER CANDIDATES  CPR>1 & DOP<0.13", np.array([180, 30, 30], dtype=np.uint8), scale=2)

        if hotspots:
            site_colors = [
                np.array([255, 50, 50], dtype=np.uint8),
                np.array([255, 160, 0], dtype=np.uint8),
                np.array([0, 200, 255], dtype=np.uint8),
                np.array([180, 0, 255], dtype=np.uint8),
                np.array([0, 255, 100], dtype=np.uint8),
            ]
            for h in hotspots:
                sid = h["site_id"]
                color = site_colors[(sid - 1) % len(site_colors)]
                cr = int(h["center_row"])
                cc = int(h["center_col"])
                r_min = h["pixel_row_min"]
                r_max = h["pixel_row_max"]
                c_min = h["pixel_col_min"]
                c_max = h["pixel_col_max"]

                px_l = img_l + c_min
                px_r = img_l + c_max
                py_t = img_t + r_min
                py_b = img_t + r_max
                bw = 2
                for b in range(bw):
                    if py_t - b >= 0 and px_r < total_w:
                        canvas[py_t - b, px_l:px_r] = color
                    if py_b + b < total_h and px_r < total_w:
                        canvas[py_b + b, px_l:px_r] = color
                    if px_l - b >= 0 and py_b < total_h:
                        canvas[py_t:py_b, px_l - b] = color
                    if px_r + b < total_w and py_b < total_h:
                        canvas[py_t:py_b, px_r + b] = color

                px = img_l + cc
                py = img_t + cr
                for dr in range(-4, 5):
                    for dc in range(-4, 5):
                        ny, nx = py + dr, px + dc
                        if 0 <= ny < total_h and 0 <= nx < total_w:
                            canvas[ny, nx] = color

                lat = h["center_latitude"]
                lon = h["center_longitude"]
                label = f"S{sid} {lat:+.2f},{lon:+.2f}"
                _draw_string(canvas, px + 8, py - 6, label, color, scale=2)

        center_lat = (lat_top + lat_bot) / 2
        center_lon = (lon_left + lon_right) / 2
        _draw_string(canvas, img_l + 10, total_h - 18, f"Scene center: {center_lat:.2f} deg lat, {center_lon:.2f} deg lon", tc, scale=1)
    else:
        _draw_string(canvas, img_l + 10, 6, "ICE/WATER CANDIDATES (proxy detection)", np.array([180, 30, 30], dtype=np.uint8), scale=2)

    write_png(Path(out_dir) / "04_ice_map_with_coordinates.png", canvas)


def save_landing_sites_map(
    out_dir: str | Path,
    cpr: np.ndarray,
    psr_mask: np.ndarray | None,
    geometry: GeometryGrid | None,
    scored_sites: list,
    hotspots: list[dict],
) -> None:
    """Ranked landing site map with scores, lander positions, and PSR boundary."""
    rows, cols = cpr.shape

    # Build RGB from CPR (grayscale inferno-like)
    cpr_clipped = np.clip(cpr, 0, np.percentile(cpr, 99))
    cpr_norm = cpr_clipped / (np.percentile(cpr, 99) + 1e-12)
    # Simple inferno-like: dark -> orange -> yellow
    rgb = np.zeros((rows, cols, 3), dtype=np.uint8)
    rgb[:, :, 0] = np.clip(cpr_norm * 350, 0, 255).astype(np.uint8)
    rgb[:, :, 1] = np.clip(cpr_norm * 350 - 100, 0, 255).astype(np.uint8)
    rgb[:, :, 2] = np.clip(cpr_norm * 150 - 80, 0, 255).astype(np.uint8)

    # PSR boundary overlay
    if psr_mask is not None and psr_mask.shape == (rows, cols):
        psr_boundary = _compute_boundary(psr_mask)
        rgb[psr_boundary] = np.array([0, 120, 200], dtype=np.uint8)

    margin_left = 90
    margin_top = 100
    margin_right = 15
    margin_bot = 25
    total_h = margin_top + rows + margin_bot
    total_w = margin_left + cols + margin_right
    canvas = np.full((total_h, total_w, 3), 255, dtype=np.uint8)
    canvas[margin_top:margin_top + rows, margin_left:margin_left + cols] = rgb

    tc = np.array([30, 30, 30], dtype=np.uint8)
    img_t, img_b = margin_top, margin_top + rows
    img_l, img_r = margin_left, margin_left + cols

    # Border
    bc = np.array([60, 60, 60], dtype=np.uint8)
    canvas[img_t - 1:img_b + 1, img_l - 1] = bc
    canvas[img_t - 1:img_b + 1, img_r] = bc
    canvas[img_t - 1, img_l:img_r] = bc
    canvas[img_b, img_l:img_r] = bc

    # Title
    _draw_string(canvas, img_l + 10, 6, "RANKED LANDING SITE CANDIDATES", np.array([180, 30, 30], dtype=np.uint8), scale=2)

    # Site colors
    site_colors = [
        np.array([255, 50, 50], dtype=np.uint8),
        np.array([255, 160, 0], dtype=np.uint8),
        np.array([0, 200, 255], dtype=np.uint8),
        np.array([180, 0, 255], dtype=np.uint8),
        np.array([0, 255, 100], dtype=np.uint8),
    ]

    # Draw each site
    score_lookup = {s.site_id: s for s in scored_sites}
    for h in hotspots:
        sid = h["site_id"]
        color = site_colors[(sid - 1) % len(site_colors)]

        # Bounding box
        r_min = h["pixel_row_min"]
        r_max = h["pixel_row_max"]
        c_min = h["pixel_col_min"]
        c_max = h["pixel_col_max"]
        px_l = img_l + c_min
        px_r = img_l + c_max
        py_t = img_t + r_min
        py_b = img_t + r_max
        for b in range(2):
            if py_t - b >= 0:
                canvas[py_t - b, px_l:px_r] = color
            if py_b + b < total_h:
                canvas[py_b + b, px_l:px_r] = color
            if px_l - b >= 0:
                canvas[py_t:py_b, px_l - b] = color
            if px_r + b < total_w:
                canvas[py_t:py_b, px_r + b] = color

        # Center marker
        cr = int(h["center_row"])
        cc = int(h["center_col"])
        px = img_l + cc
        py = img_t + cr
        for dr in range(-3, 4):
            for dc in range(-3, 4):
                ny, nx = py + dr, px + dc
                if 0 <= ny < total_h and 0 <= nx < total_w:
                    canvas[ny, nx] = color

        # Lander marker (triangle) — if scored
        sc = score_lookup.get(sid)
        if sc is not None:
            lx = img_l + int(round(sc.lander_lon - float(geometry.lon_grid[0, 0]) / (float(geometry.lon_grid[0, -1]) - float(geometry.lon_grid[0, 0])) * cols)) if geometry else px
            ly = img_t + int(round(sc.lander_lat - float(geometry.lat_grid[0, 0]) / (float(geometry.lat_grid[-1, 0]) - float(geometry.lat_grid[0, 0])) * rows)) if geometry else py
            lx = max(img_l, min(img_r - 1, lx))
            ly = max(img_t, min(img_b - 1, ly))
            # Draw triangle for lander
            for d in range(-5, 6):
                ny = ly - 6
                nx = lx + d
                if 0 <= ny < total_h and 0 <= nx < total_w:
                    canvas[ny, nx] = np.array([255, 255, 0], dtype=np.uint8)
                ny2 = ly - 5
                if 0 <= ny2 < total_h and 0 <= nx < total_w:
                    canvas[ny2, nx] = np.array([255, 255, 0], dtype=np.uint8)
            for d in range(-3, 4):
                for dy in range(3):
                    ny = ly - 3 + dy
                    nx = lx + d
                    if 0 <= ny < total_h and 0 <= nx < total_w:
                        canvas[ny, nx] = np.array([255, 255, 0], dtype=np.uint8)

        # Label with rank and score
        lat = h["center_latitude"]
        lon = h["center_longitude"]
        score_str = f"{sc.total_score:.3f}" if sc else "?"
        label = f"#{sid} {lat:+.2f},{lon:+.2f} score={score_str}"
        _draw_string(canvas, px + 8, py - 6, label, color, scale=2)

    # Legend
    legend_y = total_h - 20
    legend_items = [
        (np.array([255, 255, 0], dtype=np.uint8), "LANDER"),
        (np.array([255, 50, 50], dtype=np.uint8), "SITE #1"),
        (np.array([255, 160, 0], dtype=np.uint8), "SITE #2"),
        (np.array([0, 200, 255], dtype=np.uint8), "SITE #3"),
        (np.array([180, 0, 255], dtype=np.uint8), "SITE #4"),
        (np.array([0, 255, 100], dtype=np.uint8), "SITE #5"),
    ]
    lx = 5
    for color, label in legend_items:
        canvas[legend_y:legend_y + 8, lx:lx + 8] = color
        _draw_string(canvas, lx + 12, legend_y, label, tc, scale=1)
        lx += 80

    # Lat/Lon grid
    if geometry is not None:
        lat_top = float(geometry.lat_grid[0, 0])
        lat_bot = float(geometry.lat_grid[-1, 0])
        lon_left = float(geometry.lon_grid[0, 0])
        lon_right = float(geometry.lon_grid[0, -1])
        n_lat = min(8, max(2, rows // 80))
        n_lon = min(10, max(2, cols // 80))
        for i in range(n_lat + 1):
            frac = i / n_lat
            lat_val = lat_top + frac * (lat_bot - lat_top)
            y = img_t + int(i * rows / n_lat)
            _draw_string(canvas, 2, y - 3, f"{lat_val:.1f}", tc, scale=1)
        for i in range(n_lon + 1):
            frac = i / n_lon
            lon_val = lon_left + frac * (lon_right - lon_left)
            x = img_l + int(i * cols / n_lon)
            label = f"{lon_val:.1f}"
            _draw_string(canvas, max(0, x - len(label) * 2), img_t - 18, label, tc, scale=1)

    write_png(Path(out_dir) / "05_landing_sites_ranked.png", canvas)


def save_rover_traverse_map(
    out_dir: str | Path,
    cpr: np.ndarray,
    psr_mask: np.ndarray | None,
    geometry: GeometryGrid | None,
    best_site,
    rover_path: list[tuple[int, int]] | None,
    lander_pos: tuple[int, int] | None,
    drill_pos: tuple[int, int] | None,
    pixel_size_m: float,
) -> None:
    """Rover traverse map: lander (outside PSR) -> drill site (inside PSR) -> return."""
    rows, cols = cpr.shape

    # Base layer: PSR mask (blue=shadow, gray=sunlit)
    rgb = np.zeros((rows, cols, 3), dtype=np.uint8)
    if psr_mask is not None and psr_mask.shape == (rows, cols):
        rgb[psr_mask] = np.array([20, 40, 80], dtype=np.uint8)
        rgb[~psr_mask] = np.array([120, 120, 120], dtype=np.uint8)
    else:
        rgb[:] = np.array([80, 80, 80], dtype=np.uint8)

    # Overlay ice detections in red
    ice_mask = cpr > 1.0
    rgb[ice_mask] = np.array([220, 60, 40], dtype=np.uint8)

    # Rover traverse path in green with white outline for visibility
    if rover_path:
        # White outline (thick)
        for r, c in rover_path:
            for dr in range(-3, 4):
                for dc in range(-3, 4):
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < rows and 0 <= nc < cols:
                        rgb[nr, nc] = np.array([255, 255, 255], dtype=np.uint8)
        # Green path (thinner, on top of white)
        for r, c in rover_path:
            for dr in range(-1, 2):
                for dc in range(-1, 2):
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < rows and 0 <= nc < cols:
                        rgb[nr, nc] = np.array([0, 255, 0], dtype=np.uint8)

    margin_left = 90
    margin_top = 100
    margin_right = 15
    margin_bot = 25
    total_h = margin_top + rows + margin_bot
    total_w = margin_left + cols + margin_right
    canvas = np.full((total_h, total_w, 3), 255, dtype=np.uint8)
    canvas[margin_top:margin_top + rows, margin_left:margin_left + cols] = rgb

    tc = np.array([30, 30, 30], dtype=np.uint8)
    img_t, img_b = margin_top, margin_top + rows
    img_l, img_r = margin_left, margin_left + cols

    bc = np.array([60, 60, 60], dtype=np.uint8)
    canvas[img_t - 1:img_b + 1, img_l - 1] = bc
    canvas[img_t - 1:img_b + 1, img_r] = bc
    canvas[img_t - 1, img_l:img_r] = bc
    canvas[img_b, img_l:img_r] = bc

    # Title
    _draw_string(canvas, img_l + 10, 6, "ROVER TRAVERSE MAP", np.array([180, 30, 30], dtype=np.uint8), scale=2)
    if best_site is not None:
        _draw_string(canvas, img_l + 10, 28, f"BEST SITE: #{best_site.site_id}  SCORE={best_site.total_score:.3f}", tc, scale=1)

    # Lander marker (yellow triangle)
    if lander_pos is not None:
        px = img_l + lander_pos[1]
        py = img_t + lander_pos[0]
        for d in range(-6, 7):
            ny = py - 8
            nx = px + d
            if 0 <= ny < total_h and 0 <= nx < total_w:
                canvas[ny, nx] = np.array([255, 255, 0], dtype=np.uint8)
            ny2 = py - 7
            if 0 <= ny2 < total_h and 0 <= nx < total_w:
                canvas[ny2, nx] = np.array([255, 255, 0], dtype=np.uint8)
        for d in range(-4, 5):
            for dy in range(5):
                ny = py - 4 + dy
                nx = px + d
                if 0 <= ny < total_h and 0 <= nx < total_w:
                    canvas[ny, nx] = np.array([255, 255, 0], dtype=np.uint8)
        _draw_string(canvas, px + 10, py - 10, "LANDER (outside PSR)", np.array([255, 255, 0], dtype=np.uint8), scale=2)

    # Drill marker (red X)
    if drill_pos is not None:
        px = img_l + drill_pos[1]
        py = img_t + drill_pos[0]
        for d in range(-5, 6):
            for thickness in range(-1, 2):
                ny1 = py + d + thickness
                nx1 = px + d + thickness
                if 0 <= ny1 < total_h and 0 <= nx1 < total_w:
                    canvas[ny1, nx1] = np.array([255, 50, 50], dtype=np.uint8)
                ny2 = py - d + thickness
                nx2 = px + d + thickness
                if 0 <= ny2 < total_h and 0 <= nx2 < total_w:
                    canvas[ny2, nx2] = np.array([255, 50, 50], dtype=np.uint8)
        _draw_string(canvas, px + 10, py + 5, "DRILL SITE (inside PSR)", np.array([255, 80, 80], dtype=np.uint8), scale=2)

    # Path distance annotation
    if rover_path and len(rover_path) > 1:
        dist_m = 0.0
        for i in range(len(rover_path) - 1):
            r0, c0 = rover_path[i]
            r1, c1 = rover_path[i + 1]
            dist_m += pixel_size_m * ((r1 - r0)**2 + (c1 - c0)**2)**0.5
        _draw_string(canvas, img_l + 10, total_h - 18,
                     f"Traverse: {dist_m:.0f} m one-way  |  {dist_m * 2:.0f} m round-trip  |  Drill depth: 5 m",
                     tc, scale=1)

    # Legend
    legend_y = img_b + 5
    legend_items = [
        (np.array([255, 255, 0], dtype=np.uint8), "LANDER"),
        (np.array([255, 50, 50], dtype=np.uint8), "DRILL"),
        (np.array([0, 255, 0], dtype=np.uint8), "PATH"),
        (np.array([255, 255, 255], dtype=np.uint8), "PATH OUTLINE"),
        (np.array([20, 40, 80], dtype=np.uint8), "PSR"),
    ]
    lx = img_l
    for color, label in legend_items:
        canvas[legend_y:legend_y + 8, lx:lx + 8] = color
        _draw_string(canvas, lx + 12, legend_y, label, tc, scale=1)
        lx += 120

    # Zoomed inset around rover path
    if rover_path and len(rover_path) > 2:
        path_rows = [p[0] for p in rover_path]
        path_cols = [p[1] for p in rover_path]
        r_min, r_max = min(path_rows), max(path_rows)
        c_min, c_max = min(path_cols), max(path_cols)
        # Add padding (20% of path extent)
        pad_r = max(20, int((r_max - r_min) * 0.3))
        pad_c = max(20, int((c_max - c_min) * 0.3))
        r_min = max(0, r_min - pad_r)
        r_max = min(rows - 1, r_max + pad_r)
        c_min = max(0, c_min - pad_c)
        c_max = min(cols - 1, c_max + pad_c)
        crop = rgb[r_min:r_max + 1, c_min:c_max + 1].copy()
        crop_h, crop_w = crop.shape[:2]
        # Scale up to at least 200px tall
        scale = max(1, min(6, 200 // max(1, crop_h)))
        if scale > 1:
            import cv2
            crop = cv2.resize(crop, (crop_w * scale, crop_h * scale), interpolation=cv2.INTER_NEAREST)
        zh, zw = crop.shape[:2]
        # Place zoomed inset at bottom-right corner
        zx = total_w - zw - 20
        zy = total_h - zh - 40
        if zx > img_r + 10 and zy > img_t:
            # Draw border
            canvas[zy - 2:zy + zh + 2, zx - 2:zx + zw + 2] = np.array([255, 255, 255], dtype=np.uint8)
            canvas[zy:zy + zh, zx:zx + zw] = crop
            _draw_string(canvas, zx, zy - 14, "ZOOMED PATH VIEW", np.array([255, 255, 0], dtype=np.uint8), scale=1)
            # Draw box on main image showing zoom area
            for b in range(2):
                y1 = img_t + r_min - b
                y2 = img_t + r_max + b
                x1 = img_l + c_min - b
                x2 = img_l + c_max + b
                if y1 >= 0 and y2 < total_h and x1 >= 0 and x2 < total_w:
                    canvas[y1, x1:x2] = np.array([255, 255, 0], dtype=np.uint8)
                    canvas[y2, x1:x2] = np.array([255, 255, 0], dtype=np.uint8)
                    canvas[y1:y2, x1] = np.array([255, 255, 0], dtype=np.uint8)
                    canvas[y1:y2, x2] = np.array([255, 255, 0], dtype=np.uint8)

    # Lat/Lon grid
    if geometry is not None:
        lat_top = float(geometry.lat_grid[0, 0])
        lat_bot = float(geometry.lat_grid[-1, 0])
        lon_left = float(geometry.lon_grid[0, 0])
        lon_right = float(geometry.lon_grid[0, -1])
        n_lat = min(8, max(2, rows // 80))
        n_lon = min(10, max(2, cols // 80))
        for i in range(n_lat + 1):
            frac = i / n_lat
            lat_val = lat_top + frac * (lat_bot - lat_top)
            y = img_t + int(i * rows / n_lat)
            _draw_string(canvas, 2, y - 3, f"{lat_val:.1f}", tc, scale=1)
        for i in range(n_lon + 1):
            frac = i / n_lon
            lon_val = lon_left + frac * (lon_right - lon_left)
            x = img_l + int(i * cols / n_lon)
            label = f"{lon_val:.1f}"
            _draw_string(canvas, max(0, x - len(label) * 2), img_t - 18, label, tc, scale=1)

    write_png(Path(out_dir) / "06_rover_traverse_map.png", canvas)


def save_illumination_map(
    out_dir: str | Path,
    illumination: np.ndarray,
    psr_mask: np.ndarray | None,
    geometry: GeometryGrid | None,
) -> None:
    """Illumination heatmap: 0=shadow (blue), 1=full sun (yellow/white)."""
    rows, cols = illumination.shape

    # Color map: 0=dark blue (shadow) -> 0.5=orange -> 1.0=bright yellow (full sun)
    illum_norm = np.clip(illumination, 0, 1)
    rgb = np.zeros((rows, cols, 3), dtype=np.uint8)
    # Shadow: deep blue
    rgb[:, :, 0] = np.clip(illum_norm * 80, 0, 80).astype(np.uint8)
    rgb[:, :, 1] = np.clip(illum_norm * 200, 0, 200).astype(np.uint8)
    rgb[:, :, 2] = np.clip(100 + illum_norm * 155, 0, 255).astype(np.uint8)

    # PSR boundary overlay
    if psr_mask is not None and psr_mask.shape == (rows, cols):
        psr_boundary = _compute_boundary(psr_mask)
        rgb[psr_boundary] = np.array([255, 255, 255], dtype=np.uint8)

    margin_left = 90
    margin_top = 100
    margin_right = 15
    margin_bot = 25
    total_h = margin_top + rows + margin_bot
    total_w = margin_left + cols + margin_right
    canvas = np.full((total_h, total_w, 3), 255, dtype=np.uint8)
    canvas[margin_top:margin_top + rows, margin_left:margin_left + cols] = rgb

    tc = np.array([30, 30, 30], dtype=np.uint8)
    img_t, img_b = margin_top, margin_top + rows
    img_l, img_r = margin_left, margin_left + cols

    bc = np.array([60, 60, 60], dtype=np.uint8)
    canvas[img_t - 1:img_b + 1, img_l - 1] = bc
    canvas[img_t - 1:img_b + 1, img_r] = bc
    canvas[img_t - 1, img_l:img_r] = bc
    canvas[img_b, img_l:img_r] = bc

    # Title
    _draw_string(canvas, img_l + 10, 6, "SOLAR ILLUMINATION MAP (AVGVISIB)", np.array([180, 30, 30], dtype=np.uint8), scale=2)

    # Legend bar
    bar_x = img_l + cols - 200
    bar_y = img_t + 10
    for i in range(200):
        val = i / 199.0
        r = int(np.clip(val * 80, 0, 80))
        g = int(np.clip(val * 200, 0, 200))
        b = int(np.clip(100 + val * 155, 0, 255))
        canvas[bar_y:bar_y + 15, bar_x + i] = np.array([r, g, b], dtype=np.uint8)
    _draw_string(canvas, bar_x - 20, bar_y + 18, "0", tc, scale=1)
    _draw_string(canvas, bar_x + 200, bar_y + 18, "1.0", tc, scale=1)
    _draw_string(canvas, bar_x + 80, bar_y - 12, "ILLUMINATION", tc, scale=1)

    # Lat/Lon grid
    if geometry is not None:
        lat_top = float(geometry.lat_grid[0, 0])
        lat_bot = float(geometry.lat_grid[-1, 0])
        lon_left = float(geometry.lon_grid[0, 0])
        lon_right = float(geometry.lon_grid[0, -1])
        n_lat = min(8, max(2, rows // 80))
        n_lon = min(10, max(2, cols // 80))
        for i in range(n_lat + 1):
            frac = i / n_lat
            lat_val = lat_top + frac * (lat_bot - lat_top)
            y = img_t + int(i * rows / n_lat)
            _draw_string(canvas, 2, y - 3, f"{lat_val:.1f}", tc, scale=1)
        for i in range(n_lon + 1):
            frac = i / n_lon
            lon_val = lon_left + frac * (lon_right - lon_left)
            x = img_l + int(i * cols / n_lon)
            label = f"{lon_val:.1f}"
            _draw_string(canvas, max(0, x - len(label) * 2), img_t - 18, label, tc, scale=1)

    write_png(Path(out_dir) / "07_illumination_map.png", canvas)


def _compute_boundary(mask: np.ndarray) -> np.ndarray:
    """Compute boundary pixels of a boolean mask using neighbor check."""
    rows, cols = mask.shape
    boundary = np.zeros((rows, cols), dtype=bool)
    for r in range(1, rows - 1):
        for c in range(1, cols - 1):
            if mask[r, c]:
                if not (mask[r-1, c] and mask[r+1, c] and
                        mask[r, c-1] and mask[r, c+1]):
                    boundary[r, c] = True
    return boundary


def save_dsc_map(
    out_dir: str | Path,
    psr_mask: np.ndarray,
    dpsr_mask: np.ndarray | None,
    dsc_craters: list,
    cpr: np.ndarray,
    geometry: GeometryGrid | None,
) -> None:
    """DSC overlay map: PSR (gray), DPSR (cyan), DSCs (red circles)."""
    rows, cols = psr_mask.shape
    rgb = np.zeros((rows, cols, 3), dtype=np.uint8)

    # Background: dark
    rgb[:] = np.array([20, 20, 30], dtype=np.uint8)

    # PSR regions: medium gray
    rgb[psr_mask] = np.array([80, 80, 90], dtype=np.uint8)

    # DPSR regions: cyan
    if dpsr_mask is not None and dpsr_mask.shape == (rows, cols):
        rgb[dpsr_mask] = np.array([0, 200, 220], dtype=np.uint8)

    # CPR > 1 ice candidates: orange dots
    ice_mask = (cpr > 1.0) & np.isfinite(cpr)
    rgb[ice_mask] = np.array([255, 140, 0], dtype=np.uint8)

    # DSC circles: red
    for dsc in dsc_craters:
        r, c = dsc.center_row, dsc.center_col
        radius_px = max(3, int(dsc.diameter_m / (2 * 25.0)))  # approximate
        for dr in range(-radius_px, radius_px + 1):
            for dc in range(-radius_px, radius_px + 1):
                if dr*dr + dc*dc <= radius_px*radius_px:
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < rows and 0 <= cc < cols:
                        if abs(dr*dr + dc*dc - radius_px*radius_px) < radius_px * 2:
                            rgb[rr, cc] = np.array([220, 40, 40], dtype=np.uint8)
        # Center dot
        if 0 <= r < rows and 0 <= c < cols:
            rgb[r, c] = np.array([255, 255, 0], dtype=np.uint8)

    margin_left = 90
    margin_top = 100
    margin_right = 15
    margin_bot = 25
    total_h = margin_top + rows + margin_bot
    total_w = margin_left + cols + margin_right
    canvas = np.full((total_h, total_w, 3), 255, dtype=np.uint8)
    canvas[margin_top:margin_top + rows, margin_left:margin_left + cols] = rgb

    tc = np.array([30, 30, 30], dtype=np.uint8)
    img_t, img_b = margin_top, margin_top + rows
    img_l, img_r = margin_left, margin_left + cols

    bc = np.array([60, 60, 60], dtype=np.uint8)
    canvas[img_t - 1:img_b + 1, img_l - 1] = bc
    canvas[img_t - 1:img_b + 1, img_r] = bc
    canvas[img_t - 1, img_l:img_r] = bc
    canvas[img_b, img_l:img_r] = bc

    # Title
    _draw_string(canvas, img_l + 10, 6, "DOUBLY SHADOWED CRATER MAP", np.array([180, 30, 30], dtype=np.uint8), scale=2)

    # Legend
    legend_y = img_t + 10
    legend_items = [
        (np.array([80, 80, 90], dtype=np.uint8), "PSR"),
        (np.array([0, 200, 220], dtype=np.uint8), "DPSR"),
        (np.array([255, 140, 0], dtype=np.uint8), "Ice (CPR>1)"),
        (np.array([220, 40, 40], dtype=np.uint8), "DSC boundary"),
    ]
    for i, (color, label) in enumerate(legend_items):
        y = legend_y + i * 18
        canvas[y:y+12, img_r - 180:img_r - 165] = color
        _draw_string(canvas, img_r - 160, y + 2, label, tc, scale=1)

    # DSC count
    n_dsc = len(dsc_craters)
    n_dpsr = int(dpsr_mask.sum()) if dpsr_mask is not None else 0
    _draw_string(canvas, img_l + 10, img_b + 8, "DSCs: %d | DPSR pixels: %d" % (n_dsc, n_dpsr), tc, scale=1)

    # Lat/Lon grid
    if geometry is not None:
        lat_top = float(geometry.lat_grid[0, 0])
        lat_bot = float(geometry.lat_grid[-1, 0])
        lon_left = float(geometry.lon_grid[0, 0])
        lon_right = float(geometry.lon_grid[0, -1])
        n_lat = min(8, max(2, rows // 80))
        n_lon = min(10, max(2, cols // 80))
        for i in range(n_lat + 1):
            frac = i / n_lat
            lat_val = lat_top + frac * (lat_bot - lat_top)
            y = img_t + int(i * rows / n_lat)
            _draw_string(canvas, 2, y - 3, f"{lat_val:.1f}", tc, scale=1)
        for i in range(n_lon + 1):
            frac = i / n_lon
            lon_val = lon_left + frac * (lon_right - lon_left)
            x = img_l + int(i * cols / n_lon)
            label = f"{lon_val:.1f}"
            _draw_string(canvas, max(0, x - len(label) * 2), img_t - 18, label, tc, scale=1)

    write_png(Path(out_dir) / "08_dsc_map.png", canvas)
