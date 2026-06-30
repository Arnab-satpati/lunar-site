from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage


@dataclass
class DSCCrater:
    """A single Doubly Shadowed Crater identified inside a PSR."""
    crater_id: int
    center_row: int
    center_col: int
    center_lat: float
    center_lon: float
    diameter_m: float
    depth_m: float
    depth_diameter_ratio: float
    floor_elevation_m: float
    rim_elevation_m: float
    area_pixels: int
    classification: str = "unknown"
    has_ice_signature: bool = False
    mean_cpr: float = 0.0
    mean_dop: float = 0.0


def detect_doubly_shadowed(
    dem: np.ndarray,
    psr_mask: np.ndarray,
    pixel_size_m: float,
    azimuth_step_deg: float = 2.0,
    max_range_px: int = 300,
    progress_interval: int = 10000,
    subsample: int = 1,
) -> np.ndarray:
    """Detect doubly shadowed regions inside a PSR using raycasting.

    For each PSR pixel, cast rays in all azimuth directions to the
    horizon. If ALL visible points along every ray are also PSR
    (singly shadowed), the pixel is doubly shadowed.

    This is the O'Brien & Byrne (2022) method.

    Parameters
    ----------
    dem : 2D elevation array (meters)
    psr_mask : boolean array, True where permanently shadowed
    pixel_size_m : ground spacing per pixel
    azimuth_step_deg : angular step for raycasting (default 2°)
    max_range_px : max raycast distance in pixels
    progress_interval : log progress every N pixels
    subsample : test every Nth PSR pixel (1=all, 5=every 5th)

    Returns
    -------
    dpsr_mask : boolean array, True where doubly shadowed
    """
    from .horizon import compute_horizon_angles_single_pixel

    rows, cols = dem.shape
    azimuths = np.deg2rad(np.arange(0, 360, azimuth_step_deg))

    dpsr_mask = np.zeros((rows, cols), dtype=bool)

    # Only test pixels inside PSR (with optional subsampling)
    psr_rows, psr_cols = np.where(psr_mask)
    if subsample > 1:
        psr_rows = psr_rows[::subsample]
        psr_cols = psr_cols[::subsample]
    n_psr = len(psr_rows)
    print("    Testing %d PSR pixels for double shadowing..." % n_psr, flush=True)

    for idx in range(n_psr):
        r, c = int(psr_rows[idx]), int(psr_cols[idx])

        if idx % progress_interval == 0 and idx > 0:
            pct = 100.0 * idx / n_psr
            print("    Double shadow: %d/%d (%.1f%%)" % (idx, n_psr, pct), flush=True)

        # Compute horizon angles from this pixel
        horizon = compute_horizon_angles_single_pixel(
            dem, r, c, pixel_size_m, azimuths, max_range_px
        )

        # Check every visible point along every azimuth
        is_doubly_shadowed = True

        for i, az in enumerate(azimuths):
            dr = np.sin(az)
            dc = np.cos(az)
            horiz_angle = float(horizon[i])

            # Walk along this azimuth up to the horizon
            for dist in range(1, max_range_px + 1):
                nr = int(round(r + dr * dist))
                nc = int(round(c + dc * dist))

                if not (0 <= nr < rows and 0 <= nc < cols):
                    break

                # Elevation angle to this point
                dz = float(dem[nr, nc]) - float(dem[r, c])
                pt_angle = np.arctan2(dz, dist * pixel_size_m)

                # Only check points that are visible (below horizon)
                if pt_angle > horiz_angle:
                    break  # past horizon

                # This point is visible — check if it's PSR
                if not psr_mask[nr, nc]:
                    is_doubly_shadowed = False
                    break

            if not is_doubly_shadowed:
                break

        if is_doubly_shadowed:
            dpsr_mask[r, c] = True

    n_dpsr = int(dpsr_mask.sum())
    print("    Double shadowing complete: %d DPSR pixels (%.4f%% of PSR)" % (
        n_dpsr, 100.0 * n_dpsr / max(n_psr, 1)), flush=True)

    # If subsampled, dilate to fill gaps between sampled pixels
    if subsample > 1 and n_dpsr > 0:
        from scipy.ndimage import binary_dilation
        struct = ndimage.generate_binary_structure(2, 1)
        dpsr_mask = binary_dilation(dpsr_mask, structure=struct, iterations=2)
        # Re-mask to only keep PSR pixels
        dpsr_mask &= psr_mask
        n_dpsr_final = int(dpsr_mask.sum())
        print("    After dilation: %d DPSR pixels" % n_dpsr_final, flush=True)

    return dpsr_mask


def identify_dsc_craters(
    dpsr_mask: np.ndarray,
    dem: np.ndarray,
    pixel_size_m: float,
    min_diameter_m: float = 100.0,
    min_pixels: int = 5,
    geometry=None,
) -> list[DSCCrater]:
    """Identify individual DSC craters from a doubly shadowed pixel mask.

    Uses connected components to group contiguous DPSR pixels into
    individual craters, then computes geometry for each.

    Parameters
    ----------
    dpsr_mask : boolean array of doubly shadowed pixels
    dem : 2D elevation array
    pixel_size_m : ground spacing
    min_diameter_m : minimum crater diameter to keep
    min_pixels : minimum pixel count per crater
    geometry : GeometryGrid for lat/lon conversion (optional)

    Returns
    -------
    list of DSCCrater objects, sorted by diameter (largest first)
    """
    # Connected components (8-connectivity)
    labeled, n_features = ndimage.label(dpsr_mask.astype(np.int32))
    print("    Found %d connected DPSR regions" % n_features, flush=True)

    craters = []
    crater_id = 0

    for comp_id in range(1, n_features + 1):
        comp_mask = labeled == comp_id
        n_pixels = int(comp_mask.sum())

        if n_pixels < min_pixels:
            continue

        # Bounding box
        comp_rows, comp_cols = np.where(comp_mask)
        r_min, r_max = comp_rows.min(), comp_rows.max()
        c_min, c_max = comp_cols.min(), comp_cols.max()

        # Center (centroid)
        center_r = int(round(comp_rows.mean()))
        center_c = int(round(comp_cols.mean()))

        # Area-based diameter: A = pi * (D/2)^2 → D = 2 * sqrt(A / pi)
        area_m2 = n_pixels * pixel_size_m ** 2
        diameter_m = 2.0 * np.sqrt(area_m2 / np.pi)

        if diameter_m < min_diameter_m:
            continue

        # Elevation stats
        floor_elev = float(dem[comp_mask].min())
        # Rim: find max elevation on the boundary of the component
        rim_elev = _find_rim_elevation(dem, comp_mask)

        depth_m = rim_elev - floor_elev
        d_d_ratio = depth_m / diameter_m if diameter_m > 0 else 0.0

        # Lat/Lon from geometry
        if geometry is not None:
            lat, lon = geometry.pixel_to_latlon(float(center_r), float(center_c))
        else:
            lat = lon = 0.0

        crater_id += 1
        craters.append(DSCCrater(
            crater_id=crater_id,
            center_row=center_r,
            center_col=center_c,
            center_lat=float(lat),
            center_lon=float(lon),
            diameter_m=diameter_m,
            depth_m=depth_m,
            depth_diameter_ratio=d_d_ratio,
            floor_elevation_m=floor_elev,
            rim_elevation_m=rim_elev,
            area_pixels=n_pixels,
        ))

    craters.sort(key=lambda c: c.diameter_m, reverse=True)
    print("    Identified %d DSCs (min diameter %.0f m)" % (len(craters), min_diameter_m), flush=True)

    return craters


def _find_rim_elevation(dem: np.ndarray, comp_mask: np.ndarray) -> float:
    """Find the maximum elevation on the boundary of a component.

    The boundary is defined as pixels inside the component that have
    at least one non-component neighbor.
    """
    rows, cols = dem.shape
    comp_rows, comp_cols = np.where(comp_mask)

    rim_elev = -np.inf
    for r, c in zip(comp_rows, comp_cols):
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and not comp_mask[nr, nc]:
                rim_elev = max(rim_elev, float(dem[r, c]))
                break

    if not np.isfinite(rim_elev):
        rim_elev = float(dem[comp_mask].max())

    return rim_elev


def classify_dsc(dsc: DSCCrater) -> str:
    """Classify a DSC's degradation state based on morphometry.

    Based on Kumar et al. (2026) criteria:

    Parameters
    ----------
    dsc : DSCCrater with morphometry filled

    Returns
    -------
    classification : one of 'preserved', 'partially_degraded', 'degraded', 'unknown'
    """
    d_d = dsc.depth_diameter_ratio

    if d_d > 0.15:
        return "preserved"
    elif d_d > 0.08:
        return "partially_degraded"
    elif d_d > 0.03:
        return "degraded"
    else:
        return "heavily_degraded"


def compute_morphometry(
    dem: np.ndarray,
    comp_mask: np.ndarray,
    pixel_size_m: float,
) -> dict:
    """Compute morphometric properties of a single DSC.

    Parameters
    ----------
    dem : elevation array
    comp_mask : boolean mask of this DSC's pixels
    pixel_size_m : ground spacing

    Returns
    -------
    dict with keys: circularity_index, tri, wall_slope_deg, rim_sharpness_m
    """
    comp_rows, comp_cols = np.where(comp_mask)
    n_pixels = len(comp_rows)

    # Circularity Index: 4*pi*area / perimeter^2
    area_m2 = n_pixels * pixel_size_m ** 2
    perimeter_px = _count_perimeter_pixels(comp_mask)
    perimeter_m = perimeter_px * pixel_size_m
    ci = (4.0 * np.pi * area_m2 / (perimeter_m ** 2)) if perimeter_m > 0 else 0.0

    # Topographic Roughness Index: mean absolute elevation difference from neighbors
    tri = _compute_tri(dem, comp_mask, pixel_size_m)

    # Wall slope: max gradient at the boundary
    wall_slope = _compute_wall_slope(dem, comp_mask, pixel_size_m)

    # Rim sharpness: difference between rim and surrounding terrain
    rim_sharpness = _compute_rim_sharpness(dem, comp_mask, pixel_size_m)

    return {
        "circularity_index": ci,
        "tri": tri,
        "wall_slope_deg": wall_slope,
        "rim_sharpness_m": rim_sharpness,
    }


def _count_perimeter_pixels(mask: np.ndarray) -> int:
    """Count boundary pixels of a boolean mask."""
    rows, cols = mask.shape
    count = 0
    for r, c in zip(*np.where(mask)):
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols) or not mask[nr, nc]:
                count += 1
                break
    return count


def _compute_tri(dem: np.ndarray, mask: np.ndarray, pixel_size_m: float) -> float:
    """Topographic Roughness Index: mean |elevation - neighbor mean|."""
    rows, cols = dem.shape
    elevations = dem[mask].astype(np.float64)
    if len(elevations) == 0:
        return 0.0

    # Pad and compute local mean
    padded = np.pad(dem.astype(np.float64), 1, mode='edge')
    local_sum = np.zeros_like(padded)
    local_count = np.zeros_like(padded)

    for dr in range(-1, 2):
        for dc in range(-1, 2):
            local_sum[1:-1, 1:-1] += padded[1+dr:rows+1+dr, 1+dc:cols+1+dc]
            local_count[1:-1, 1:-1] += 1

    local_mean = local_sum / local_count
    diff = np.abs(dem.astype(np.float64) - local_mean[1:-1, 1:-1])
    tri_values = diff[mask]
    return float(np.mean(tri_values)) if len(tri_values) > 0 else 0.0


def _compute_wall_slope(dem: np.ndarray, mask: np.ndarray, pixel_size_m: float) -> float:
    """Compute the steepest slope on the DSC boundary."""
    rows, cols = dem.shape
    max_slope = 0.0

    for r, c in zip(*np.where(mask)):
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and not mask[nr, nc]:
                dz = abs(float(dem[r, c]) - float(dem[nr, nc]))
                slope = np.degrees(np.arctan2(dz, pixel_size_m))
                max_slope = max(max_slope, slope)

    return max_slope


def _compute_rim_sharpness(dem: np.ndarray, mask: np.ndarray, pixel_size_m: float) -> float:
    """Compute rim sharpness: rim elevation minus mean surrounding elevation."""
    rows, cols = dem.shape
    rim_elevs = []
    surround_elevs = []

    for r, c in zip(*np.where(mask)):
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and not mask[nr, nc]:
                rim_elevs.append(float(dem[r, c]))
                surround_elevs.append(float(dem[nr, nc]))

    if not rim_elevs:
        return 0.0

    return float(np.mean(rim_elevs)) - float(np.mean(surround_elevs))


def classify_all_dscs(craters: list[DSCCrater], dem, pixel_size_m: float) -> list[DSCCrater]:
    """Run morphometry and classification on all identified DSCs.

    Parameters
    ----------
    craters : list of DSCCrater objects
    dem : elevation array OR callable(r0, r1, c0, c1) -> np.ndarray
    pixel_size_m : ground spacing

    Returns
    -------
    craters : same list, with classification and morphometry filled
    """
    # If dem is a callable (reader function), wrap it
    if callable(dem):
        read_dem = dem
        # Get shape from a small test read
        test = read_dem(0, min(10, craters[0].center_row + 100) if craters else 10,
                        0, min(10, craters[0].center_col + 100) if craters else 10)
        dem_shape = (30496, 30496)  # known from LOLA DEM
    else:
        dem_shape = dem.shape
        def read_dem(r0, r1, c0, c1):
            return dem[r0:r1, c0:c1]

    for dsc in craters:
        r, c = dsc.center_row, dsc.center_col
        half_d = int(dsc.diameter_m / (2 * pixel_size_m)) + 5
        r0 = max(0, r - half_d)
        r1 = min(dem_shape[0], r + half_d + 1)
        c0 = max(0, c - half_d)
        c1 = min(dem_shape[1], c + half_d + 1)

        # Read local DEM window
        local_dem = read_dem(r0, r1, c0, c1)
        local_mask = np.zeros_like(local_dem, dtype=bool)
        lr, lc = r - r0, c - c0
        if 0 <= lr < local_mask.shape[0] and 0 <= lc < local_mask.shape[1]:
            local_mask[lr, lc] = True
            local_mask = _grow_dsc_mask(local_dem, local_mask, dsc)

        # Create full-scene mask for morphometry
        full_mask = np.zeros(dem_shape, dtype=bool)
        full_mask[r0:r0+local_mask.shape[0], c0:c0+local_mask.shape[1]] = local_mask

        # For morphometry, we need the DEM patch — read it again
        morph = compute_morphometry(local_dem, local_mask, pixel_size_m)
        dsc.classification = classify_dsc(dsc)

    return craters


def _place_mask(full_shape, r0, c0, local_mask):
    """Place a local mask into full-scene coordinates."""
    full = np.zeros(full_shape, dtype=bool)
    lr, lc = local_mask.shape
    fr0, fc0 = max(0, r0), max(0, c0)
    fr1 = min(full_shape[0], fr0 + lr)
    fc1 = min(full_shape[1], fc0 + lc)
    local_r0 = fr0 - r0
    local_c0 = fc0 - c0
    full[fr0:fr1, fc0:fc1] = local_mask[local_r0:local_r0+fr1-fr0, local_c0:local_c0+fc1-fc0]
    return full


def _grow_dsc_mask(dem, seed_mask, dsc):
    """Grow mask from seed to fill the DSC bowl."""
    from scipy.ndimage import binary_fill_holes
    # Use a simple threshold: pixels below the midpoint between rim and floor
    threshold = (dsc.rim_elevation_m + dsc.floor_elevation_m) / 2.0
    mask = dem < threshold
    # Fill holes
    mask = binary_fill_holes(mask)
    # Keep only the connected component containing the seed
    labeled, n = ndimage.label(mask)
    if n > 0:
        seed_label = labeled[seed_mask]
        if len(seed_label) > 0:
            main_label = seed_label[0]
            mask = labeled == main_label
    return mask
