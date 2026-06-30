from __future__ import annotations

import numpy as np


def slope_degrees(dem: np.ndarray, pixel_size_m: float) -> np.ndarray:
    """Compute slope in degrees from a DEM and square pixel spacing."""
    dem = np.asarray(dem, dtype="float64")
    gy, gx = np.gradient(dem, pixel_size_m, pixel_size_m)
    return np.degrees(np.arctan(np.sqrt(gx * gx + gy * gy)))


def local_roughness(dem: np.ndarray, window: int = 5) -> np.ndarray:
    """Local elevation standard deviation using padded sliding windows."""
    if window % 2 == 0:
        raise ValueError("window must be odd")
    dem = np.asarray(dem, dtype="float64")
    pad = window // 2
    padded = np.pad(dem, pad, mode="edge")
    out = np.zeros_like(dem, dtype="float64")
    for r in range(dem.shape[0]):
        for c in range(dem.shape[1]):
            block = padded[r : r + window, c : c + window]
            out[r, c] = np.nanstd(block)
    return out


def terrain_hazard(
    slope: np.ndarray,
    roughness: np.ndarray | None = None,
    max_slope_deg: float = 15.0,
    max_roughness_m: float | None = None,
) -> np.ndarray:
    """Return boolean hazard mask from slope and optional roughness thresholds."""
    hazard = np.asarray(slope) > max_slope_deg
    if roughness is not None and max_roughness_m is not None:
        hazard |= np.asarray(roughness) > max_roughness_m
    return hazard
