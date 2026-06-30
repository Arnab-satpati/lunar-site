from __future__ import annotations

from dataclasses import dataclass

import numpy as np

EPS = 1e-12


@dataclass(frozen=True)
class DetectionResult:
    cpr: np.ndarray
    dop: np.ndarray
    ice_mask: np.ndarray
    ice_score: np.ndarray


def compute_cpr(same_circular: np.ndarray, opposite_circular: np.ndarray) -> np.ndarray:
    """Circular Polarization Ratio: same-sense echo power / opposite-sense echo power."""
    return np.asarray(same_circular, dtype="float64") / (np.asarray(opposite_circular, dtype="float64") + EPS)


def compute_dop_from_stokes(i: np.ndarray, q: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Degree of Polarization from Stokes parameters."""
    numerator = np.sqrt(np.square(q) + np.square(u) + np.square(v))
    return numerator / (np.asarray(i, dtype="float64") + EPS)


def compute_intensity_proxy_from_linear_pol(
    hh: np.ndarray,
    hv: np.ndarray,
    vh: np.ndarray,
    vv: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Proxy CPR/DOP/score from PRADAN intensity-only HH/HV/VH/VV rasters.

    True CPR and DOP require circular/Stokes products or complex full-pol data.
    This fallback uses intensity depolarization and total backscatter to produce
    candidate maps for visual triage when only calibrated linear-pol intensities
    are available.
    """
    hh = np.asarray(hh, dtype="float64")
    hv = np.asarray(hv, dtype="float64")
    vh = np.asarray(vh, dtype="float64")
    vv = np.asarray(vv, dtype="float64")
    cross = 0.5 * (hv + vh)
    co = 0.5 * (hh + vv)
    total = hh + hv + vh + vv + EPS

    depol_ratio = cross / (co + EPS)
    copol_balance = 1.0 - np.abs(hh - vv) / (hh + vv + EPS)
    brightness = total / (np.nanpercentile(total[np.isfinite(total)], 95) + EPS)
    brightness = np.clip(brightness, 0, 1)

    cpr_proxy = depol_ratio
    dop_proxy = 1.0 - np.clip(0.65 * depol_ratio + 0.35 * copol_balance, 0, 1)
    score = 0.45 * np.clip(depol_ratio / (np.nanpercentile(depol_ratio, 90) + EPS), 0, 1)
    score += 0.35 * copol_balance + 0.20 * brightness
    return cpr_proxy, dop_proxy, np.clip(score, 0, 1)


def detect_ice_proxy(
    cpr_proxy: np.ndarray,
    dop_proxy: np.ndarray,
    score: np.ndarray,
    cpr_threshold: float = 1.0,
    dop_threshold: float = 0.13,
) -> DetectionResult:
    """Detect ice candidates from intensity-only proxy products.

    Applies the same CPR > threshold AND DOP < threshold used for real
    circular-polarization products, but on the proxy values derived from
    HH/HV/VH/VV intensities.
    """
    cpr = np.asarray(cpr_proxy, dtype="float64")
    dop = np.asarray(dop_proxy, dtype="float64")
    score = np.asarray(score, dtype="float64")
    valid = np.isfinite(cpr) & np.isfinite(dop)
    mask = valid & (cpr > cpr_threshold) & (dop < dop_threshold)
    return DetectionResult(cpr=cpr, dop=dop, ice_mask=mask, ice_score=score)


def detect_ice(
    cpr: np.ndarray,
    dop: np.ndarray,
    psr_mask: np.ndarray | None = None,
    hazard_mask: np.ndarray | None = None,
    cpr_threshold: float = 1.0,
    dop_threshold: float = 0.13,
) -> DetectionResult:
    """Apply the refined Chandrayaan-2 DFSAR ice diagnostic."""
    cpr = np.asarray(cpr, dtype="float64")
    dop = np.asarray(dop, dtype="float64")
    valid = np.isfinite(cpr) & np.isfinite(dop)

    ice_mask = valid & (cpr > cpr_threshold) & (dop < dop_threshold)
    if psr_mask is not None:
        ice_mask &= np.asarray(psr_mask) > 0
    if hazard_mask is not None:
        ice_mask &= np.asarray(hazard_mask) <= 0

    cpr_component = np.clip((cpr - cpr_threshold) / 0.75, 0, 1)
    dop_component = np.clip((dop_threshold - dop) / dop_threshold, 0, 1)
    ice_score = 0.55 * cpr_component + 0.45 * dop_component
    ice_score[~valid] = 0
    if psr_mask is not None:
        ice_score *= (np.asarray(psr_mask) > 0)
    if hazard_mask is not None:
        ice_score *= (np.asarray(hazard_mask) <= 0)

    return DetectionResult(cpr=cpr, dop=dop, ice_mask=ice_mask, ice_score=ice_score)


def connected_components(mask: np.ndarray, min_pixels: int = 1) -> list[np.ndarray]:
    """Return 8-connected component masks using only NumPy and a small queue."""
    mask = np.asarray(mask, dtype=bool)
    seen = np.zeros(mask.shape, dtype=bool)
    components: list[np.ndarray] = []
    rows, cols = mask.shape

    for r in range(rows):
        for c in range(cols):
            if seen[r, c] or not mask[r, c]:
                continue
            queue = [(r, c)]
            seen[r, c] = True
            pixels: list[tuple[int, int]] = []
            while queue:
                rr, cc = queue.pop()
                pixels.append((rr, cc))
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        nr, nc = rr + dr, cc + dc
                        if 0 <= nr < rows and 0 <= nc < cols and not seen[nr, nc] and mask[nr, nc]:
                            seen[nr, nc] = True
                            queue.append((nr, nc))
            if len(pixels) >= min_pixels:
                comp = np.zeros(mask.shape, dtype=bool)
                rr, cc = zip(*pixels)
                comp[np.array(rr), np.array(cc)] = True
                components.append(comp)
    return components
