from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class VolumeEstimate:
    area_m2: float
    depth_m: float
    ice_fraction: float
    volume_m3: float


def estimate_ice_volume(
    ice_mask: np.ndarray,
    pixel_area_m2: float,
    depth_m: float = 5.0,
    ice_fraction: float = 0.05,
) -> VolumeEstimate:
    """Estimate ice volume in the upper regolith column."""
    area_m2 = float(np.count_nonzero(ice_mask) * pixel_area_m2)
    volume_m3 = area_m2 * float(depth_m) * float(ice_fraction)
    return VolumeEstimate(area_m2=area_m2, depth_m=float(depth_m), ice_fraction=float(ice_fraction), volume_m3=volume_m3)
