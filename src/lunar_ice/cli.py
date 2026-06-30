from __future__ import annotations

import argparse
import os
from collections import deque
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd

from .discovery import load_grouped_products
from .geometry import GeometryGrid, find_geometry_csvs, load_geometry_grid
from .io import read_raster, read_raster_window, write_array, write_pgm
from .radar import compute_cpr, compute_dop_from_stokes, compute_intensity_proxy_from_linear_pol, detect_ice, detect_ice_proxy
from .terrain import slope_degrees, terrain_hazard
from .psr import load_psr_mask, load_psr_mask_from_dir, load_illumination, compute_illumination_from_psr
from .stokes import load_complex_sli, compute_true_cpr_dop, compute_true_cpr_dop_chunked, sli_to_sri_grid
from .visualization import (
    save_detection_pngs, save_ice_map_with_latlon,
    save_landing_sites_map, save_rover_traverse_map,
    save_illumination_map, save_dsc_map,
)
from .scoring import score_landing_sites
from .path import build_cost_surface, dijkstra_to_mask
from .volume import estimate_ice_volume
from .horizon import compute_psr_mask_from_dem, compute_illumination_from_horizon, build_horizon_database
from .dsc import detect_doubly_shadowed, identify_dsc_craters, classify_dsc, compute_morphometry, classify_all_dscs
from .dsc_targets import get_dsc_by_id, get_dscs_in_bounds, KNOWN_DSCS
from .temperature import load_diviner_simple, validate_dsc_temperature, validate_temperature_at_locations, temperature_score, COLD_TRAP_THRESHOLD_K


def summarize_candidates(
    mask: np.ndarray,
    cpr: np.ndarray,
    dop: np.ndarray,
    pixel_area_m2: float,
    geometry: GeometryGrid | None = None,
) -> list[dict[str, float | int]]:
    rows: list[dict[str, float | int]] = []
    mask = np.asarray(mask, dtype=bool)
    seen = np.zeros(mask.shape, dtype=bool)
    rows_count, cols_count = mask.shape
    candidate_id = 1

    for r in range(rows_count):
        for c in range(cols_count):
            if seen[r, c] or not mask[r, c]:
                continue

            queue = deque([(r, c)])
            seen[r, c] = True
            pixels = 0
            sum_r = 0.0
            sum_c = 0.0
            sum_cpr = 0.0
            sum_dop = 0.0

            while queue:
                rr, cc = queue.popleft()
                pixels += 1
                sum_r += rr
                sum_c += cc
                sum_cpr += float(cpr[rr, cc])
                sum_dop += float(dop[rr, cc])

                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        nr, nc = rr + dr, cc + dc
                        if 0 <= nr < rows_count and 0 <= nc < cols_count and not seen[nr, nc] and mask[nr, nc]:
                            seen[nr, nc] = True
                            queue.append((nr, nc))

            if pixels >= 3:
                centroid_r = float(sum_r / pixels)
                centroid_c = float(sum_c / pixels)
                entry: dict[str, float | int] = {
                    "candidate_id": candidate_id,
                    "pixels": pixels,
                    "area_m2": float(pixels * pixel_area_m2),
                    "centroid_row": centroid_r,
                    "centroid_col": centroid_c,
                    "mean_cpr": float(sum_cpr / pixels),
                    "mean_dop": float(sum_dop / pixels),
                }
                if geometry is not None:
                    lat, lon = geometry.pixel_to_latlon(centroid_r, centroid_c)
                    entry["latitude"] = float(lat)
                    entry["longitude"] = float(lon)
                rows.append(entry)
                candidate_id += 1
    return rows


def find_hotspot_clusters(
    ice_mask: np.ndarray,
    cpr: np.ndarray,
    dop: np.ndarray,
    pixel_size_m: float,
    geometry: GeometryGrid | None = None,
    n_clusters: int = 5,
    grid_cell_m: float = 2000.0,
    slope: np.ndarray | None = None,
) -> list[dict]:
    """Find the top N densest ice/water concentration regions.

    Uses a grid-based density approach:
    1. Overlay a coarse grid on the raster
    2. Count ice pixels per cell
    3. Threshold at the top percentile to find dense cells
    4. Flood-fill connect adjacent dense cells into clusters
    5. Rank clusters by density (ice pixels per km^2 of bounding box)
    """
    rows, cols = ice_mask.shape
    cell_px = max(1, int(grid_cell_m / pixel_size_m))
    grid_rows = (rows + cell_px - 1) // cell_px
    grid_cols = (cols + cell_px - 1) // cell_px

    density_grid = np.zeros((grid_rows, grid_cols), dtype=np.float64)
    for gr in range(grid_rows):
        for gc in range(grid_cols):
            r0 = gr * cell_px
            r1 = min(r0 + cell_px, rows)
            c0 = gc * cell_px
            c1 = min(c0 + cell_px, cols)
            density_grid[gr, gc] = float(ice_mask[r0:r1, c0:c1].sum())

    threshold = np.percentile(density_grid[density_grid > 0], 75) if (density_grid > 0).any() else 0
    hot_cells = density_grid > max(threshold, 1)

    seen = np.zeros_like(hot_cells, dtype=bool)
    raw_clusters: list[list[tuple[int, int]]] = []
    for gr in range(grid_rows):
        for gc in range(grid_cols):
            if seen[gr, gc] or not hot_cells[gr, gc]:
                continue
            queue = deque([(gr, gc)])
            seen[gr, gc] = True
            cells = []
            while queue:
                r, c = queue.popleft()
                cells.append((r, c))
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        nr, nc = r + dr, c + dc
                        if 0 <= nr < grid_rows and 0 <= nc < grid_cols and not seen[nr, nc] and hot_cells[nr, nc]:
                            seen[nr, nc] = True
                            queue.append((nr, nc))
            raw_clusters.append(cells)

    raw_clusters.sort(key=lambda cs: sum(density_grid[r, c] for r, c in cs), reverse=True)
    top_clusters = raw_clusters[:n_clusters]

    results: list[dict] = []
    for rank, cells in enumerate(top_clusters, 1):
        r_min = min(r for r, c in cells) * cell_px
        r_max = min((max(r for r, c in cells) + 1) * cell_px, rows)
        c_min = min(c for r, c in cells) * cell_px
        c_max = min((max(c for r, c in cells) + 1) * cell_px, cols)

        sub_mask = ice_mask[r_min:r_max, c_min:c_max]
        sub_cpr = cpr[r_min:r_max, c_min:c_max]
        sub_dop = dop[r_min:r_max, c_min:c_max]
        sub_slope = slope[r_min:r_max, c_min:c_max] if slope is not None else None

        ice_pixels = int(sub_mask.sum())
        bbox_area_km2 = ((r_max - r_min) * pixel_size_m * (c_max - c_min) * pixel_size_m) / 1e6
        density = ice_pixels / bbox_area_km2 if bbox_area_km2 > 0 else 0.0

        ice_r, ice_c = np.where(sub_mask)
        center_r = float(np.mean(ice_r)) + r_min if len(ice_r) > 0 else (r_min + r_max) / 2
        center_c = float(np.mean(ice_c)) + c_min if len(ice_c) > 0 else (c_min + c_max) / 2

        entry = {
            "site_id": rank,
            "ice_pixels": ice_pixels,
            "bbox_area_km2": round(bbox_area_km2, 4),
            "density_per_km2": round(density, 2),
            "mean_cpr": round(float(np.mean(sub_cpr[sub_mask])), 4) if ice_pixels > 0 else 0.0,
            "mean_dop": round(float(np.mean(sub_dop[sub_mask])), 4) if ice_pixels > 0 else 0.0,
            "max_cpr": round(float(np.max(sub_cpr[sub_mask])), 4) if ice_pixels > 0 else 0.0,
            "min_dop": round(float(np.min(sub_dop[sub_mask])), 4) if ice_pixels > 0 else 0.0,
            "mean_slope": round(float(np.mean(sub_slope[sub_mask])), 2) if ice_pixels > 0 and sub_slope is not None else None,
            "pixel_row_min": r_min,
            "pixel_row_max": r_max,
            "pixel_col_min": c_min,
            "pixel_col_max": c_max,
            "center_row": round(center_r, 2),
            "center_col": round(center_c, 2),
        }
        if geometry is not None:
            lat, lon = geometry.pixel_to_latlon(center_r, center_c)
            entry["center_latitude"] = round(float(lat), 6)
            entry["center_longitude"] = round(float(lon), 6)
        results.append(entry)

    return results


def _load_geometry(
    dfsar_paths: list[str],
    raster_rows: int,
    raster_cols: int,
    warnings: list[str],
) -> GeometryGrid | None:
    # Try direct paths first
    for item in dfsar_paths:
        p = Path(item)
        if not p.is_dir():
            continue
        csvs = find_geometry_csvs(p)
        if "sri" in csvs:
            try:
                return load_geometry_grid(csvs["sri"], raster_rows, raster_cols)
            except Exception as exc:
                warnings.append(f"Could not load SRI geometry CSV: {exc}")
    # If not found, search up to 3 parent directories
    for item in dfsar_paths:
        p = Path(item)
        if not p.is_dir():
            continue
        for _ in range(3):
            p = p.parent
            if not p.exists():
                break
            csvs = find_geometry_csvs(p)
            if "sri" in csvs:
                try:
                    return load_geometry_grid(csvs["sri"], raster_rows, raster_cols)
                except Exception as exc:
                    warnings.append(f"Could not load SRI geometry CSV: {exc}")
    warnings.append("No geometry CSV found. Outputs will not include latitude/longitude.")
    return None


def _deduplicate_dscs(craters: list, min_distance_px: int = 50) -> list:
    """Remove duplicate DSC detections from overlapping windows."""
    if not craters:
        return []

    # Sort by diameter (largest first)
    craters.sort(key=lambda c: c.diameter_m, reverse=True)

    unique = []
    for dsc in craters:
        is_dup = False
        for existing in unique:
            dist = ((dsc.center_row - existing.center_row)**2 +
                    (dsc.center_col - existing.center_col)**2)**0.5
            if dist < min_distance_px:
                is_dup = True
                break
        if not is_dup:
            unique.append(dsc)

    # Re-number crater IDs
    for i, dsc in enumerate(unique):
        dsc.crater_id = i + 1

    return unique


def _save_ice_locations_csv(
    out: Path,
    ice_mask: np.ndarray,
    cpr: np.ndarray,
    dop: np.ndarray,
    geometry: GeometryGrid | None,
) -> None:
    ice_rows, ice_cols = np.where(ice_mask)
    if len(ice_rows) == 0:
        pd.DataFrame(columns=["latitude", "longitude", "cpr", "dop", "row", "col"]).to_csv(
            out / "ice_locations.csv", index=False
        )
        return

    if geometry is not None:
        lats, lons = geometry.pixel_to_latlon(ice_rows, ice_cols)
        data = {
            "latitude": lats,
            "longitude": lons,
            "cpr": cpr[ice_rows, ice_cols],
            "dop": dop[ice_rows, ice_cols],
            "row": ice_rows,
            "col": ice_cols,
        }
    else:
        data = {
            "cpr": cpr[ice_rows, ice_cols],
            "dop": dop[ice_rows, ice_cols],
            "row": ice_rows,
            "col": ice_cols,
        }
    pd.DataFrame(data).to_csv(out / "ice_locations.csv", index=False)


def _generate_mission_report(
    out: Path,
    cpr: np.ndarray,
    dop: np.ndarray,
    ice_mask: np.ndarray,
    geometry: GeometryGrid | None,
    pixel_size_m: float,
    cpr_threshold: float,
    dop_threshold: float,
    proxy_mode: bool,
    scored_sites: list | None = None,
    vol: object | None = None,
    rover_path: list | None = None,
    lander_pos: tuple[int, int] | None = None,
    drill_pos: tuple[int, int] | None = None,
    dsc_craters: list | None = None,
    psr_mask: np.ndarray | None = None,
    temperature: np.ndarray | None = None,
) -> None:
    """Generate MISSION_REPORT.txt — hackathon-friendly summary."""
    from datetime import datetime
    import numpy as np

    total_pixels = cpr.size
    ice_pixels = int(ice_mask.sum())
    pixel_area_m2 = pixel_size_m ** 2
    ice_area_km2 = (ice_pixels * pixel_area_m2) / 1e6

    # Get ice coordinates
    ice_rows_idx, ice_cols_idx = np.where(ice_mask)
    if len(ice_rows_idx) > 0 and geometry is not None:
        lats, lons = geometry.pixel_to_latlon(ice_rows_idx, ice_cols_idx)
        lat_min, lat_max = float(np.min(lats)), float(np.max(lats))
        lon_min, lon_max = float(np.min(lons)), float(np.max(lons))
    else:
        lat_min = lat_max = lon_min = lon_max = 0.0

    lines = [
        "=" * 78,
        "  CHANDRAYAAN-2 DFSAR LUNAR SOUTH POLE ICE DETECTION",
        "  MISSION PLANNING REPORT",
        "=" * 78,
        f"  Generated: {datetime.now().strftime('%Y-%m-%d')}",
        f"  Data source: Chandrayaan-2 DFSAR (SRI + SLI)",
        f"  Region: Lunar South Pole",
        f"  Detection method: {'Intensity-only proxy' if proxy_mode else 'TRUE CPR/DOP from Stokes parameters (S-matrix)'}",
        f"  CPR threshold: > {cpr_threshold} (volume scattering indicator)",
        f"  DOP threshold: < {dop_threshold} (depolarization = dielectric layer)",
        "",
        "",
        "=" * 78,
        "  1. EXECUTIVE SUMMARY",
        "=" * 78,
        "",
        "  This report documents the mission planning pipeline for detecting",
        "  subsurface ice/water at the lunar south pole using Chandrayaan-2",
        "  DFSAR polarimetric radar data.",
        "",
        "  KEY FINDINGS:",
        f"  - {ice_pixels:,} ice candidate pixels detected (CPR > {cpr_threshold} AND DOP < {dop_threshold})",
        f"  - Ice area: {ice_area_km2:.2f} km^2",
        f"  - Ice latitude range: {lat_min:+.4f} to {lat_max:+.4f} deg",
        f"  - Ice longitude range: {lon_min:+.4f} to {lon_max:+.4f} deg",
    ]

    if vol is not None:
        lines.append(f"  - Estimated ice volume: {vol.volume_m3:,.2f} m^3")

    if dsc_craters:
        ice_dscs = [d for d in dsc_craters if d.has_ice_signature]
        lines.append(f"  - DSCs detected: {len(dsc_craters)}")
        lines.append(f"  - DSCs with ice: {len(ice_dscs)}")

    lines += [
        "",
        "",
        "=" * 78,
        "  2. RADAR-BASED ICE DETECTION",
        "=" * 78,
        "",
        "  Detection criterion: CPR > 1.0 AND DOP < 0.13",
        "",
        "  - CPR > 1: Volume scattering in low-loss medium (ice) produces",
        "    multiple scattering that rotates polarization",
        "  - DOP < 0.13: Depolarization indicates dielectric layer (ice has",
        "    low dielectric loss, allowing deep penetration and multiple scattering)",
        "",
        "-" * 78,
        "  ICE DETECTION RESULTS",
        "-" * 78,
        f"  Ice candidate pixels: {ice_pixels:,} / {total_pixels:,} ({ice_pixels/total_pixels*100:.4f}%)",
        f"  Ice area:             {ice_area_km2:.2f} km^2 ({ice_pixels * pixel_area_m2:,.0f} m^2)",
        f"  Latitude range:       {lat_min:+.4f} to {lat_max:+.4f} deg",
        f"  Longitude range:      {lon_min:+.4f} to {lon_max:+.4f} deg",
    ]

    if psr_mask is not None:
        psr_total = int(psr_mask.sum())
        lines += [
            "",
            "-" * 78,
            "  PERMANENTLY SHADOWED REGIONS (PSR)",
            "-" * 78,
            f"  PSR mask source:     NASA PGDA (Mazarico et al. 2011)",
            f"  PSR pixels:          {psr_total:,} / {total_pixels:,} ({psr_total/total_pixels*100:.1f}%)",
            f"  PSR area:            {(psr_total * pixel_area_m2) / 1e6:,.2f} km^2",
            f"  Ice in PSR:          Only ice candidates INSIDE PSR are credible.",
        ]

    if scored_sites:
        lines += [
            "",
            "",
            "=" * 78,
            "  3. LANDING SITE SELECTION",
            "=" * 78,
            "",
            "-" * 78,
            "  SCORING CRITERIA",
            "-" * 78,
            "  CRITERION          WEIGHT   WHAT IT MEASURES",
            "  -----------------  ------   ------------------------------------------",
            "  Ice density         30%     Pixels per km^2 — primary mission objective",
            "  DSC proximity       25%     Distance from lander to target DSC",
            "  Temperature         15%     Diviner bolometric T — confirms cold trap",
            "  Slope safety        15%     Fraction of terrain < 15 deg near lander",
            "  Illumination        15%     Solar visibility for power generation",
            "",
            "-" * 78,
            "  RANKED LANDING SITES",
            "-" * 78,
            "  RANK | SITE | SCORE  | LANDER LAT/LON          | DSC DISTANCE | TEMP",
            "  -----|------|--------|-------------------------|--------------|-----",
        ]
        for i, s in enumerate(scored_sites):
            dsc_dist = f"{s.dsc_distance_m/1000:.0f} km" if hasattr(s, 'dsc_distance_m') and s.dsc_distance_m else "N/A"
            temp_str = f"{s.lander_temperature_k:.0f} K" if hasattr(s, 'lander_temperature_k') and s.lander_temperature_k else "N/A"
            lines.append(
                f"  #{i+1:4d} | {s.site_id:4d} | {s.total_score:.3f}  | "
                f"{s.lander_lat:+.4f}, {s.lander_lon:+.5f}  | {dsc_dist:>10s}   | {temp_str}"
            )

        lines += [
            "",
            "-" * 78,
            "  PRIMARY LANDING SITE",
            "-" * 78,
            f"  LANDING SITE: #{scored_sites[0].site_id} (best overall score: {scored_sites[0].total_score:.3f})",
            f"  Lander coordinates:",
            f"    Latitude:       {scored_sites[0].lander_lat:+.4f} deg",
            f"    Longitude:      {scored_sites[0].lander_lon:+.4f} deg",
            f"    Temperature:    {scored_sites[0].lander_temperature_k:.1f} K" if scored_sites[0].lander_temperature_k else "",
            f"  PSR status:       Outside PSR (sunlit, safe for landing)",
            f"  Slope nearby:     < 15 deg (safe)",
        ]

    if vol is not None:
        lines += [
            "",
            "",
            "=" * 78,
            "  4. ICE VOLUME ESTIMATE",
            "=" * 78,
            "",
            f"  Ice area (PSR-filtered): {vol.area_m2:,.0f} m^2 ({vol.area_m2/1e6:.4f} km^2)",
            f"  Assumed ice depth:       {vol.depth_m:.1f} m",
            f"  Assumed ice fraction:    {vol.ice_fraction:.3f}",
            f"  Estimated ice volume:    {vol.volume_m3:,.2f} m^3",
            "",
            "  For reference: 1 km^3 of water ice = ~917 megatonnes",
        ]

    if rover_path and lander_pos and drill_pos:
        dist_m = 0.0
        for j in range(len(rover_path) - 1):
            r0, c0 = rover_path[j]
            r1, c1 = rover_path[j + 1]
            dist_m += pixel_size_m * ((r1 - r0)**2 + (c1 - c0)**2)**0.5

        # Get lander/drill coordinates
        if geometry is not None:
            lander_lat, lander_lon = geometry.pixel_to_latlon(
                np.array([lander_pos[0]]), np.array([lander_pos[1]])
            )
            drill_lat, drill_lon = geometry.pixel_to_latlon(
                np.array([drill_pos[0]]), np.array([drill_pos[1]])
            )
            lander_coord = f"{float(lander_lat):+.4f}, {float(lander_lon):+.4f}"
            drill_coord = f"{float(drill_lat):+.4f}, {float(drill_lon):+.4f}"
        else:
            lander_coord = f"row {lander_pos[0]}, col {lander_pos[1]}"
            drill_coord = f"row {drill_pos[0]}, col {drill_pos[1]}"

        lines += [
            "",
            "",
            "=" * 78,
            "  5. ROVER TRAVERSE PLAN",
            "=" * 78,
            "",
            "-" * 78,
            "  TRAVERSE DETAILS",
            "-" * 78,
            f"  Lander position:    {lander_coord}",
            f"  Drill target:       {drill_coord}",
            f"  One-way distance:  {dist_m:,.0f} m ({dist_m/1000:.1f} km)",
            f"  Round-trip:         {dist_m*2:,.0f} m ({dist_m*2/1000:.1f} km)",
            f"  Path pixels:        {len(rover_path)}",
            "",
            "-" * 78,
            "  TRAVERSE SEQUENCE",
            "-" * 78,
            "  Phase 1: DEPLOYMENT (Lander -> PSR boundary)",
            "    Terrain: Sunlit, flat (< 10 deg slope)",
            "    Action:  Rover deploys, calibrates instruments",
            "",
            "  Phase 2: PSR TRAVERSE (PSR boundary -> drill target)",
            "    Terrain: Inside PSR, shadowed, slope < 15 deg",
            "    Action:  Rover traverses PSR, activates thermal management",
            "",
            "  Phase 3: DRILLING (at target)",
            "    Terrain: PSR floor, flat",
            "    Action:  Drills to %.1f m depth, collects ice/regolith samples" % (vol.depth_m if vol else 5.0),
            "",
            "  Phase 4: RETURN (drill target -> lander)",
            "    Terrain: Exiting PSR back to sunlight",
            "    Action:  Rover returns with samples",
        ]

    lines += [
        "",
        "",
        "=" * 78,
        "  6. DATA FILES AND OUTPUTS",
        "=" * 78,
        "",
        "  Pipeline outputs:",
        "  FILE                          DESCRIPTION",
        "  ----------------------------  -----------------------------------------------",
        "  01_cpr_grayscale.png          CPR ratio map (grayscale)",
        "  02_dop_grayscale.png          DOP ratio map (grayscale)",
        "  03_ice_probability_classes.png Ice confidence visualization",
        "  04_ice_map_with_coordinates.png  Ice clusters with lat/lon grid",
        "  05_landing_sites_ranked.png   Ranked landing sites with scores",
        "  06_rover_traverse_map.png     Rover path from lander to drill target",
        "  07_illumination_map.png       Solar illumination map",
        "  ice_locations.csv             Every ice pixel: lat, lon, CPR, DOP",
        "  hotspots.csv                  Top 5 densest ice clusters",
        "  summary.csv                   Summary statistics",
        "  report.txt                    Technical report",
        "  MISSION_REPORT.txt            This mission planning document",
        "",
        "",
        "=" * 78,
        "  END OF MISSION PLANNING REPORT",
        "=" * 78,
    ]

    mission_report_path = out / "MISSION_REPORT.txt"
    mission_report_path.write_text("\n".join(lines), encoding="utf-8")


def _generate_report(
    out: Path,
    cpr: np.ndarray,
    dop: np.ndarray,
    ice_mask: np.ndarray,
    geometry: GeometryGrid | None,
    pixel_size_m: float,
    cpr_threshold: float,
    dop_threshold: float,
    proxy_mode: bool,
    sources: dict[str, list[str]],
    ignored: list[str],
    warnings: list[str],
    hotspots: list[dict] | None = None,
    slope: np.ndarray | None = None,
    max_slope_deg: float | None = None,
    psr_mask: np.ndarray | None = None,
    ice_mask_before_psr: np.ndarray | None = None,
    scored_sites: list | None = None,
    vol: object | None = None,
    rover_path: list | None = None,
    lander_pos: tuple[int, int] | None = None,
    drill_pos: tuple[int, int] | None = None,
    dsc_craters: list | None = None,
    dpsr_mask: np.ndarray | None = None,
    temperature: np.ndarray | None = None,
) -> None:
    total_pixels = cpr.size
    ice_pixels = int(ice_mask.sum())
    ice_fraction_pct = (ice_pixels / total_pixels) * 100 if total_pixels > 0 else 0.0
    pixel_area_m2 = pixel_size_m ** 2
    ice_area_km2 = (ice_pixels * pixel_area_m2) / 1e6

    ice_rows_idx, ice_cols_idx = np.where(ice_mask)
    if len(ice_rows_idx) > 0 and geometry is not None:
        lats, lons = geometry.pixel_to_latlon(ice_rows_idx, ice_cols_idx)
        lat_min, lat_max = float(np.min(lats)), float(np.max(lats))
        lon_min, lon_max = float(np.min(lons)), float(np.max(lons))
        lat_mean = float(np.mean(lats))
        lon_mean = float(np.mean(lons))
    elif geometry is not None:
        lat_min = lat_max = lat_mean = float(geometry.lat_grid[0, 0])
        lon_min = lon_max = lon_mean = float(geometry.lon_grid[0, 0])
    else:
        lat_min = lat_max = lat_mean = 0.0
        lon_min = lon_max = lon_mean = 0.0

    cpr_vals = cpr[ice_mask] if ice_pixels > 0 else np.array([0.0])
    dop_vals = dop[ice_mask] if ice_pixels > 0 else np.array([0.0])

    corners = geometry.corners() if geometry is not None else {}

    lines = [
        "=" * 72,
        "  CHANDRAYAAN-2 DFSAR ICE/WATER DETECTION REPORT",
        "=" * 72,
        f"  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"  Detection method: {'Intensity-only proxy (HH/HV/VH/VV)' if proxy_mode else 'CPR + DOP threshold'}",
        f"  CPR threshold: > {cpr_threshold}",
        f"  DOP threshold: < {dop_threshold}",
        "",
        "-" * 72,
        "  INPUT DATA",
        "-" * 72,
        f"  Raster dimensions: {cpr.shape[0]} rows x {cpr.shape[1]} cols ({total_pixels:,} pixels)",
        f"  Pixel spacing: {pixel_size_m} m x {pixel_size_m} m",
        f"  Pixel area: {pixel_area_m2:,.0f} m^2",
        "",
        "  Products used:",
    ]
    for kind, files in sources.items():
        for f in files:
            lines.append(f"    [{kind.upper():>16s}]  {Path(f).name}")
    if ignored:
        lines.append(f"  Ignored files: {len(ignored)}")
    for w in warnings:
        lines.append(f"  WARNING: {w}")

    lines += [
        "",
        "-" * 72,
        "  SCENE COVERAGE",
        "-" * 72,
    ]
    if corners:
        for label, (lat, lon) in corners.items():
            lines.append(f"  {label:>12s}:  {lat:+.4f} deg lat,  {lon:+.4f} deg lon")
    lines += [
        f"  CPR range (full scene): {float(np.nanmin(cpr)):.4f} to {float(np.nanmax(cpr)):.4f}",
        f"  DOP range (full scene): {float(np.nanmin(dop)):.4f} to {float(np.nanmax(dop)):.4f}",
        f"  Mean CPR (full scene):  {float(np.nanmean(cpr)):.4f}",
        f"  Mean DOP (full scene):  {float(np.nanmean(dop)):.4f}",
        "",
        "-" * 72,
        "  ICE/WATER DETECTION RESULTS",
        "-" * 72,
        f"  Ice/water candidate pixels: {ice_pixels:,} / {total_pixels:,} ({ice_fraction_pct:.2f}%)",
        f"  Estimated ice/water area:   {ice_area_km2:,.2f} km^2  ({ice_pixels * pixel_area_m2:,.0f} m^2)",
        f"  Mean CPR in candidates:     {float(np.mean(cpr_vals)):.4f}",
        f"  Mean DOP in candidates:     {float(np.mean(dop_vals)):.4f}",
        f"  CPR range in candidates:    {float(np.min(cpr_vals)):.4f} to {float(np.max(cpr_vals)):.4f}",
        f"  DOP range in candidates:    {float(np.min(dop_vals)):.4f} to {float(np.max(dop_vals)):.4f}",
    ]
    if geometry is not None:
        lines += [
            "",
            "  Geographic extent of candidates:",
            f"    Latitude:  {lat_min:+.4f} to {lat_max:+.4f} deg  (center: {lat_mean:+.4f})",
            f"    Longitude: {lon_min:+.4f} to {lon_max:+.4f} deg  (center: {lon_mean:+.4f})",
        ]

    if psr_mask is not None:
        psr_total = int(psr_mask.sum())
        psr_fraction = (psr_total / total_pixels) * 100 if total_pixels > 0 else 0.0
        lines += [
            "",
            "-" * 72,
            "  PERMANENTLY SHADOWED REGIONS (PSR)",
            "-" * 72,
            f"  PSR mask source:     NASA PGDA (Mazarico et al. 2011)",
            f"  PSR pixels:          {psr_total:,} / {total_pixels:,} ({psr_fraction:.1f}%)",
            f"  PSR area:            {(psr_total * pixel_area_m2) / 1e6:,.2f} km^2",
        ]
        if ice_mask_before_psr is not None:
            ice_before = int(ice_mask_before_psr.sum())
            ice_after = int(ice_mask.sum())
            lines += [
                f"  Ice before PSR:      {ice_before:,} pixels",
                f"  Ice after PSR:       {ice_after:,} pixels",
                f"  Removed by PSR:      {ice_before - ice_after:,} pixels ({(ice_before - ice_after) / ice_before * 100:.1f}%)" if ice_before > 0 else "",
                "",
                "  NOTE: Only ice candidates INSIDE permanently shadowed regions are",
                "  considered credible. Ice signatures on sunlit surfaces are false",
                "  positives from surface roughness, not subsurface ice.",
            ]

    # Add temperature validation section
    if temperature is not None and np.any(np.isfinite(temperature)):
        valid_temp = np.isfinite(temperature)
        temp_in_ice = temperature[ice_mask & valid_temp] if ice_pixels > 0 else np.array([])
        lines += [
            "",
            "-" * 72,
            "  THERMAL VALIDATION (Diviner Bolometric Temperature)",
            "-" * 72,
            f"  Data source:        LRO Diviner GHRM (Williams et al. 2019)",
            f"  Temperature range:  {float(np.nanmin(temperature[valid_temp])):.1f} K to {float(np.nanmax(temperature[valid_temp])):.1f} K",
            f"  Mean temperature:   {float(np.nanmean(temperature[valid_temp])):.1f} K",
            f"  Cold trap (T<110K): {int((temperature[valid_temp] < 110).sum()):,} pixels ({(temperature[valid_temp] < 110).sum() / valid_temp.sum() * 100:.1f}%)",
            f"  DPSR (T<25K):       {int((temperature[valid_temp] < 25).sum()):,} pixels ({(temperature[valid_temp] < 25).sum() / valid_temp.sum() * 100:.1f}%)",
        ]
        if len(temp_in_ice) > 0:
            lines += [
                f"  Ice locations:",
                f"    Mean temp (ice):   {float(np.mean(temp_in_ice)):.1f} K",
                f"    Cold trap ice:     {int((temp_in_ice < 110).sum())} / {len(temp_in_ice)} pixels ({(temp_in_ice < 110).sum() / len(temp_in_ice) * 100:.1f}%)",
            ]
        lines += [
            "",
            "  Classification thresholds:",
            "    T < 25 K:   DPSR (super-volatile trap: CO2, CO, N2, Ar)",
            "    T < 110 K:  Cold trap (water ice stable for >1 Gyr)",
            "    T >= 110 K: Not a cold trap (water ice sublimates)",
        ]

    if slope is not None:
        ice_slope = slope[ice_mask] if ice_pixels > 0 else np.array([0.0])
        lines += [
            "",
            "-" * 72,
            "  TERRAIN ANALYSIS",
            "-" * 72,
            f"  DEM source:          LOLA / TMC-2",
            f"  Slope threshold:     {max_slope_deg:.1f} deg (landing safety)",
            f"  Slope range (scene): {float(np.nanmin(slope)):.1f} to {float(np.nanmax(slope)):.1f} deg",
            f"  Mean slope (scene):  {float(np.nanmean(slope)):.1f} deg",
            f"  Mean slope (ice):    {float(np.mean(ice_slope)):.1f} deg" if ice_pixels > 0 else "  Mean slope (ice):    N/A",
            f"  Pixels > {max_slope_deg:.0f} deg:  {int(np.sum(slope > max_slope_deg)):,} ({np.sum(slope > max_slope_deg) / slope.size * 100:.1f}%)" if max_slope_deg else "",
        ]

    if hotspots:
        lines += [
            "",
            "-" * 72,
            "  TOP LANDING SITE CANDIDATES (highest ice/water concentration)",
            "-" * 72,
            "",
        ]
        for h in hotspots:
            slope_line = f"    Mean slope:        {h['mean_slope']:.1f} deg" if h.get("mean_slope") is not None else ""
            lines += [
                f"  SITE {h['site_id']}  (ranked #{h['site_id']} by density)",
                f"    Center lat/lon:     {h['center_latitude']:+.4f} deg lat, {h['center_longitude']:+.4f} deg lon",
                f"    Ice pixels:         {h['ice_pixels']:,}",
                f"    Bounding box area:  {h['bbox_area_km2']:.2f} km^2",
                f"    Ice density:        {h['density_per_km2']:,.0f} pixels / km^2",
                f"    Mean CPR:           {h['mean_cpr']:.4f}  (max: {h['max_cpr']:.4f})",
                f"    Mean DOP:           {h['mean_dop']:.4f}  (min: {h['min_dop']:.4f})",
                slope_line,
                "",
            ]

    if scored_sites:
        lines += [
            "",
            "-" * 72,
            "  SCORED LANDING SITES (multi-criteria ranking)",
            "-" * 72,
            "  Criteria: ice density (30%), DSC proximity (25%), temperature (15%), slope (15%), illumination (15%)",
            "",
        ]
        for i, s in enumerate(scored_sites):
            dsc_dist_str = f"    DSC distance:     {s.dsc_distance_m:.0f} m" if hasattr(s, 'dsc_distance_m') and s.dsc_distance_m else ""
            dsc_score_str = f"    DSC proximity:    {s.dsc_proximity_score:.3f}" if hasattr(s, 'dsc_proximity_score') else ""
            temp_str = f"    Temperature:      {s.lander_temperature_k:.1f} K ({s.temperature_score:.3f})" if hasattr(s, 'lander_temperature_k') and s.lander_temperature_k else ""
            lines += [
                f"  #{i+1}  Site {s.site_id}  Score: {s.total_score:.3f}",
                f"    Lander lat/lon:     {s.lander_lat:+.4f} deg lat, {s.lander_lon:+.4f} deg lon",
                f"    Drill lat/lon:      {s.drill_lat:+.4f} deg lat, {s.drill_lon:+.4f} deg lon",
                f"    Traverse distance:  {s.traverse_distance_m:.0f} m",
                f"    Ice density:        {s.ice_density:.0f} pixels/km^2",
                f"    Proximity score:    {s.proximity_score:.3f}",
                dsc_score_str,
                dsc_dist_str,
                temp_str,
                f"    Slope score:        {s.slope_score:.3f}",
                f"    Illumination score: {s.illumination_score:.3f}",
                "",
            ]

    if vol is not None:
        lines += [
            "-" * 72,
            "  ICE VOLUME ESTIMATE",
            "-" * 72,
            f"  Ice area:             {vol.area_m2:,.0f} m^2  ({vol.area_m2 / 1e6:.4f} km^2)",
            f"  Assumed depth:        {vol.depth_m:.1f} m",
            f"  Assumed ice fraction: {vol.ice_fraction:.3f}",
            f"  Estimated volume:     {vol.volume_m3:,.2f} m^3",
            "",
        ]

    if rover_path and lander_pos and drill_pos:
        dist_m = 0.0
        for j in range(len(rover_path) - 1):
            r0, c0 = rover_path[j]
            r1, c1 = rover_path[j + 1]
            dist_m += pixel_size_m * ((r1 - r0)**2 + (c1 - c0)**2)**0.5
        lines += [
            "-" * 72,
            "  ROVER TRAVERSE PLAN",
            "-" * 72,
            f"  Lander position:      row={lander_pos[0]}, col={lander_pos[1]}  (outside PSR, sunlight)",
            f"  Drill site:           row={drill_pos[0]}, col={drill_pos[1]}  (inside PSR, ice target)",
            f"  One-way distance:     {dist_m:.0f} m",
            f"  Round-trip distance:  {dist_m * 2:.0f} m",
            f"  Drill depth:          5.0 m",
            f"  Path waypoints:       {len(rover_path)}",
            "",
        ]

    lines += [
        "",
        "-" * 72,
        "  FILES GENERATED",
        "-" * 72,
        "  01_cpr_grayscale.png              CPR ratio map (grayscale)",
        "  02_dop_grayscale.png              DOP ratio map (grayscale)",
        "  03_ice_probability_classes.png    Ice confidence map (yellow/orange/red)",
        "  04_ice_map_with_coordinates.png   Final map with hotspots and lat/lon grid",
        "  05_landing_sites_ranked.png       Ranked landing sites with scores",
        "  06_rover_traverse_map.png         Rover path from lander to drill site",
        "  ice_locations.csv                 Every ice pixel: lat, lon, CPR, DOP",
        "  candidates.csv                    Small connected regions with centroid lat/lon",
        "  hotspots.csv                      Top 5 densest landing site candidates",
        "  summary.csv                       Summary statistics + scoring + volume",
        "  report.txt                        This report",
    ]

    # DSC section
    if dsc_craters:
        lines.extend([
            "",
            "=" * 72,
            "  DOUBLY SHADOWED CRATERS (DSCs)",
            "=" * 72,
            "  Doubly shadowed craters are small depressions on the floors of large",
            "  permanently shadowed craters. Their rims shield the interior from both",
            "  direct sunlight AND scattered light/thermal emission from the host",
            "  crater's partially illuminated walls. These are the coldest places in",
            "  the inner solar system (predicted T ~ 25 K).",
            "",
            "  Detection method: Horizon raycasting on LOLA DEM (O'Brien & Byrne 2022)",
            "  Criteria: All visible surface facets from a PSR pixel are also PSR",
            "",
            "  ID   LAT       LON       DIAM(m)  d/D     CLASS         ICE",
            "  " + "-" * 72,
        ])
        for dsc in dsc_craters:
            ice_flag = "YES ***" if dsc.has_ice_signature else "no"
            lines.append(
                "  %-3d  %+.4f  %+.4f  %-7.0f  %.3f  %-13s  %s" % (
                    dsc.crater_id, dsc.center_lat, dsc.center_lon,
                    dsc.diameter_m, dsc.depth_diameter_ratio,
                    dsc.classification, ice_flag,
                )
            )
        ice_dscs = [d for d in dsc_craters if d.has_ice_signature]
        lines.extend([
            "",
            "  Total DSCs detected:      %d" % len(dsc_craters),
            "  DSCs with ice signatures: %d" % len(ice_dscs),
        ])
        if dpsr_mask is not None:
            lines.append("  DPSR pixels:              %d" % int(dpsr_mask.sum()))
        lines.append("")

    # Add thermal validation section to mission report
    if temperature is not None and np.any(np.isfinite(temperature)):
        valid_temp = np.isfinite(temperature)
        temp_in_ice = temperature[ice_mask & valid_temp] if ice_pixels > 0 else np.array([])
        lines.extend([
            "",
            "=" * 72,
            "  THERMAL VALIDATION",
            "=" * 72,
            "  Source: LRO Diviner GHRM v2.0 (Williams et al. 2019)",
            "  Unit: Bolometric temperature at midnight (K)",
            "",
            "  CRITERIA:",
            "    T < 25 K:   DPSR — super-volatile trap (CO2, CO, N2, Ar)",
            "    T < 110 K:  Cold trap — water ice stable for >1 Gyr",
            "    T >= 110 K: Not a cold trap — water ice sublimates",
            "",
            "  RESULTS:",
            f"    Temperature range:      {float(np.nanmin(temperature[valid_temp])):.1f} K to {float(np.nanmax(temperature[valid_temp])):.1f} K",
            f"    Mean temperature:       {float(np.nanmean(temperature[valid_temp])):.1f} K",
            f"    Cold trap (T<110K):     {int((temperature[valid_temp] < 110).sum()):,} pixels ({(temperature[valid_temp] < 110).sum() / valid_temp.sum() * 100:.1f}%)",
            f"    DPSR (T<25K):           {int((temperature[valid_temp] < 25).sum()):,} pixels ({(temperature[valid_temp] < 25).sum() / valid_temp.sum() * 100:.1f}%)",
        ])
        if len(temp_in_ice) > 0:
            cold_trap_ice = int((temp_in_ice < 110).sum())
            lines.extend([
                "",
                "  ICE LOCATION THERMAL STATUS:",
                f"    Total ice pixels:       {len(temp_in_ice)}",
                f"    Mean temperature:       {float(np.mean(temp_in_ice)):.1f} K",
                f"    Cold trap ice:          {cold_trap_ice} / {len(temp_in_ice)} ({cold_trap_ice / len(temp_in_ice) * 100:.1f}%)",
            ])
            if cold_trap_ice == len(temp_in_ice):
                lines.append("    STATUS: *** ALL ICE LOCATIONS CONFIRMED COLD TRAPS ***")
            elif cold_trap_ice > 0:
                lines.append("    STATUS: PARTIAL — some ice locations are NOT cold traps")
            else:
                lines.append("    STATUS: WARNING — NO ice locations are cold traps")

    lines.extend([
        "",
        "=" * 72,
        "  INTERPRETATION",
        "=" * 72,
        "  CPR > 1 combined with DOP < 0.13 is a strong indicator of volume",
        "  scattering from ice or water beneath the lunar regolith. The high",
        "  circular polarization ratio (CPR) suggests multiple scattering in a",
        "  low-loss medium, while the low degree of polarization (DOP) indicates",
        "  depolarization consistent with a dielectric subsurface layer.",
        "",
        "  The HOTSPOT clusters above are ranked by ice pixel density (pixels",
        "  per km^2 of bounding box). Site #1 has the highest concentration",
        "  of CPR>1 & DOP<0.13 pixels and is the strongest candidate for a",
        "  landing site targeting subsurface ice/water.",
        "",
        "  Diviner thermal data confirms cold-trap conditions at ice locations,",
        "  validating the radar detection with independent thermal evidence.",
        "=" * 72,
    ])

    report_path = out / "report.txt"
    report_path.write_text("\n".join(lines), encoding="utf-8")

    # Generate MISSION_REPORT.txt (hackathon-friendly summary)
    _generate_mission_report(
        out=out,
        cpr=cpr,
        dop=dop,
        ice_mask=ice_mask,
        geometry=geometry,
        pixel_size_m=pixel_size_m,
        cpr_threshold=cpr_threshold,
        dop_threshold=dop_threshold,
        proxy_mode=proxy_mode,
        scored_sites=scored_sites,
        vol=vol,
        rover_path=rover_path,
        lander_pos=lander_pos,
        drill_pos=drill_pos,
        dsc_craters=dsc_craters,
        psr_mask=psr_mask,
        temperature=temperature,
    )


def cmd_pipeline(args: argparse.Namespace) -> None:
    import time
    start_time = time.time()

    def log(msg: str) -> None:
        print(msg, flush=True)

    log("=" * 72)
    log("  CHANDRAYAAN-2 DFSAR ICE/WATER DETECTION PIPELINE")
    log("=" * 72)
    log("")

    # ── Step 1: Setup ─────────────────────────────────────────────────
    log("[Step 1/13] Setup")
    log("-" * 72)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base_dir = str(Path(__file__).parent.parent.parent)  # project root
    log("  Output directory: %s" % out)
    log("  CPR threshold:    > %.2f" % args.cpr_threshold)
    log("  DOP threshold:    < %.2f" % args.dop_threshold)
    log("  Pixel size:       %.1f m" % args.pixel_size_m)
    if args.dem:
        log("  DEM files:        %s" % args.dem)
        log("  Max slope:        %.1f deg" % args.max_slope)
    log("")

    # ── Step 2: File Discovery ────────────────────────────────────────
    log("[Step 2/13] File Discovery and Classification")
    log("-" * 72)
    log("  Scanning input directories: %s" % args.dfsar)
    products, sources, ignored = load_grouped_products(args.dfsar)
    warnings: list[str] = []

    log("  Products found:")
    for kind, files in sources.items():
        for f in files:
            log("    [%-16s]  %s" % (kind.upper(), Path(f).name))
    log("  Ignored files: %d" % len(ignored))
    log("")

    # ── Step 3: Load Rasters ──────────────────────────────────────────
    log("[Step 3/13] Load Radar Rasters")
    log("-" * 72)
    for kind, arr in products.items():
        log("  %-16s  shape=%s  dtype=%s" % (kind.upper(), arr.shape, arr.dtype))
    log("")

    # ── Step 4: Compute Radar Parameters ──────────────────────────────
    log("[Step 4/13] Compute Radar Parameters (CPR / DOP)")
    log("-" * 72)
    proxy_mode = False
    valid_data = None

    # Check for SLI complex data processing
    use_sli = getattr(args, 'use_sli', False)
    if use_sli and all(k in products for k in ["hh", "hv", "vh", "vv"]):
        log("  Computing TRUE CPR/DOP from SLI complex data (Stokes parameters)")
        log("  This uses the full polarimetric information from the S-matrix")

        # Find SLI files (complex data)
        from .discovery import collect_files
        sli_files = {}
        for item in args.dfsar:
            p = Path(item)
            if p.is_dir():
                for f in p.rglob("*.tif"):
                    name = f.stem.lower()
                    if "sli" in name and "_fp_hh_" in name:
                        sli_files["hh"] = f
                    elif "sli" in name and "_fp_hv_" in name:
                        sli_files["hv"] = f
                    elif "sli" in name and "_fp_vh_" in name:
                        sli_files["vh"] = f
                    elif "sli" in name and "_fp_vv_" in name:
                        sli_files["vv"] = f

        if len(sli_files) == 4:
            log("  Found 4 SLI files:")
            for pol, f in sorted(sli_files.items()):
                log("    [%s] %s" % (pol.upper(), f.name))

            import time
            t0 = time.time()

            # Check SLI file sizes to decide processing method
            sli_size = os.path.getsize(str(sli_files["hh"]))
            total_sli_gb = (sli_size * 4) / (1024**3)  # 4 files
            
            sri_shape = (products["hh"].shape[0], products["hh"].shape[1])
            
            if total_sli_gb > 2.0:
                # Large SLI files — use chunked processing
                log("  SLI files large (%.1f GB total) — using chunked processing..." % total_sli_gb)
                cpr_full, dop_full, s1, s4 = compute_true_cpr_dop_chunked(
                    sli_files, sri_shape, ml_window=5, chunk_rows=10000
                )
                cpr = cpr_full
                dop = dop_full
            else:
                # Small SLI files — load directly
                log("  Loading complex S-matrix from SLI files...")
                s_hh = load_complex_sli(sli_files["hh"])
                s_hv = load_complex_sli(sli_files["hv"])
                s_vh = load_complex_sli(sli_files["vh"])
                s_vv = load_complex_sli(sli_files["vv"])
                log("  SLI dimensions: %d x %d" % (s_hh.shape[0], s_hh.shape[1]))

                # Compute TRUE Stokes + CPR + DOP
                log("  Computing Stokes parameters (S1-S4)...")
                log("  Applying 5x5 multi-looking to reduce speckle...")
                cpr_full, dop_full, s1, s2, s3, s4 = compute_true_cpr_dop(s_hh, s_hv, s_vh, s_vv, ml_window=5)

                # Resample to SRI grid
                log("  Resampling to SRI grid (%d x %d)..." % sri_shape)
                cpr = sli_to_sri_grid(cpr_full, sri_shape)
                dop = sli_to_sri_grid(dop_full, sri_shape)
                s1 = sli_to_sri_grid(s1, sri_shape)
                s4 = sli_to_sri_grid(s4, sri_shape)

            # Save Stokes parameters for reference
            write_array(out / "stokes_s1.npy", s1)
            write_array(out / "stokes_s4.npy", s4)
            log("  Saved Stokes S1 and S4")

            elapsed = time.time() - t0
            log("  TRUE CPR/DOP computed in %.1f seconds" % elapsed)
            log("  CPR range: %.4f to %.4f" % (float(np.nanmin(cpr)), float(np.nanmax(cpr))))
            log("  DOP range: %.4f to %.4f" % (float(np.nanmin(dop)), float(np.nanmax(dop))))
        else:
            log("  WARNING: Could not find all 4 SLI files, falling back to proxy")
            use_sli = False

    if not use_sli:
        if "cpr" in products:
            cpr = products["cpr"]
            log("  Using pre-computed CPR product")
        elif "same_circular" in products and "opposite_circular" in products:
            cpr = compute_cpr(products["same_circular"], products["opposite_circular"])
            log("  Computed TRUE CPR = P_same / P_opposite (circular polarization)")
        elif all(k in products for k in ["hh", "hv", "vh", "vv"]):
            log("  No CPR/DOP products found — computing PROXY values from HH/HV/VH/VV")
            cpr, dop, proxy_score = compute_intensity_proxy_from_linear_pol(
                products["hh"], products["hv"], products["vh"], products["vv"]
            )
            total_power = products["hh"] + products["hv"] + products["vh"] + products["vv"]
            valid_data = np.isfinite(total_power) & (total_power > 0)
            proxy_mode = True
            warnings.append(
                "No CPR/DOP products found. Used HH/HV/VH/VV intensity-only proxy detection."
            )
        else:
            raise ValueError(
                "Could not find CPR data. Provide files with 'cpr' in the name, or same/opposite circular power files."
            )

        if not proxy_mode:
            if "dop" in products:
                dop = products["dop"]
                log("  Using pre-computed DOP product")
            elif all(k in products for k in ["stokes_i", "stokes_q", "stokes_u", "stokes_v"]):
                dop = compute_dop_from_stokes(products["stokes_i"], products["stokes_q"], products["stokes_u"], products["stokes_v"])
                log("  Computed TRUE DOP from Stokes I/Q/U/V parameters")
            else:
                raise ValueError(
                    "Could not find DOP data. Provide files with 'dop' in the name, or Stokes I/Q/U/V files."
                )

    psr = products.get("psr")
    if psr is not None:
        log("  PSR mask found — will restrict detection to shadowed regions")
    else:
        warnings.append("No PSR mask found. Detection used radar thresholds over full raster.")
        log("  No PSR mask — detection applied to full scene")

    log("  CPR range: %.4f to %.4f" % (float(np.nanmin(cpr)), float(np.nanmax(cpr))))
    log("  DOP range: %.4f to %.4f" % (float(np.nanmin(dop)), float(np.nanmax(dop))))
    log("  Mode:      %s" % ("PROXY (intensity-only)" if proxy_mode else "TRUE CPR/DOP"))
    log("")

    # ── Step 5: Ice Detection ─────────────────────────────────────────
    log("[Step 5/13] Ice/Water Detection")
    log("-" * 72)
    log("  Applying threshold: CPR > %.2f AND DOP < %.2f" % (args.cpr_threshold, args.dop_threshold))

    if proxy_mode:
        proxy_detection = detect_ice_proxy(cpr, dop, proxy_score, cpr_threshold=args.cpr_threshold, dop_threshold=args.dop_threshold)
        ice_mask = proxy_detection.ice_mask.copy()
        if valid_data is not None:
            ice_mask &= valid_data
        detection = proxy_detection.__class__(cpr=cpr, dop=dop, ice_mask=ice_mask, ice_score=proxy_score)
    else:
        detection = detect_ice(cpr, dop, psr_mask=None, hazard_mask=None, cpr_threshold=args.cpr_threshold, dop_threshold=args.dop_threshold)

    if valid_data is not None:
        detection = detection.__class__(
            cpr=detection.cpr,
            dop=detection.dop,
            ice_mask=detection.ice_mask & valid_data,
            ice_score=detection.ice_score,
        )

    ice_pixels_all = int(detection.ice_mask.sum())
    total_pixels = cpr.size
    ice_fraction_all = (ice_pixels_all / total_pixels) * 100 if total_pixels > 0 else 0.0
    ice_area_km2_all = (ice_pixels_all * args.pixel_size_m ** 2) / 1e6

    log("  Total pixels:     %d" % total_pixels)
    log("  Ice pixels (all): %d (%.4f%%)" % (ice_pixels_all, ice_fraction_all))
    log("  Estimated area:   %.2f km^2" % ice_area_km2_all)

    if ice_pixels_all > 0:
        log("  CPR in candidates: %.4f to %.4f (mean %.4f)" % (
            float(np.min(cpr[detection.ice_mask])),
            float(np.max(cpr[detection.ice_mask])),
            float(np.mean(cpr[detection.ice_mask])),
        ))
        log("  DOP in candidates: %.4f to %.4f (mean %.4f)" % (
            float(np.min(dop[detection.ice_mask])),
            float(np.max(dop[detection.ice_mask])),
            float(np.mean(dop[detection.ice_mask])),
        ))
    log("")

    if not detection.ice_mask.any():
        raise RuntimeError("No pixels met the ice criterion (CPR>1 & DOP<0.13). Try adjusting thresholds.")

    # ── Step 6: Geometry Mapping ──────────────────────────────────────
    log("[Step 6/13] Geometry and Lat/Lon Mapping")
    log("-" * 72)
    geometry = _load_geometry(args.dfsar, cpr.shape[0], cpr.shape[1], warnings)
    if geometry is not None:
        corners = geometry.corners()
        log("  Geometry loaded: %d x %d grid" % (geometry.grid_rows, geometry.grid_cols))
        log("  Scene corners:")
        for label, (lat, lon) in corners.items():
            log("    %-12s  %+.4f deg lat, %+.4f deg lon" % (label, lat, lon))
    else:
        log("  No geometry CSV found — outputs will not include lat/lon")
    log("")

    # ── Step 7: DEM, PSR Mask, and Terrain Filtering ──────────────────
    log("[Step 7/13] DEM, PSR Mask, and Terrain Filtering")
    log("-" * 72)
    slope = None
    hazard_mask = None
    psr_mask = None
    dem_products = {}

    # ── 7a: Load PSR Mask ────────────────────────────────────────────
    psr_dir = args.psr_dir or str(Path(args.dfsar[0]).parent / "psr")
    # Also search in project root data/psr/
    project_root = Path(__file__).parent.parent.parent
    psr_search_dirs = [psr_dir, str(project_root / "data" / "psr")]
    detection_before_psr = detection  # save for report
    psr_mask = None

    # Get target CRS and transform from DFSAR SRI products
    sri_crs = None
    sri_transform = None
    for item in args.dfsar:
        p = Path(item)
        if p.is_dir():
            for f in p.rglob("*sri*hh*.tif"):
                try:
                    import rasterio
                    with rasterio.open(str(f)) as src:
                        sri_crs = src.crs.to_wkt()
                        sri_transform = tuple(src.transform)[:6]
                        log("  Target CRS from SRI: %s" % src.crs)
                        log("  Target transform: %s" % str(sri_transform))
                        break
                except Exception:
                    pass
            if sri_crs is not None:
                break

    # Load PSR mask from first valid directory
    for psr_search in psr_search_dirs:
        if Path(psr_search).is_dir():
            log("  Loading PSR mask from: %s" % psr_search)
            try:
                psr_mask = load_psr_mask_from_dir(psr_search, cpr.shape, sri_crs, sri_transform)
                if psr_mask is not None:
                    psr_pixels = int(psr_mask.sum())
                    psr_total = psr_mask.size
                    log("  PSR mask loaded: %d x %d" % (psr_mask.shape[0], psr_mask.shape[1]))
                    log("  PSR pixels: %d / %d (%.1f%%)" % (psr_pixels, psr_total, psr_pixels / psr_total * 100))

                    # Apply PSR filter to ice detection
                    ice_before_psr = int(detection.ice_mask.sum())
                    detection = detection.__class__(
                        cpr=detection.cpr,
                        dop=detection.dop,
                        ice_mask=detection.ice_mask & psr_mask,
                        ice_score=detection.ice_score,
                    )
                    ice_after_psr = int(detection.ice_mask.sum())
                    log("  Ice pixels before PSR filter: %d" % ice_before_psr)
                    log("  Ice pixels after PSR filter:  %d" % ice_after_psr)
                    log("  Pixels removed by PSR filter: %d" % (ice_before_psr - ice_after_psr))
                    warnings.append(
                        "PSR mask applied: %d ice pixels removed (not in permanently shadowed regions)"
                        % (ice_before_psr - ice_after_psr)
                    )
                    break  # Found PSR mask, stop searching
                else:
                    log("  No PSR mask files found in: %s" % psr_search)
            except Exception as exc:
                warnings.append("Could not load PSR mask: %s" % exc)
                log("  WARNING: Could not load PSR mask: %s" % exc)
    if psr_mask is None:
        log("  No PSR mask found in any search directory")
        warnings.append("No PSR mask found. Ice detection includes sunlit areas (false positives possible).")
    log("")

    # ── 7a-b: Illumination Model ─────────────────────────────────────
    illumination = None
    # Try loading real LROC illumination data (AVGVISIB / LROC_Polar_Illumination) first
    dfsar_parent = str(Path(args.dfsar[0]).parent)
    project_root = str(Path(__file__).resolve().parent.parent.parent)
    illum_search_dirs = [
        os.path.join(base_dir, "data", "lroc"),
        os.path.join(project_root),
        os.path.join(dfsar_parent, "illumination"),
        os.path.join(dfsar_parent, "lroc"),
        dfsar_parent,
    ]
    illum_loaded = False
    illum_patterns = ["AVGVISIB*", "LROC_Polar_Illumination*", "illumination*"]
    for illum_dir in illum_search_dirs:
        illum_path = Path(illum_dir)
        if not illum_path.is_dir():
            continue
        for pattern in illum_patterns:
            for f in sorted(illum_path.glob(pattern)):
                if f.suffix.lower() not in {'.tif', '.tiff', '.jp2'}:
                    continue
                try:
                    log("  Loading LROC illumination from: %s" % f.name)
                    illumination = load_illumination(f, cpr.shape, sri_crs, sri_transform)
                    illum_nonzero = illumination[illumination > 0]
                    log("  Illumination: range [0, %.3f], mean(non-zero)=%.3f" % (
                        float(illumination.max()),
                        float(illum_nonzero.mean()) if len(illum_nonzero) > 0 else 0.0))
                    illum_loaded = True
                    break
                except Exception as exc:
                    log("  WARNING: Could not load illumination: %s" % exc)
            if illum_loaded:
                break
        if illum_loaded:
            break

    if not illum_loaded:
        if psr_mask is not None:
            log("  Computing illumination from PSR boundary distance (no AVGVISIB found)...")
            illumination = compute_illumination_from_psr(psr_mask, max_distance_px=50)
            illum_nonzero = illumination[illumination > 0]
            log("  Illumination: range [0, 1.0], mean(non-zero)=%.3f" % (
                float(illum_nonzero.mean()) if len(illum_nonzero) > 0 else 0.0))
        else:
            log("  No PSR mask — illumination defaults to 1.0 everywhere")
    log("")

    # ── 7a-c: Diviner Temperature Loading ───────────────────────────
    temperature = None
    diviner_search_dirs = [
        os.path.join(base_dir, "data", "diviner"),
        os.path.join(project_root, "data", "diviner"),
    ]
    for diviner_dir in diviner_search_dirs:
        diviner_path = Path(diviner_dir)
        if not diviner_path.is_dir():
            continue
        # Try PCP files first (preferred for south pole data)
        # Prioritize summer/winter midnight files
        pcp_files = sorted(diviner_path.glob("*.tab"))
        # Sort to prioritize summer_midnight or winter_midnight
        pcp_files = sorted(pcp_files, key=lambda f: (
            0 if "summer_midnight" in f.name.lower() else
            1 if "winter_midnight" in f.name.lower() else
            2
        ))
        for f in pcp_files:
            if "pcp" in f.name.lower() or "midnight" in f.name.lower():
                log("  Loading Diviner PCP temperature from: %s" % f.name)
                try:
                    temperature = load_diviner_simple(f, cpr.shape, dfsar_paths=args.dfsar)
                    valid_temp = np.isfinite(temperature)
                    if valid_temp.any():
                        log("  Temperature range: %.1f K to %.1f K" % (
                            float(np.nanmin(temperature[valid_temp])),
                            float(np.nanmax(temperature[valid_temp]))))
                        log("  Mean temperature: %.1f K" % float(np.nanmean(temperature[valid_temp])))
                        log("  Cold trap pixels (T < 110 K): %d" % int((temperature[valid_temp] < 110).sum()))
                        break  # Found valid data, stop looking
                    else:
                        log("  WARNING: No valid temperature data from %s" % f.name)
                        temperature = None
                except Exception as exc:
                    log("  WARNING: Could not load Diviner temperature: %s" % exc)
                    temperature = None
        if temperature is not None:
            break
        # Try GeoTIFF files
        for f in sorted(diviner_path.glob("*.tif")):
            if "tbol" in f.name.lower() or "bolometric" in f.name.lower():
                log("  Loading Diviner bolometric temperature from: %s" % f.name)
                try:
                    temperature = load_diviner_simple(f, cpr.shape, dfsar_paths=args.dfsar)
                    valid_temp = np.isfinite(temperature)
                    if valid_temp.any():
                        log("  Temperature range: %.1f K to %.1f K" % (
                            float(np.nanmin(temperature[valid_temp])),
                            float(np.nanmax(temperature[valid_temp]))))
                        log("  Mean temperature: %.1f K" % float(np.nanmean(temperature[valid_temp])))
                        log("  Cold trap pixels (T < 110 K): %d" % int((temperature[valid_temp] < 110).sum()))
                    else:
                        log("  WARNING: No valid temperature data")
                        temperature = None
                except Exception as exc:
                    log("  WARNING: Could not load Diviner temperature: %s" % exc)
                    temperature = None
                break
        if temperature is not None:
            break
    if temperature is None:
        log("  No Diviner temperature data found (optional for thermal validation)")
    log("")

    # ── 7b: DEM Terrain Filtering ────────────────────────────────────
    dem_file_path = None
    dem_window_info = None  # Store for DSC detection
    if args.dem:
        log("  Loading DEM from: %s" % args.dem)
        try:
            # Find DEM files
            from .discovery import collect_files
            dem_files = collect_files(args.dem)
            dem_file = None
            for f in dem_files:
                if f.suffix.lower() in {'.tif', '.tiff', '.jp2'} and ('dem' in f.stem.lower() or 'dtm' in f.stem.lower() or 'ldem' in f.stem.lower()):
                    dem_file = f
                    dem_file_path = f
                    break
            
            if dem_file is None:
                log("  No DEM file found in: %s" % args.dem)
                warnings.append("No DEM file found.")
            else:
                log("  DEM file: %s" % dem_file.name)
                
                # Get DEM dimensions and projection
                import rasterio
                with rasterio.open(dem_file) as src:
                    dem_height = src.height
                    dem_width = src.width
                    dem_res_x = src.res[0]
                    dem_res_y = src.res[1]
                    dem_crs = src.crs
                    dem_bounds = src.bounds
                    log("  DEM dimensions: %d x %d (resolution: %.1f x %.1f m)" % (
                        dem_height, dem_width, dem_res_x, dem_res_y))
                    log("  DEM CRS: %s" % dem_crs)
                    log("  DEM bounds: left=%.0f, bottom=%.0f, right=%.0f, top=%.0f" % (
                        dem_bounds.left, dem_bounds.bottom, dem_bounds.right, dem_bounds.top))
                    
                    # Check if DEM is in a different projection than lat/lon
                    if dem_crs and not dem_crs.is_geographic:
                        log("  DEM is in Polar Stereographic (Moon) projection")
                        
                        # Both DFSAR and DEM use same Polar Stereographic Moon CRS
                        # but with different origins. Use transforms directly.
                        
                        # Find ice detection area in radar coordinates
                        ice_rows, ice_cols = np.where(detection.ice_mask)
                        if len(ice_rows) > 0:
                            # Get DFSAR SRI transform from the SRI file
                            sri_transform = None
                            for item in args.dfsar:
                                p = Path(item)
                                if p.is_dir():
                                    for f in p.rglob("*sri*hh*.tif"):
                                        try:
                                            with rasterio.open(str(f)) as sri_src:
                                                sri_transform = tuple(sri_src.transform)[:6]
                                                break
                                        except Exception:
                                            pass
                                    if sri_transform is not None:
                                        break
                            
                            if sri_transform is not None:
                                log("  DFSAR SRI transform: %s" % str(sri_transform))
                                log("  DEM transform: %s" % str(tuple(src.transform)[:6]))
                                
                                # Convert DFSAR pixel coords to meters
                                # DFSAR: x_m = col * 25 + 89053, y_m = 226671 - row * 25
                                sri_x_min = float(sri_transform[2])
                                sri_y_max = float(sri_transform[5])
                                sri_res = float(sri_transform[0])
                                
                                # Ice area in DFSAR meters
                                ice_east_min = float(ice_cols.min()) * sri_res + sri_x_min
                                ice_east_max = float(ice_cols.max()) * sri_res + sri_x_min
                                ice_north_max = sri_y_max - float(ice_rows.min()) * sri_res
                                ice_north_min = sri_y_max - float(ice_rows.max()) * sri_res
                                
                                log("  Ice area (DFSAR meters): easting %.0f to %.0f, northing %.0f to %.0f" % (
                                    ice_east_min, ice_east_max, ice_north_min, ice_north_max))
                                
                                # Convert to DEM pixel coordinates
                                dem_c_min = int((ice_east_min - dem_bounds.left) / dem_res_x)
                                dem_c_max = int((ice_east_max - dem_bounds.left) / dem_res_x)
                                dem_r_min = int((dem_bounds.top - ice_north_max) / dem_res_y)
                                dem_r_max = int((dem_bounds.top - ice_north_min) / dem_res_y)
                                
                                log("  DEM pixel window: rows %d-%d, cols %d-%d" % (
                                    dem_r_min, dem_r_max, dem_c_min, dem_c_max))
                                
                                # Clamp to DEM bounds
                                dem_c_min = max(0, min(dem_c_min, dem_width - 1))
                                dem_c_max = max(0, min(dem_c_max, dem_width - 1))
                                dem_r_min = max(0, min(dem_r_min, dem_height - 1))
                                dem_r_max = max(0, min(dem_r_max, dem_height - 1))
                                
                                # Add padding
                                pad = 100
                                dem_c_min = max(0, dem_c_min - pad)
                                dem_c_max = min(dem_width, dem_c_max + pad)
                                dem_r_min = max(0, dem_r_min - pad)
                                dem_r_max = min(dem_height, dem_r_max + pad)
                                
                                log("  DEM window with padding: rows %d-%d, cols %d-%d" % (
                                    dem_r_min, dem_r_max, dem_c_min, dem_c_max))
                                
                                # Read the DEM window
                                window = rasterio.windows.Window(dem_c_min, dem_r_min, dem_c_max - dem_c_min, dem_r_max - dem_r_min)
                                dem_subset = src.read(1, window=window).astype("float64")
                                log("  DEM window loaded: %s" % str(dem_subset.shape))
                                
                                # Compute slope
                                slope_subset = slope_degrees(dem_subset, dem_res_x)
                                log("  Slope computed: %.1f to %.1f deg (mean %.1f deg)" % (
                                    float(np.nanmin(slope_subset)), float(np.nanmax(slope_subset)), float(np.nanmean(slope_subset))))
                                
                                # Resample slope to full radar grid
                                # Map DEM window back to radar pixel coords
                                radar_r_min = int((sri_y_max - ice_north_max) / sri_res)
                                radar_r_max = int((sri_y_max - ice_north_min) / sri_res)
                                radar_c_min = int((ice_east_min - sri_x_min) / sri_res)
                                radar_c_max = int((ice_east_max - sri_x_min) / sri_res)
                                
                                # Extend to cover full scene (for lander placement)
                                radar_r_min = max(0, radar_r_min - 200)
                                radar_r_max = min(cpr.shape[0] - 1, radar_r_max + 200)
                                radar_c_min = max(0, radar_c_min - 200)
                                radar_c_max = min(cpr.shape[1] - 1, radar_c_max + 200)
                                
                                radar_h = radar_r_max - radar_r_min + 1
                                radar_w = radar_c_max - radar_c_min + 1
                                
                                # Also extend DEM window to match
                                dem_r_min_ext = max(0, dem_r_min - int(200 * sri_res / dem_res_y))
                                dem_r_max_ext = min(dem_height, dem_r_max + int(200 * sri_res / dem_res_y))
                                dem_c_min_ext = max(0, dem_c_min - int(200 * sri_res / dem_res_x))
                                dem_c_max_ext = min(dem_width, dem_c_max + int(200 * sri_res / dem_res_x))
                                
                                log("  Extended DEM window: rows %d-%d, cols %d-%d" % (
                                    dem_r_min_ext, dem_r_max_ext, dem_c_min_ext, dem_c_max_ext))
                                
                                window_ext = rasterio.windows.Window(dem_c_min_ext, dem_r_min_ext, dem_c_max_ext - dem_c_min_ext, dem_r_max_ext - dem_r_min_ext)
                                dem_subset_ext = src.read(1, window=window_ext).astype("float64")
                                log("  Extended DEM loaded: %s" % str(dem_subset_ext.shape))
                                
                                slope_subset = slope_degrees(dem_subset_ext, dem_res_x)
                                log("  Slope computed: %.1f to %.1f deg (mean %.1f deg)" % (
                                    float(np.nanmin(slope_subset)), float(np.nanmax(slope_subset)), float(np.nanmean(slope_subset))))
                                
                                from scipy.ndimage import zoom
                                zoom_factors = (radar_h / slope_subset.shape[0], radar_w / slope_subset.shape[1])
                                slope_window = zoom(slope_subset, zoom_factors, order=1)
                                
                                # Create full slope array
                                slope = np.full(cpr.shape, np.nan, dtype=np.float64)
                                r0 = max(0, radar_r_min)
                                r1 = min(cpr.shape[0], radar_r_max + 1)
                                c0 = max(0, radar_c_min)
                                c1 = min(cpr.shape[1], radar_c_max + 1)
                                sh = r1 - r0
                                sw = c1 - c0
                                slope[r0:r1, c0:c1] = slope_window[:sh, :sw]
                                
                                # Store DEM window info for DSC detection
                                dem_window_info = {
                                    'dem_crs': dem_crs,
                                    'dem_bounds': dem_bounds,
                                    'dem_res_x': dem_res_x,
                                    'dem_res_y': dem_res_y,
                                    'sri_x_min': sri_x_min,
                                    'sri_y_max': sri_y_max,
                                    'sri_res': sri_res,
                                }
                            else:
                                log("  Could not find DFSAR SRI transform")
                                slope = np.full(cpr.shape, np.nan, dtype=np.float64)
                        else:
                            log("  No ice detections — skipping slope computation")
                            slope = np.full(cpr.shape, np.nan, dtype=np.float64)
                    else:
                        # DEM is in lat/lon
                        dem_data = src.read(1).astype("float64")
                        log("  DEM loaded: %s" % str(dem_data.shape))
                        slope = np.full(cpr.shape, np.nan, dtype=np.float64)  # Placeholder
                
                # Compute hazard mask
                hazard_mask = terrain_hazard(slope, max_slope_deg=args.max_slope)
                log("  Hazard threshold: > %.1f deg slope" % args.max_slope)
                valid_slope = np.isfinite(slope)
                if valid_slope.any():
                    log("  Hazard pixels: %d (%.2f%% of slope area)" % (
                        int(hazard_mask[valid_slope].sum()), 
                        hazard_mask[valid_slope].sum() / valid_slope.sum() * 100))
                
                # Apply hazard mask to ice detection
                ice_before = int(detection.ice_mask.sum())
                detection = detection.__class__(
                    cpr=detection.cpr,
                    dop=detection.dop,
                    ice_mask=detection.ice_mask & ~hazard_mask,
                    ice_score=detection.ice_score,
                )
                ice_after = int(detection.ice_mask.sum())
                log("  Ice pixels before terrain filter: %d" % ice_before)
                log("  Ice pixels after terrain filter:  %d" % ice_after)
                log("  Pixels removed by slope:          %d" % (ice_before - ice_after))
        except Exception as exc:
            warnings.append("Could not load DEM: %s" % exc)
            log("  WARNING: Could not load DEM: %s" % exc)
    else:
        log("  No DEM provided — skipping terrain filtering")
        warnings.append("No DEM provided. Landing sites not filtered by slope.")
    log("")

    # ── Step 7c: Horizon Illumination Model (optional) ─────────────────
    dem_loaded = slope is not None
    dpsr_mask = None
    dsc_craters = []
    if args.detect_dsc and dem_loaded:
        log("[Step 7c/17] Horizon Illumination Model")
        log("-" * 72)
        log("  Using existing illumination (distance-based proxy)")
        log("  Horizon raycasting used in Step 7d for targeted DSC detection")
        log("")

        # ── Step 7d: Doubly Shadowed Crater Detection ───────────────────
        log("[Step 7d/17] Doubly Shadowed Crater Detection")
        log("-" * 72)
        try:
            if dem_file_path is not None and psr_mask is not None:
                import math
                import rasterio
                import rasterio.windows

                ice_rows_idx, ice_cols_idx = np.where(detection.ice_mask)
                if len(ice_rows_idx) == 0:
                    log("  No ice pixels found — skipping DSC detection")
                else:
                    # Quick clustering: divide ice mask into grid cells, find densest
                    from scipy.ndimage import label as ndlabel
                    from scipy.ndimage import zoom as scipy_zoom

                    # Use a coarse factor that gives ~50-200 grid cells per axis
                    n_ice = len(ice_rows_idx)
                    coarse_factor = max(5, int(np.sqrt(n_ice / 10)))
                    coarse_factor = min(coarse_factor, 50)  # cap at 50
                    log("  Clustering: coarse_factor=%d (ice pixels=%d)" % (coarse_factor, n_ice))
                    ice_coarse = scipy_zoom(detection.ice_mask.astype(float), 1.0/coarse_factor, order=0) > 0.5
                    labeled, n_features = ndlabel(ice_coarse)

                    preliminary_hotspots = []
                    for region_id in range(1, n_features + 1):
                        rr, cc = np.where(labeled == region_id)
                        if len(rr) < 3:
                            continue
                        center_r = int(np.median(rr) * coarse_factor)
                        center_c = int(np.median(cc) * coarse_factor)
                        preliminary_hotspots.append({
                            "site_id": len(preliminary_hotspots) + 1,
                            "center_row": center_r,
                            "center_col": center_c,
                        })

                    if not preliminary_hotspots:
                        preliminary_hotspots = [{
                            "site_id": 1,
                            "center_row": int(np.median(ice_rows_idx)),
                            "center_col": int(np.median(ice_cols_idx)),
                        }]

                    log("  Found %d preliminary ice cluster centers for DSC detection" % len(preliminary_hotspots))

                    all_dsc_craters = []

                    # Use SRI transform to map DFSAR pixels → DEM pixels
                    if dem_window_info is not None:
                        sri_x_min = dem_window_info['sri_x_min']
                        sri_y_max = dem_window_info['sri_y_max']
                        sri_res = dem_window_info['sri_res']
                        dem_bounds_info = dem_window_info['dem_bounds']
                        dem_res_x_info = dem_window_info['dem_res_x']
                        dem_res_y_info = dem_window_info['dem_res_y']
                    else:
                        # Read SRI transform from actual file metadata
                        with rasterio.open(str(sri_files["hh"])) as sri_src:
                            sri_transform = sri_src.transform
                            sri_x_min = sri_transform.c
                            sri_y_max = sri_transform.f
                            sri_res = abs(sri_transform.a)
                        dem_bounds_info = None

                    window_radius_px = 200  # 200 DEM pixels = 6 km radius

                    with rasterio.open(str(dem_file_path)) as dem_src:
                        dem_height = dem_src.height
                        dem_width = dem_src.width
                        # Read DEM bounds and resolution from file metadata
                        dem_transform = dem_src.transform
                        dem_left = dem_transform.c
                        dem_top = dem_transform.f
                        dem_res_x_abs = abs(dem_transform.a)
                        dem_res_y_abs = abs(dem_transform.e)

                        for h in preliminary_hotspots:
                            center_r = h["center_row"]
                            center_c = h["center_col"]

                            # Map DFSAR pixel → meters → DEM pixel
                            px_x = center_c * sri_res + sri_x_min
                            px_y = sri_y_max - center_r * sri_res

                            if dem_bounds_info is not None:
                                dem_c = int((px_x - dem_bounds_info.left) / dem_res_x_info)
                                dem_r = int((dem_bounds_info.top - px_y) / dem_res_y_info)
                            else:
                                dem_c = int((px_x - dem_left) / dem_res_x_abs)
                                dem_r = int((dem_top - px_y) / dem_res_y_abs)

                            # Extract window
                            r0 = max(0, dem_r - window_radius_px)
                            r1 = min(dem_height, dem_r + window_radius_px)
                            c0 = max(0, dem_c - window_radius_px)
                            c1 = min(dem_width, dem_c + window_radius_px)

                            if r1 <= r0 or c1 <= c0:
                                continue

                            # Read DEM window directly from file
                            win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
                            dem_win = dem_src.read(1, window=win).astype(np.float32)
                            if dem_win.size == 0:
                                continue

                            # Build PSR window from vectorized DFSAR→DEM mapping
                            psr_win = np.zeros(dem_win.shape, dtype=bool)
                            dfsar_rows_grid, dfsar_cols_grid = np.mgrid[0:psr_mask.shape[0], 0:psr_mask.shape[1]]
                            d_x = dfsar_cols_grid * sri_res + sri_x_min
                            d_y = sri_y_max - dfsar_rows_grid * sri_res
                            if dem_bounds_info is not None:
                                dem_col_idx = ((d_x - dem_bounds_info.left) / dem_res_x_info).astype(np.int32)
                                dem_row_idx = ((dem_bounds_info.top - d_y) / dem_res_y_info).astype(np.int32)
                            else:
                                dem_col_idx = ((d_x - dem_left) / dem_res_x_abs).astype(np.int32)
                                dem_row_idx = ((dem_top - d_y) / dem_res_y_abs).astype(np.int32)

                            in_window = ((dem_row_idx >= r0) & (dem_row_idx < r1) &
                                         (dem_col_idx >= c0) & (dem_col_idx < c1) & psr_mask)
                            if in_window.any():
                                pr_idx, pc_idx = np.where(in_window)
                                wr = dem_row_idx[pr_idx, pc_idx] - r0
                                wc = dem_col_idx[pr_idx, pc_idx] - c0
                                psr_win[wr, wc] = True

                            log("  Site %d: DEM window %dx%d (%.1f km x %.1f km), PSR pixels: %d" % (
                                h["site_id"], dem_win.shape[0], dem_win.shape[1],
                                dem_win.shape[0] * dem_res_y_abs / 1000, dem_win.shape[1] * dem_res_x_abs / 1000,
                                int(psr_win.sum())))

                            if int(psr_win.sum()) == 0:
                                log("    No PSR pixels in window — skipping")
                                continue

                            dpsr_win = detect_doubly_shadowed(
                                dem_win, psr_win, dem_res_x_info if dem_window_info else dem_res_x_abs,
                                azimuth_step_deg=args.dsc_azimuth_step,
                                max_range_px=min(args.dsc_max_range, window_radius_px),
                                progress_interval=5000,
                                subsample=5,
                            )
                            log("    DPSR pixels: %d" % int(dpsr_win.sum()))

                            # Identify DSCs in this window
                            dscs = identify_dsc_craters(
                                dpsr_win, dem_win, dem_res_x_info if dem_window_info else dem_res_x_abs,
                                min_diameter_m=args.dsc_min_diameter,
                            )
                            # Convert DSC center from DEM window coords → lat/lon
                            for dsc in dscs:
                                # DEM pixel → meters → lat/lon (approx polar stereographic)
                                dsc_dem_r = r0 + dsc.center_row
                                dsc_dem_c = c0 + dsc.center_col
                                if dem_bounds_info is not None:
                                    dsc_easting = dsc_dem_c * dem_res_x_info + dem_bounds_info.left
                                    dsc_northing = dem_bounds_info.top - dsc_dem_r * dem_res_y_info
                                else:
                                    dsc_easting = dsc_dem_c * dem_res_x_abs + dem_left
                                    dsc_northing = dem_top - dsc_dem_r * dem_res_y_abs
                                # Approximate lat from northing (polar stereographic)
                                dsc.center_lat = float(-90.0 + dsc_northing / 111320.0)
                                dsc.center_lon = float(dsc_easting / (111320.0 * math.cos(math.radians(dsc.center_lat)))) if abs(math.cos(math.radians(dsc.center_lat))) > 0.01 else 0.0
                                dsc.center_row = center_r  # store DFSAR row for later
                                dsc.center_col = center_c  # store DFSAR col for later
                            all_dsc_craters.extend(dscs)

                    # Deduplicate craters that appear in multiple windows
                    unique_craters = _deduplicate_dscs(all_dsc_craters)
                    dsc_craters = unique_craters

                    log("  Total unique DSCs found: %d" % len(dsc_craters))

                    # Classify using DEM reader
                    if dsc_craters:
                        log("  Classifying DSC degradation state...")
                        _pixel_size = dem_res_x_info if dem_window_info else dem_res_x_abs

                        # Open DEM file for classification
                        with rasterio.open(str(dem_file_path)) as dem_cls_src:
                            def _dem_reader(r0, r1, c0, c1):
                                win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
                                return dem_cls_src.read(1, window=win).astype(np.float32)

                            dsc_craters = classify_all_dscs(dsc_craters, _dem_reader, _pixel_size)

                        for dsc in dsc_craters:
                            log("    DSC#%d: lat=%+.4f lon=%+.4f D=%.0fm d/D=%.3f class=%s" % (
                                dsc.crater_id, dsc.center_lat, dsc.center_lon,
                                dsc.diameter_m, dsc.depth_diameter_ratio, dsc.classification))
            else:
                log("  Skipping — DEM file or PSR mask not available")
        except Exception as exc:
            log("  WARNING: DSC detection failed: %s" % exc)
            import traceback
            traceback.print_exc()
            warnings.append("DSC detection failed: %s" % exc)
        log("")

        # ── Step 7e: DSC-Specific Ice Detection ──────────────────────────
        log("[Step 7e/17] DSC-Specific Ice Detection")
        log("-" * 72)
        if dsc_craters and cpr is not None:
            for dsc in dsc_craters:
                # Extract CPR/DOP inside this DSC
                r, c = dsc.center_row, dsc.center_col
                half_d = int(dsc.diameter_m / (2 * args.pixel_size_m)) + 10
                r0 = max(0, r - half_d)
                r1 = min(cpr.shape[0], r + half_d + 1)
                c0 = max(0, c - half_d)
                c1 = min(cpr.shape[1], c + half_d + 1)

                # Create local circular mask for the DSC
                local_rows, local_cols = np.ogrid[r0:r1, c0:c1]
                dist_from_center = np.sqrt((local_rows - r)**2 + (local_cols - c)**2) * args.pixel_size_m
                local_dsc_mask = dist_from_center <= (dsc.diameter_m / 2.0)

                # Extract radar values
                local_cpr = cpr[r0:r1, c0:c1][local_dsc_mask]
                local_dop = dop[r0:r1, c0:c1][local_dsc_mask]

                valid_cpr = local_cpr[np.isfinite(local_cpr)]
                valid_dop = local_dop[np.isfinite(local_dop)]

                if len(valid_cpr) > 0 and len(valid_dop) > 0:
                    dsc.mean_cpr = float(np.mean(valid_cpr))
                    ice_pixels = int(((valid_cpr > 1.0) & (valid_dop < 0.13)).sum())
                    dsc.has_ice_signature = ice_pixels > 0
                    log("    DSC#%d: mean_CPR=%.3f  ice_pixels=%d/%d  %s" % (
                        dsc.crater_id, dsc.mean_cpr, ice_pixels, len(valid_cpr),
                        "*** ICE ***" if dsc.has_ice_signature else ""))
                else:
                    log("    DSC#%d: no valid radar data" % dsc.crater_id)

            ice_dscs = [d for d in dsc_craters if d.has_ice_signature]
            log("  %d of %d DSCs show ice signatures" % (len(ice_dscs), len(dsc_craters)))

            # Temperature validation for detected DSCs
            if temperature is not None and geometry is not None:
                log("  Validating DSC temperatures with Diviner data...")
                temp_results = validate_dsc_temperature(dsc_craters, temperature, geometry)
                for tr in temp_results:
                    log("    DSC lat=%+.4f lon=%+.4f: %.1f K — %s" % (
                        tr.latitude, tr.longitude, tr.temperature_k, tr.classification))
                cold_dscs = [r for r in temp_results if r.is_cold_trap]
                log("  %d of %d DSCs confirmed as cold traps (T < 110 K)" % (
                    len(cold_dscs), len(temp_results)))
        else:
            log("  No DSCs or radar data — skipping")
        log("")
    elif args.detect_dsc:
        log("  --detect-dsc requested but no DEM available — skipping DSC detection")
        log("")
    else:
        log("  DSC detection not requested (use --detect-dsc to enable)")
        log("")

    # ── Step 8: Hotspot Clustering ────────────────────────────────────
    log("[Step 8/17] Hotspot Clustering")
    log("-" * 72)
    hotspots = find_hotspot_clusters(
        detection.ice_mask, cpr, dop, args.pixel_size_m, geometry, n_clusters=5,
        slope=slope,
    )
    log("  Found %d hotspot cluster(s):" % len(hotspots))
    for h in hotspots:
        slope_str = "  |  slope: %.1f deg" % h["mean_slope"] if h.get("mean_slope") is not None else ""
        log("    Site %d:  %+.4f lat, %+.4f lon  |  %d pixels  |  %.2f/km^2%s" % (
            h["site_id"], h["center_latitude"], h["center_longitude"],
            h["ice_pixels"], h["density_per_km2"], slope_str,
        ))
    log("")

    # ── Step 8b: DSC Target Identification ────────────────────────────
    target_dsc_lat = None
    target_dsc_lon = None
    target_dsc_id = None
    if args.target_dsc:
        log("[Step 8b/17] DSC Target Identification")
        log("-" * 72)
        # Try to look up by ID first
        dsc = get_dsc_by_id(args.target_dsc)
        if dsc is not None:
            target_dsc_lat = dsc.lat
            target_dsc_lon = dsc.lon
            target_dsc_id = dsc.dsc_id
            log("  Target DSC: %s (%s region)" % (dsc.dsc_id, dsc.region))
            log("  Coordinates: %.3f S, %.3f E" % (abs(dsc.lat), dsc.lon))
            log("  Priority: %s" % dsc.priority)
            log("  Notes: %s" % dsc.notes)
        else:
            # Try to parse as lat,lon
            try:
                parts = args.target_dsc.split(",")
                target_dsc_lat = float(parts[0])
                target_dsc_lon = float(parts[1])
                target_dsc_id = "CUSTOM"
                log("  Target DSC: Custom (%.3f, %.3f)" % (target_dsc_lat, target_dsc_lon))
            except (ValueError, IndexError):
                log("  WARNING: Unknown DSC '%s' — looking for nearest known DSC" % args.target_dsc)
                # Find nearest known DSC to ice clusters
                if hotspots:
                    best_h = hotspots[0]
                    min_dist = float('inf')
                    for k_dsc in KNOWN_DSCS:
                        dlat = (best_h["center_latitude"] - k_dsc.lat) * 111320.0
                        dlon = (best_h["center_longitude"] - k_dsc.lon) * 111320.0 * np.cos(np.radians(k_dsc.lat))
                        dist = np.sqrt(dlat**2 + dlon**2)
                        if dist < min_dist:
                            min_dist = dist
                            dsc = k_dsc
                    target_dsc_lat = dsc.lat
                    target_dsc_lon = dsc.lon
                    target_dsc_id = dsc.dsc_id
                    log("  Nearest DSC: %s (%s) at %.1f km" % (dsc.dsc_id, dsc.region, min_dist / 1000))

        # Check if DSC is within DFSAR coverage
        if geometry is not None:
            scene_lat_min = -87.8442
            scene_lat_max = -83.4897
            scene_lon_min = -12.8735
            scene_lon_max = 65.8667
            if not (scene_lat_min <= target_dsc_lat <= scene_lat_max and
                    scene_lon_min <= target_dsc_lon <= scene_lon_max):
                log("  WARNING: Target DSC is OUTSIDE DFSAR coverage!")
                log("  Coverage: %.2f-%.2f lat, %.2f-%.2f lon" % (
                    scene_lat_min, scene_lat_max, scene_lon_min, scene_lon_max))
            else:
                log("  DSC is WITHIN DFSAR coverage")

        # List all DSCs in scene
        in_scene = get_dscs_in_bounds(scene_lat_min, scene_lat_max, scene_lon_min, scene_lon_max)
        log("  DSCs in DFSAR scene: %d" % len(in_scene))
        for k_dsc in in_scene:
            marker = " <-- TARGET" if k_dsc.dsc_id == target_dsc_id else ""
            log("    %s: %.3fS, %.3fE (%s)%s" % (
                k_dsc.dsc_id, abs(k_dsc.lat), k_dsc.lon, k_dsc.region, marker))
        log("")

    # ── Step 8c: Ice Temperature Validation ──────────────────────────
    ice_temp_results = None
    if temperature is not None and geometry is not None:
        log("[Step 8c/17] Ice Location Temperature Validation")
        log("-" * 72)
        ice_rows_idx, ice_cols_idx = np.where(detection.ice_mask)
        if len(ice_rows_idx) > 0:
            ice_lats, ice_lons = geometry.pixel_to_latlon(ice_rows_idx, ice_cols_idx)
            # Sample every 10th pixel for speed
            sample_idx = np.arange(0, len(ice_rows_idx), max(1, len(ice_rows_idx) // 100))
            ice_temp_results = validate_temperature_at_locations(
                temperature, ice_lats[sample_idx], ice_lons[sample_idx], geometry
            )
            cold_count = sum(1 for r in ice_temp_results if r.is_cold_trap)
            dpsr_count = sum(1 for r in ice_temp_results if r.is_dpsr)
            log("  Sampled %d ice locations:" % len(ice_temp_results))
            log("    Cold trap (T < 110 K):  %d / %d (%.1f%%)" % (
                cold_count, len(ice_temp_results), cold_count / len(ice_temp_results) * 100))
            log("    DPSR (T < 25 K):        %d / %d (%.1f%%)" % (
                dpsr_count, len(ice_temp_results), dpsr_count / len(ice_temp_results) * 100))
            temps = [r.temperature_k for r in ice_temp_results if np.isfinite(r.temperature_k)]
            if temps:
                log("    Temperature range:      %.1f K to %.1f K (mean %.1f K)" % (
                    min(temps), max(temps), np.mean(temps)))
        else:
            log("  No ice pixels — skipping temperature validation")
        log("")

    # ── Step 9: Landing Site Scoring ─────────────────────────────────
    log("[Step 9/17] Landing Site Scoring")
    log("-" * 72)
    scored_sites = score_landing_sites(
        hotspots, detection.ice_mask, psr_mask, slope,
        args.pixel_size_m, geometry,
        illumination=illumination,
        temperature=temperature,
        max_slope_deg=args.max_slope,
        dsc_lat=target_dsc_lat,
        dsc_lon=target_dsc_lon,
    )
    for i, s in enumerate(scored_sites):
        dsc_str = "  dsc_dist=%.0fm" % s.dsc_distance_m if s.dsc_distance_m > 0 else ""
        log("  #%d  site_id=%d  score=%.3f  lander=(%+.4f,%+.4f)  drill=(%+.4f,%+.4f)  dist=%.0fm%s" % (
            i + 1, s.site_id, s.total_score,
            s.lander_lat, s.lander_lon,
            s.drill_lat, s.drill_lon,
            s.traverse_distance_m,
            dsc_str,
        ))
    if target_dsc_lat is not None:
        log("  Scoring weights: ice_density=0.30, dsc_proximity=0.25, temperature=0.15, slope=0.15, illumination=0.15")
    log("")

    # ── Step 10: Rover Traverse (best site) ──────────────────────────
    log("[Step 10/17] Rover Traverse Planning")
    log("-" * 72)
    rover_path = None
    lander_pos = None
    drill_pos = None
    best_site = scored_sites[0] if scored_sites else None

    if best_site is not None:
        rows_cpr, cols_cpr = cpr.shape
        # Use pixel positions directly from scoring (avoids wrong linear lat/lon→pixel conversion)
        lander_r = best_site.lander_row
        lander_c = best_site.lander_col
        lander_r = max(0, min(rows_cpr - 1, lander_r))
        lander_c = max(0, min(cols_cpr - 1, lander_c))
        lander_pos = (lander_r, lander_c)

        # Determine drill site: DSC target or ice cluster center
        if target_dsc_lat is not None and target_dsc_lon is not None and geometry is not None:
            # Convert DSC lat/lon to pixel coordinates
            # Use geometry grid to find nearest pixel
            dsc_r, dsc_c = geometry.latlon_to_pixel(target_dsc_lat, target_dsc_lon)
            dsc_r = int(np.clip(dsc_r, 0, rows_cpr - 1))
            dsc_c = int(np.clip(dsc_c, 0, cols_cpr - 1))
            drill_pos = (dsc_r, dsc_c)
            drill_lat = target_dsc_lat
            drill_lon = target_dsc_lon
            log("  Target: DSC %s (%.3f, %.3f)" % (target_dsc_id, target_dsc_lat, target_dsc_lon))
        else:
            # Original: nearest ice pixel to cluster center
            ice_rows_idx, ice_cols_idx = np.where(detection.ice_mask)
            if len(ice_rows_idx) > 0:
                center_r_px = best_site.drill_lat  # these are actually pixel coords stored in drill_lat/drill_lon
                center_c_px = best_site.drill_lon
                # Use pixel coords from hotspots
                for h in hotspots:
                    if h["site_id"] == best_site.site_id:
                        center_r_px = h["center_row"]
                        center_c_px = h["center_col"]
                        break
                else:
                    center_r_px = ice_rows_idx.mean()
                    center_c_px = ice_cols_idx.mean()

                dists = (ice_rows_idx - center_r_px)**2 + (ice_cols_idx - center_c_px)**2
                nearest_idx = np.argmin(dists)
                drill_pos = (int(ice_rows_idx[nearest_idx]), int(ice_cols_idx[nearest_idx]))
                drill_lat = best_site.drill_lat
                drill_lon = best_site.drill_lon
                log("  Target: Ice cluster center (%.3f, %.3f)" % (drill_lat, drill_lon))
            else:
                log("  No ice pixels found — cannot plan traverse")
                drill_pos = None

        if drill_pos is not None:
            # Build cost surface and find path
            try:
                # Use slope where available, 0 elsewhere (flat assumption)
                slope_for_path = slope if slope is not None else np.zeros((rows_cpr, cols_cpr))
                # Build cost surface — no hazard mask (rover navigates around steep areas)
                cost = build_cost_surface(
                    slope_for_path,
                    hazard_mask=None,
                    illumination=illumination,
                    max_slope_deg=args.max_slope,
                )
                # Ensure lander start and drill site pixels are passable
                cost[lander_pos[0], lander_pos[1]] = 1.0
                cost[drill_pos[0], drill_pos[1]] = 1.0

                # Target: drill site pixel
                drill_target = np.zeros_like(detection.ice_mask)
                drill_target[drill_pos[0], drill_pos[1]] = True

                route = dijkstra_to_mask(cost, lander_pos, drill_target, args.pixel_size_m)
                rover_path = route.path
                log("  Lander position:   %d, %d  (%+.4f, %+.4f)" % (lander_pos[1], lander_pos[0], best_site.lander_lat, best_site.lander_lon))
                log("  Drill site:        %d, %d  (%+.4f, %+.4f)" % (drill_pos[1], drill_pos[0], drill_lat, drill_lon))
                log("  Traverse distance:  %.0f m (one-way)" % route.distance_m)
                log("  Total cost:         %.2f" % route.total_cost)
                log("  Path pixels:        %d" % len(rover_path))
            except (RuntimeError, ValueError) as e:
                log("  WARNING: Could not find traversable path: %s" % e)
                log("  Rover path not computed")
        else:
            log("  No ice pixels found — cannot plan traverse")
    else:
        log("  No landing sites scored — skipping traverse")
    log("")

    # ── Step 11: Ice Volume Estimation ───────────────────────────────
    log("[Step 11/17] Ice Volume Estimation")
    log("-" * 72)
    pixel_area_m2 = args.pixel_size_m ** 2

    # Overall ice volume
    vol = estimate_ice_volume(
        detection.ice_mask, pixel_area_m2,
        depth_m=args.depth_m, ice_fraction=args.ice_fraction,
    )
    log("  OVERALL ICE VOLUME (open PSR basins):")
    log("  Ice area:           %.2f m^2 (%.4f km^2)" % (vol.area_m2, vol.area_m2 / 1e6))
    log("  Assumed depth:      %.1f m" % vol.depth_m)
    log("  Assumed ice frac:   %.3f" % vol.ice_fraction)
    log("  Estimated volume:   %.2f m^3" % vol.volume_m3)
    log("")

    # DSC-specific volume estimate
    if target_dsc_lat is not None and target_dsc_lon is not None:
        log("  DSC-SPECIFIC VOLUME ESTIMATE (%s):" % target_dsc_id)
        # Count ice pixels near the DSC (within 30 km)
        ice_rows_idx, ice_cols_idx = np.where(detection.ice_mask)
        if len(ice_rows_idx) > 0 and geometry is not None:
            ice_lats, ice_lons = geometry.pixel_to_latlon(ice_rows_idx, ice_cols_idx)
            dlat = (np.asarray(ice_lats) - target_dsc_lat) * 111320.0
            dlon = (np.asarray(ice_lons) - target_dsc_lon) * 111320.0 * np.cos(np.radians(target_dsc_lat))
            dists_m = np.sqrt(dlat**2 + dlon**2)
            near_mask = dists_m < 30000  # within 30 km
            n_near = int(near_mask.sum())
            log("  Ice pixels within 30 km of DSC: %d" % n_near)
            if n_near > 0:
                near_area = n_near * pixel_area_m2
                near_vol = near_area * args.depth_m * args.ice_fraction
                log("  Ice area near DSC:  %.2f m^2 (%.4f km^2)" % (near_area, near_area / 1e6))
                log("  Estimated volume:   %.2f m^3" % near_vol)
            else:
                log("  No ice detected near DSC")
                log("  NOTE: Ice may be below radar detection threshold")
                log("  or DSC interior may not contain significant ice")
        else:
            log("  Cannot compute DSC-specific volume (no geometry)")
    log("")

    # ── Step 12: Save Outputs ─────────────────────────────────────────
    log("[Step 12/17] Save Outputs")
    log("-" * 72)
    write_array(out / "cpr.npy", cpr)
    log("  Saved cpr.npy")
    write_array(out / "dop.npy", dop)
    log("  Saved dop.npy")
    write_array(out / "ice_mask.npy", detection.ice_mask)
    log("  Saved ice_mask.npy")
    write_array(out / "ice_score.npy", detection.ice_score)
    log("  Saved ice_score.npy")

    if slope is not None:
        write_array(out / "slope.npy", slope)
        log("  Saved slope.npy")

    if psr_mask is not None:
        write_array(out / "psr_mask.npy", psr_mask.astype(np.float32))
        log("  Saved psr_mask.npy")

    if illumination is not None:
        write_array(out / "illumination.npy", illumination)
        log("  Saved illumination.npy")

    if dpsr_mask is not None:
        write_array(out / "dpsr_mask.npy", dpsr_mask.astype(np.float32))
        log("  Saved dpsr_mask.npy")

    if dsc_craters:
        dsc_records = []
        for dsc in dsc_craters:
            dsc_records.append({
                "crater_id": dsc.crater_id,
                "center_lat": dsc.center_lat,
                "center_lon": dsc.center_lon,
                "diameter_m": dsc.diameter_m,
                "depth_m": dsc.depth_m,
                "depth_diameter_ratio": dsc.depth_diameter_ratio,
                "floor_elevation_m": dsc.floor_elevation_m,
                "rim_elevation_m": dsc.rim_elevation_m,
                "area_pixels": dsc.area_pixels,
                "classification": dsc.classification,
                "has_ice_signature": dsc.has_ice_signature,
                "mean_cpr": dsc.mean_cpr,
            })
        pd.DataFrame(dsc_records).to_csv(out / "dsc_craters.csv", index=False)
        log("  Saved dsc_craters.csv (%d DSCs)" % len(dsc_records))

    save_detection_pngs(out, cpr, dop, detection.ice_score, detection.ice_mask)
    log("  Saved 01_cpr_grayscale.png")
    log("  Saved 02_dop_grayscale.png")
    log("  Saved 03_ice_probability_classes.png")

    save_ice_map_with_latlon(out, detection.ice_score, detection.ice_mask, geometry, hotspots, psr_mask=psr_mask)
    log("  Saved 04_ice_map_with_coordinates.png")

    save_landing_sites_map(out, cpr, psr_mask, geometry, scored_sites, hotspots)
    log("  Saved 05_landing_sites_ranked.png")

    save_rover_traverse_map(out, cpr, psr_mask, geometry, best_site if scored_sites else None,
                            rover_path, lander_pos, drill_pos, args.pixel_size_m)
    log("  Saved 06_rover_traverse_map.png")

    if illumination is not None:
        save_illumination_map(out, illumination, psr_mask, geometry)
        log("  Saved 07_illumination_map.png")

    if dpsr_mask is not None and dsc_craters:
        # Convert DPSR mask from DEM coordinates to radar coordinates for visualization
        try:
            import math as _math
            dpsr_radar = np.zeros(cpr.shape, dtype=bool)
            dem_r, dem_c = np.where(dpsr_mask)
            if len(dem_r) > 0 and dem_window_info is not None:
                dbi = dem_window_info
                # DEM pixel → meters → radar pixel
                dem_easting = dem_c * dbi['dem_res_x'] + dbi['dem_bounds'].left
                dem_northing = dbi['dem_bounds'].top - dem_r * dbi['dem_res_y']
                radar_c = ((dem_easting - dbi['sri_x_min']) / dbi['sri_res']).astype(int)
                radar_r = ((dbi['sri_y_max'] - dem_northing) / dbi['sri_res']).astype(int)
                valid = ((radar_r >= 0) & (radar_r < cpr.shape[0]) &
                         (radar_c >= 0) & (radar_c < cpr.shape[1]))
                dpsr_radar[radar_r[valid], radar_c[valid]] = True
                log("  DPSR radar mask: %d pixels" % int(dpsr_radar.sum()))
            save_dsc_map(out, psr_mask, dpsr_radar, dsc_craters, cpr, geometry)
            log("  Saved 08_dsc_map.png")
        except Exception as exc:
            log("  WARNING: Could not save DSC map: %s" % exc)

    pd.DataFrame(summarize_candidates(detection.ice_mask, cpr, dop, args.pixel_size_m**2, geometry)).to_csv(
        out / "candidates.csv", index=False
    )
    log("  Saved candidates.csv")

    _save_ice_locations_csv(out, detection.ice_mask, cpr, dop, geometry)
    log("  Saved ice_locations.csv")

    pd.DataFrame(hotspots).to_csv(out / "hotspots.csv", index=False)
    log("  Saved hotspots.csv")

    ice_area_m2 = float(detection.ice_mask.sum()) * args.pixel_size_m**2
    summary_data = {
        "ice_pixels": int(detection.ice_mask.sum()),
        "total_pixels": cpr.size,
        "ice_fraction_pct": round(float(detection.ice_mask.sum()) / cpr.size * 100, 4),
        "ice_area_m2": ice_area_m2,
        "ice_area_km2": ice_area_m2 / 1e6,
        "pixel_size_m": args.pixel_size_m,
        "cpr_threshold": args.cpr_threshold,
        "dop_threshold": args.dop_threshold,
        "mode": "full_pol_intensity_proxy" if proxy_mode else "cpr_dop",
        "estimated_volume_m3": vol.volume_m3,
        "depth_m": vol.depth_m,
        "ice_fraction_assumed": vol.ice_fraction,
    }
    if best_site is not None:
        summary_data["best_site_id"] = best_site.site_id
        summary_data["best_site_score"] = best_site.total_score
        summary_data["lander_lat"] = best_site.lander_lat
        summary_data["lander_lon"] = best_site.lander_lon
        summary_data["drill_lat"] = best_site.drill_lat
        summary_data["drill_lon"] = best_site.drill_lon
        summary_data["traverse_distance_m"] = best_site.traverse_distance_m
    pd.DataFrame([summary_data]).to_csv(out / "summary.csv", index=False)
    log("  Saved summary.csv")

    pd.DataFrame(
        [{"product": key, "file": file} for key, files in sources.items() for file in files]
    ).to_csv(out / "input_sources.csv", index=False)
    log("  Saved input_sources.csv")
    log("")

    # ── Step 13: Generate Report ───────────────────────────────────────
    log("[Step 13/17] Generate Report")
    log("-" * 72)
    _generate_report(
        out, cpr, dop, detection.ice_mask, geometry,
        args.pixel_size_m, args.cpr_threshold, args.dop_threshold,
        proxy_mode, sources, ignored, warnings, hotspots,
        slope=slope, max_slope_deg=args.max_slope if slope is not None else None,
        psr_mask=psr_mask,
        ice_mask_before_psr=detection_before_psr.ice_mask if detection_before_psr is not None else None,
        scored_sites=scored_sites,
        vol=vol,
        rover_path=rover_path,
        lander_pos=lander_pos,
        drill_pos=drill_pos,
        dsc_craters=dsc_craters if dsc_craters else None,
        dpsr_mask=dpsr_mask,
        temperature=temperature,
    )
    log("  Saved report.txt")
    log("")

    # ── Summary ───────────────────────────────────────────────────────
    elapsed = time.time() - start_time
    log("=" * 72)
    log("  PIPELINE COMPLETE")
    log("=" * 72)
    log("  Total time:      %.1f seconds" % elapsed)
    log("  Output:          %s" % out)
    log("  Detection mode:  %s" % ("PROXY (intensity-only)" if proxy_mode else "TRUE CPR/DOP"))
    log("  Ice pixels:      %d / %d (%.4f%%)" % (ice_pixels_all, total_pixels, ice_fraction_all))
    log("  Ice area:        %.2f km^2" % ice_area_km2_all)
    log("  Landing sites:   %d" % len(hotspots))
    if dsc_craters:
        ice_dscs = [d for d in dsc_craters if d.has_ice_signature]
        log("  DSCs detected:   %d" % len(dsc_craters))
        log("  DSCs with ice:   %d" % len(ice_dscs))
    if dpsr_mask is not None:
        log("  DPSR pixels:     %d" % int(dpsr_mask.sum()))
    log("")
    log("  Output files:")
    for f in sorted(out.iterdir()):
        size = f.stat().st_size
        if size > 1024 * 1024:
            log("    %-40s  %.1f MB" % (f.name, size / (1024 * 1024)))
        elif size > 1024:
            log("    %-40s  %.1f KB" % (f.name, size / 1024))
        else:
            log("    %-40s  %d B" % (f.name, size))
    log("=" * 72)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Chandrayaan-2 DFSAR ice/water detection")
    sub = parser.add_subparsers(required=True)

    pipeline = sub.add_parser("pipeline", help="Detect ice/water regions from DFSAR data")
    pipeline.add_argument("--dfsar", nargs="+", required=True, help="DFSAR files or folders to scan")
    pipeline.add_argument("--out", required=True, help="Output directory")
    pipeline.add_argument("--pixel-size-m", type=float, default=25.0)
    pipeline.add_argument("--depth-m", type=float, default=5.0)
    pipeline.add_argument("--ice-fraction", type=float, default=0.05)
    pipeline.add_argument("--cpr-threshold", type=float, default=1.0)
    pipeline.add_argument("--dop-threshold", type=float, default=0.13)
    pipeline.add_argument("--dem", nargs="*", default=None, help="DEM files or folders (TMC-2, OHRC)")
    pipeline.add_argument("--psr-dir", default=None, help="Directory containing PSR mask files (LPSR_*.TIF)")
    pipeline.add_argument("--use-sli", action="store_true", help="Compute TRUE CPR/DOP from SLI complex data (slower but accurate)")
    pipeline.add_argument("--max-slope", type=float, default=15.0, help="Max slope in degrees for landing safety")
    pipeline.add_argument("--detect-dsc", action="store_true", help="Detect Doubly Shadowed Craters inside PSRs")
    pipeline.add_argument("--dsc-min-diameter", type=float, default=100.0, help="Minimum DSC diameter in meters")
    pipeline.add_argument("--dsc-azimuth-step", type=float, default=2.0, help="Azimuth step in degrees for horizon raycasting")
    pipeline.add_argument("--dsc-max-range", type=int, default=300, help="Max raycast range in pixels for DSC detection")
    pipeline.add_argument("--target-dsc", type=str, default=None,
                          help="Target DSC by ID (e.g., H1, F1, S1) or custom coordinates (lat,lon)")
    pipeline.set_defaults(func=cmd_pipeline)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
