from __future__ import annotations

from pathlib import Path

import numpy as np


def compute_illumination_from_psr(
    psr_mask: np.ndarray,
    max_distance_px: int = 50,
) -> np.ndarray:
    """Compute illumination proxy from distance to PSR boundary.

    Physics: Areas far from PSR boundaries receive more sunlight.
    - PSR pixels (True): illumination = 0 (permanently shadowed)
    - Non-PSR pixels: illumination = min(distance_to_boundary / max_distance, 1.0)
    - Pixels far from any PSR boundary get illumination = 1.0

    Parameters
    ----------
    psr_mask : bool array, True where permanently shadowed
    max_distance_px : maximum distance for normalization (default 50 px ≈ 1.25 km at 25m)

    Returns
    -------
    illumination : float32 array, 0-1 range
    """
    from scipy.ndimage import distance_transform_edt

    # Distance from each non-PSR pixel to nearest PSR boundary
    # EDT gives distance from each False pixel to nearest True pixel
    dist = distance_transform_edt(~psr_mask)

    # Normalize: 0 at PSR boundary, 1.0 at max_distance
    illum = np.clip(dist / max_distance_px, 0.0, 1.0).astype(np.float32)

    # PSR pixels get 0 illumination
    illum[psr_mask] = 0.0

    return illum


def load_illumination(
    illum_path: str | Path,
    target_shape: tuple[int, int],
    target_crs_wkt: str | None = None,
    target_transform: tuple | None = None,
) -> np.ndarray:
    """Load an illumination GeoTIFF and reproject to match the radar grid.

    Returns a float32 array with values normalized to [0, 1].
    Pixels outside the source coverage are set to 0.

    Parameters
    ----------
    illum_path : path to illumination GeoTIFF (e.g. AVGVISIB)
    target_shape : (rows, cols) of the target radar grid
    target_crs_wkt : WKT string of the target CRS
    target_transform : affine transform tuple of the target grid

    Returns
    -------
    illumination : float32 array, 0-1 range
    """
    import rasterio
    from rasterio.warp import reproject, Resampling

    with rasterio.open(str(illum_path)) as src:
        src_data = src.read(1).astype(np.float32)
        src_crs = src.crs
        src_transform = src.transform

    # Normalize to 0-1 using the data range
    src_max = float(src_data.max())
    if src_max > 0:
        src_data = src_data / src_max

    # Check if source CRS is compatible with target (both south pole)
    # AVGVISIB sometimes has Moon2000_npole CRS but is actually south polar data
    # If source and target CRS differ (e.g. npole vs spole), skip CRS reprojection
    # and just do affine resampling since the bounds usually match
    src_crs_str = str(src_crs).lower() if src_crs else ""
    tgt_crs_str = str(target_crs_wkt).lower() if target_crs_wkt else ""
    # Detect north pole CRS by name or by latitude_of_origin > 0
    src_is_north = "npole" in src_crs_str
    tgt_is_south = "spole" in tgt_crs_str
    # If source says north pole but target is south pole (or generic), skip reprojection
    crs_mismatch = src_is_north

    if target_transform is not None and not crs_mismatch:
        # Proper geospatial reprojection
        dst_transform = rasterio.transform.Affine(*target_transform[:6])
        try:
            dst_crs = rasterio.crs.CRS.from_wkt(target_crs_wkt)
        except Exception:
            dst_crs = src_crs

        destination = np.zeros(target_shape, dtype=np.float32)

        reproject(
            source=src_data,
            destination=destination,
            src_transform=src_transform,
            src_crs=src_crs,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            resampling=Resampling.bilinear,
        )

        return np.clip(destination, 0.0, 1.0)
    else:
        # CRS mismatch (e.g. npole file used for south pole data) or no target
        # Just resample using affine transform (bounds should match)
        from scipy.ndimage import zoom
        src_h, src_w = src_data.shape
        tgt_h, tgt_w = target_shape
        zoom_y = tgt_h / src_h
        zoom_x = tgt_w / src_w
        resampled = zoom(src_data, (zoom_y, zoom_x), order=1)
        return np.clip(resampled[:tgt_h, :tgt_w], 0.0, 1.0)


def load_psr_mask(
    psr_path: str | Path,
    target_shape: tuple[int, int],
    target_crs_wkt: str | None = None,
    target_transform: tuple | None = None,
) -> np.ndarray:
    """Load a PSR mask GeoTIFF and reproject to match the radar grid.

    Uses rasterio.warp.reproject for proper geospatial alignment.

    The NASA PGDA PSR masks use: -20000 = PSR, 20000 = illuminated, 0 = intermittent.

    Parameters
    ----------
    psr_path : path to PSR mask GeoTIFF
    target_shape : (rows, cols) of the target radar grid
    target_crs_wkt : WKT string of the target CRS
    target_transform : affine transform tuple of the target grid

    Returns
    -------
    psr_mask : bool array, True where pixel is in permanent shadow
    """
    import rasterio
    from rasterio.warp import reproject, Resampling

    with rasterio.open(str(psr_path)) as src:
        src_data = src.read(1)
        src_crs = src.crs
        src_transform = src.transform
        src_nodata = src.nodata

    # Convert to binary: -20000 = PSR (True)
    psr_binary = (src_data == -20000).astype(np.float32)

    if target_crs_wkt is not None and target_transform is not None:
        # Proper geospatial reprojection
        dst_transform = rasterio.transform.Affine(*target_transform[:6])
        try:
            dst_crs = rasterio.crs.CRS.from_wkt(target_crs_wkt)
        except Exception:
            dst_crs = src_crs  # fallback to source CRS

        destination = np.zeros(target_shape, dtype=np.float32)

        reproject(
            source=psr_binary,
            destination=destination,
            src_transform=src_transform,
            src_crs=src_crs,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            resampling=Resampling.nearest,
        )

        return destination == 1.0
    else:
        # Fallback: shape-based resampling
        from scipy.ndimage import zoom
        psr_h, psr_w = psr_binary.shape
        tgt_h, tgt_w = target_shape
        zoom_y = tgt_h / psr_h
        zoom_x = tgt_w / psr_w
        resampled = zoom(psr_binary.astype(np.float64), (zoom_y, zoom_x), order=1)
        return resampled[:tgt_h, :tgt_w] > 0.5


def load_psr_mask_from_dir(
    psr_dir: str | Path,
    target_shape: tuple[int, int],
    target_crs_wkt: str | None = None,
    target_transform: tuple | None = None,
) -> np.ndarray | None:
    """Find and load the best PSR mask from a directory.

    Uses the 75S file (120m) as primary — covers 75°S to pole.
    The 85S file (60m) only covers 85°S–90°S, which misses
    DFSAR data extending north of 85°S.
    """
    psr_dir = Path(psr_dir)
    candidates = sorted(psr_dir.glob("LPSR_*.TIF"))

    if not candidates:
        return None

    # Prefer 75S file — covers full south polar region (75°S to pole)
    best = candidates[0]
    for c in candidates:
        name = c.stem.lower()
        if "75s" in name:
            best = c
            break

    return load_psr_mask(best, target_shape, target_crs_wkt, target_transform)
