from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .geometry import GeometryGrid
from .path import build_cost_surface
from .temperature import temperature_score, COLD_TRAP_THRESHOLD_K


@dataclass(frozen=True)
class LandingSiteScore:
    site_id: int
    ice_density: float
    ice_pixels: int
    proximity_score: float
    slope_score: float
    illumination_score: float
    dsc_proximity_score: float
    temperature_score: float
    total_score: float
    lander_lat: float
    lander_lon: float
    drill_lat: float
    drill_lon: float
    traverse_distance_m: float
    dsc_distance_m: float = 0.0
    lander_temperature_k: float = 0.0
    lander_row: int = 0
    lander_col: int = 0


def _normalize(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr, dtype="float64")
    mn, mx = float(np.nanmin(arr)), float(np.nanmax(arr))
    if mx - mn < 1e-12:
        return np.full_like(arr, 0.5)
    return (arr - mn) / (mx - mn)


def score_landing_sites(
    hotspots: list[dict],
    ice_mask: np.ndarray,
    psr_mask: np.ndarray | None,
    slope: np.ndarray | None,
    pixel_size_m: float,
    geometry: GeometryGrid | None,
    illumination: np.ndarray | None = None,
    temperature: np.ndarray | None = None,
    max_slope_deg: float = 8.0,
    lander_buffer_px: int = 10,
    dsc_lat: float | None = None,
    dsc_lon: float | None = None,
) -> list[LandingSiteScore]:
    """Score landing sites based on multi-criteria weighting.

    Criteria:
      1. Ice density (30%) — more ice = higher score
      2. DSC proximity (25%) — closer to target DSC = better
      3. Temperature (15%) — colder = better for ice stability
      4. Slope (15%) — flatter terrain = safer landing
      5. Illumination (15%) — more sunlight = better for solar power

    When dsc_lat/dsc_lon are provided, DSC proximity becomes a major criterion.
    Lander is placed OUTSIDE the PSR (needs sunlight), near the PSR boundary.
    Drill site is at the DSC center (if provided) or ice cluster centroid.
    """
    if not hotspots:
        return []

    rows, cols = ice_mask.shape

    # Determine weights based on whether DSC target is provided
    if dsc_lat is not None and dsc_lon is not None:
        # DSC-focused weights
        w_density = 0.30
        w_dsc_prox = 0.25
        w_temp = 0.15
        w_slope = 0.15
        w_illum = 0.15
    else:
        # Ice-focused weights (no DSC target)
        w_density = 0.40
        w_dsc_prox = 0.0
        w_temp = 0.0
        w_slope = 0.20
        w_illum = 0.15

    raw_scores = []
    for h in hotspots:
        site_id = h["site_id"]
        center_r = h["center_row"]
        center_c = h["center_col"]
        ice_px = h["ice_pixels"]
        density = h["density_per_km2"]

        # ── Find lander position: nearest non-PSR pixel with safe slope ──
        lander_r, lander_c = _find_lander_position(
            ice_mask, psr_mask, center_r, center_c, lander_buffer_px,
            slope=slope, max_slope_deg=max_slope_deg,
        )

        # ── Lander lat/lon ──
        if geometry is not None:
            lander_lat, lander_lon = geometry.pixel_to_latlon(float(lander_r), float(lander_c))
        else:
            lander_lat = lander_lon = 0.0

        # ── Proximity score: inverse distance from lander to drill site ──
        dist_m = pixel_size_m * ((lander_r - center_r)**2 + (lander_c - center_c)**2)**0.5
        proximity_score = 1.0 / (1.0 + dist_m / 1000.0)

        # ── DSC proximity score: inverse distance from lander to DSC ──
        dsc_dist_m = 0.0
        dsc_proximity_score = 0.0
        if dsc_lat is not None and dsc_lon is not None and geometry is not None:
            dlat = (lander_lat - dsc_lat) * 111320.0  # meters
            dlon = (lander_lon - dsc_lon) * 111320.0 * np.cos(np.radians(dsc_lat))
            dsc_dist_m = float(np.sqrt(dlat**2 + dlon**2))
            dsc_proximity_score = 1.0 / (1.0 + dsc_dist_m / 1000.0)

        # ── Slope score: fraction of pixels below max_slope_deg near lander ──
        if slope is not None and np.any(np.isfinite(slope)):
            neighborhood = _neighborhood(lander_r, lander_c, 50, rows, cols)
            slope_local = slope[neighborhood]
            valid = np.isfinite(slope_local)
            if valid.any():
                slope_score = float(np.mean(slope_local[valid] < max_slope_deg))
            else:
                slope_score = 1.0
        else:
            slope_score = 1.0

        # ── Illumination score: mean illumination near lander ──
        if illumination is not None and np.any(np.isfinite(illumination)):
            neighborhood = _neighborhood(lander_r, lander_c, 30, rows, cols)
            illum_local = illumination[neighborhood]
            valid = np.isfinite(illum_local)
            if valid.any():
                illumination_score = float(np.mean(illum_local[valid]))
            else:
                illumination_score = 1.0
        else:
            illumination_score = 1.0

        # ── Temperature score: mean temperature near lander ──
        lander_temp_k = 0.0
        temp_score = 0.0
        if temperature is not None and np.any(np.isfinite(temperature)):
            neighborhood = _neighborhood(lander_r, lander_c, 10, rows, cols)
            temp_local = temperature[neighborhood]
            valid = np.isfinite(temp_local)
            if valid.any():
                lander_temp_k = float(np.mean(temp_local[valid]))
                temp_score = temperature_score(lander_temp_k)
            else:
                temp_score = 0.0
        else:
            temp_score = 0.5  # neutral when no temperature data

        # ── Weighted total ──
        total = (
            w_density * min(density / 100.0, 1.0)
            + w_dsc_prox * dsc_proximity_score
            + w_temp * temp_score
            + w_slope * slope_score
            + w_illum * illumination_score
        )

        raw_scores.append(LandingSiteScore(
            site_id=site_id,
            ice_density=density,
            ice_pixels=ice_px,
            proximity_score=proximity_score,
            slope_score=slope_score,
            illumination_score=illumination_score,
            dsc_proximity_score=dsc_proximity_score,
            temperature_score=temp_score,
            total_score=total,
            lander_lat=float(lander_lat),
            lander_lon=float(lander_lon),
            drill_lat=h["center_latitude"],
            drill_lon=h["center_longitude"],
            traverse_distance_m=dist_m,
            dsc_distance_m=dsc_dist_m,
            lander_temperature_k=lander_temp_k,
            lander_row=lander_r,
            lander_col=lander_c,
        ))

    # Re-rank by total_score descending
    raw_scores.sort(key=lambda s: s.total_score, reverse=True)
    return raw_scores


def _find_lander_position(
    ice_mask: np.ndarray,
    psr_mask: np.ndarray | None,
    center_r: float,
    center_c: float,
    buffer_px: int,
    slope: np.ndarray | None = None,
    max_slope_deg: float = 15.0,
) -> tuple[int, int]:
    """Find a safe lander position OUTSIDE PSR, near the ice cluster center.

    Strategy:
      1. Spiral outward to find nearest non-PSR pixel with safe slope
      2. If none found, take nearest non-PSR pixel (ignore slope — safety first)
      3. Only if no non-PSR pixels exist at all, fall back to center

    The lander MUST be outside PSR (needs sunlight for solar panels).
    """
    rows, cols = ice_mask.shape
    cr, cc = int(round(center_r)), int(round(center_c))

    if psr_mask is None:
        return cr, cc

    # Check if center is already outside PSR
    if 0 <= cr < rows and 0 <= cc < cols and not psr_mask[cr, cc]:
        if slope is None or not np.isfinite(slope[cr, cc]) or slope[cr, cc] <= max_slope_deg:
            return cr, cc

    # PASS 1: Find non-PSR pixel with safe slope (best case)
    fallback_nopsr = None  # nearest non-PSR regardless of slope
    max_radius = min(500, max(rows, cols))
    for radius in range(1, max_radius):
        candidates_safe = []
        for dr in range(-radius, radius + 1):
            for dc in [-radius, radius]:
                nr, nc = cr + dr, cc + dc
                if 0 <= nr < rows and 0 <= nc < cols and not psr_mask[nr, nc]:
                    # Track nearest non-PSR pixel as fallback
                    dist = (dr**2 + dc**2)**0.5
                    if fallback_nopsr is None or dist < fallback_nopsr[0]:
                        fallback_nopsr = (dist, nr, nc)
                    # Check slope
                    if slope is not None and np.isfinite(slope[nr, nc]) and slope[nr, nc] > max_slope_deg:
                        continue
                    candidates_safe.append((dist, nr, nc))
        if candidates_safe:
            candidates_safe.sort()
            return candidates_safe[0][1], candidates_safe[0][2]

    # PASS 2: Nearest non-PSR pixel (ignore slope — lander MUST be outside PSR)
    if fallback_nopsr is not None:
        return int(fallback_nopsr[1]), int(fallback_nopsr[2])

    # Last resort: return center (will be inside PSR — but nothing we can do)
    return min(cr, rows - 1), min(cc, cols - 1)


def _neighborhood(r: int, c: int, radius: int, rows: int, cols: int) -> tuple[np.ndarray, np.ndarray]:
    """Return row/col index arrays for a rectangular neighborhood."""
    r0 = max(0, r - radius)
    r1 = min(rows, r + radius + 1)
    c0 = max(0, c - radius)
    c1 = min(cols, c + radius + 1)
    rr = np.arange(r0, r1)
    cc = np.arange(c0, c1)
    return np.ix_(rr, cc)
