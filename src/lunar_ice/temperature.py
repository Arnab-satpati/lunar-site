"""Diviner bolometric temperature loading and cold-trap validation.

Loads LRO Diviner GHRM bolometric temperature data and validates that
DSC locations and ice candidates are in thermal cold traps (T < 110 K).

Data source: LRO Diviner Global High-Resolution Mosaic (GHRM)
  https://pds-geosciences.wustl.edu/lro/urn-nasa-pds-lro_diviner_derived1/data_derived_ghrm/geotiff/

Reference: Williams et al. (2019) 'Seasonal polar temperatures on the Moon',
  J. Geophys. Res, 124, 2505-2521.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np


COLD_TRAP_THRESHOLD_K = 110.0   # Water ice stable
DPSR_THRESHOLD_K = 25.0         # Super-volatile trap (CO2, CO, N2, Ar)


@dataclass
class TemperatureResult:
    """Result of temperature validation for a single location."""
    latitude: float
    longitude: float
    temperature_k: float
    is_cold_trap: bool       # T < 110 K
    is_dpsr: bool            # T < 25 K
    classification: str      # "DPSR", "Cold trap", "Not a cold trap"


def load_diviner_temperature(
    diviner_path: str | Path,
    target_shape: tuple[int, int] | None = None,
    target_crs: str | None = None,
    target_transform: tuple | None = None,
    south_lat_limit: float = -90.0,
    north_lat_limit: float = -75.0,
) -> np.ndarray:
    """Load Diviner bolometric temperature and reproject to radar grid.

    Parameters
    ----------
    diviner_path : path to Diviner GHRM GeoTIFF (bolometric temperature)
    target_shape : (rows, cols) of the target radar grid
    target_crs : WKT string of the target CRS (e.g. Polar Stereographic)
    target_transform : affine transform tuple of the target grid
    south_lat_limit : southern latitude bound for clipping (default: -90)
    north_lat_limit : northern latitude bound for clipping (default: -75)

    Returns
    -------
    temperature : 2D ndarray matching target_shape, in Kelvin
        Pixels outside the Diviner coverage are NaN.
    """
    import rasterio
    from rasterio.warp import calculate_default_transform, reproject, Resampling

    diviner_path = Path(diviner_path)
    if not diviner_path.exists():
        raise FileNotFoundError(f"Diviner data not found: {diviner_path}")

    with rasterio.open(str(diviner_path)) as src:
        diviner_crs = src.crs
        diviner_res_x = src.res[0]
        diviner_res_y = src.res[1]

        if target_shape is None:
            # Return raw Diviner data (no reprojection)
            data = src.read(1).astype("float64")
            return data

        if target_crs is None or target_transform is None:
            raise ValueError("target_crs and target_transform required for reprojection")

        # Calculate default transform for the target grid covering south pole
        dst_transform, dst_width, dst_height = calculate_default_transform(
            diviner_crs,
            rasterio.crs.CRS.from_wkt(target_crs),
            src.width, src.height,
            *src.bounds,
        )

        # Reproject Diviner to target CRS
        diviner_reproj = np.full((dst_height, dst_width), np.nan, dtype="float64")
        reproject(
            source=rasterio.band(src, 1),
            destination=diviner_reproj,
            src_transform=src.transform,
            src_crs=diviner_crs,
            dst_transform=dst_transform,
            dst_crs=rasterio.crs.CRS.from_wkt(target_crs),
            resampling=Resampling.bilinear,
        )

        # Now resample to target_shape
        from scipy.ndimage import zoom
        zoom_r = target_shape[0] / diviner_reproj.shape[0]
        zoom_c = target_shape[1] / diviner_reproj.shape[1]
        temperature = zoom(diviner_reproj, (zoom_r, zoom_c), order=1)
        temperature = temperature[:target_shape[0], :target_shape[1]]

        return temperature


def _load_diviner_geotiff(
    diviner_path: Path,
    target_shape: tuple[int, int],
    dfsar_paths: list[str] | None = None,
) -> np.ndarray:
    """Load Diviner from GeoTIFF format."""
    import rasterio
    from rasterio.windows import Window

    with rasterio.open(str(diviner_path)) as src:
        diviner_crs = src.crs
        diviner_transform = src.transform
        
        # Get Diviner bounds
        diviner_bounds = src.bounds  # left, bottom, right, top
        diviner_height = src.height
        diviner_width = src.width
        
        print(f"  Diviner bounds: {diviner_bounds}")
        print(f"  Diviner shape: {diviner_height} x {diviner_width}")
        
        # Check if Diviner covers the south pole region
        # DFSAR coverage: approximately -87.8 to -84.5 latitude
        dfsar_lat_min = -87.8
        dfsar_lat_max = -84.5
        
        if diviner_bounds.bottom > dfsar_lat_min:
            # Diviner doesn't cover the south pole region
            print(f"  WARNING: Diviner GHRM only covers {diviner_bounds.bottom} to {diviner_bounds.top} latitude")
            print(f"  DFSAR coverage requires {dfsar_lat_min} to {dfsar_lat_max} latitude")
            print(f"  South pole region is NOT covered by this Diviner file")
            return np.full(target_shape, np.nan, dtype="float64")
        
        # Calculate pixel window for the DFSAR coverage area
        lat_range = diviner_bounds.top - diviner_bounds.bottom
        
        row_start = int((diviner_bounds.top - dfsar_lat_max) / lat_range * diviner_height)
        row_end = int((diviner_bounds.top - dfsar_lat_min) / lat_range * diviner_height)
        
        # For longitude: -33 to +66 (DFSAR coverage)
        lon_range = diviner_bounds.right - diviner_bounds.left
        col_start = int((-33 - diviner_bounds.left) / lon_range * diviner_width)
        col_end = int((66 - diviner_bounds.left) / lon_range * diviner_width)
        
        # Clip to valid range
        row_start = max(0, row_start)
        row_end = min(diviner_height, row_end)
        col_start = max(0, col_start)
        col_end = min(diviner_width, col_end)
        
        window_height = row_end - row_start
        window_width = col_end - col_start
        
        print(f"  Diviner windowed read: rows {row_start}-{row_end}, cols {col_start}-{col_end}")
        print(f"  Window shape: {window_height} x {window_width} pixels")
        
        if window_height <= 0 or window_width <= 0:
            print(f"  WARNING: Invalid window dimensions")
            return np.full(target_shape, np.nan, dtype="float64")
        
        # Read only the window
        window = Window(col_off=col_start, row_off=row_start, width=window_width, height=window_height)
        diviner_window = src.read(1, window=window).astype("float64")
        
        print(f"  Diviner window shape: {diviner_window.shape}")
        print(f"  Temperature range: {np.nanmin(diviner_window):.1f} to {np.nanmax(diviner_window):.1f} K")
        
        # Create output grid matching target shape
        temperature = np.full(target_shape, np.nan, dtype="float64")
        
        # For each pixel in target grid, find corresponding Diviner value
        n_rows, n_cols = target_shape
        
        # Get DFSAR bounds in lat/lon (from scene corners)
        dfsar_lats = np.linspace(-87.84, -83.49, n_rows)
        dfsar_lons = np.linspace(-32.79, +65.87, n_cols)
        
        # Sample Diviner at DFSAR positions
        for i in range(n_rows):
            for j in range(n_cols):
                lat = dfsar_lats[i]
                lon = dfsar_lons[j]
                
                # Convert to Diviner pixel coordinates within the window
                diviner_row = int((diviner_bounds.top - lat) / lat_range * diviner_height) - row_start
                diviner_col = int((lon - diviner_bounds.left) / lon_range * diviner_width) - col_start
                
                if 0 <= diviner_row < window_height and 0 <= diviner_col < window_width:
                    temp_val = diviner_window[diviner_row, diviner_col]
                    if np.isfinite(temp_val):
                        temperature[i, j] = temp_val
        
        return temperature


def load_diviner_simple(
    diviner_path: str | Path,
    target_shape: tuple[int, int],
    dfsar_paths: list[str] | None = None,
) -> np.ndarray:
    """Load Diviner temperature data and resample to radar grid.

    Attempts to load from:
    1. PCP ASCII table (preferred for south pole data)
    2. GeoTIFF (GHRM) - if it covers the south pole region

    Parameters
    ----------
    diviner_path : path to Diviner data directory or file
    target_shape : (rows, cols) of the target radar grid
    dfsar_paths : list of DFSAR file paths for CRS info

    Returns
    -------
    temperature : 2D ndarray matching target_shape, in Kelvin
    """
    from pathlib import Path

    diviner_path = Path(diviner_path)

    # If it's a directory, look for files
    if diviner_path.is_dir():
        # Try PCP ASCII tables first (preferred for south pole)
        for f in diviner_path.glob("*.tab"):
            if "pcp" in f.name.lower() or "midnight" in f.name.lower():
                try:
                    return _load_diviner_pcp(f, target_shape)
                except Exception as e:
                    print(f"  Could not load {f.name}: {e}")

        # Try GeoTIFF files
        for f in diviner_path.glob("*.tif"):
            if "dghrm" in f.name.lower() or "tbol" in f.name.lower():
                try:
                    return _load_diviner_geotiff(f, target_shape, dfsar_paths)
                except Exception as e:
                    print(f"  Could not load {f.name}: {e}")

    elif diviner_path.is_file():
        if diviner_path.suffix.lower() == '.tif':
            return _load_diviner_geotiff(diviner_path, target_shape, dfsar_paths)
        elif diviner_path.suffix.lower() in ['.tab', '.lbl']:
            return _load_diviner_pcp(diviner_path, target_shape)

    print("  No valid Diviner data found")
    return np.full(target_shape, np.nan, dtype="float64")


def _load_diviner_via_latlon(
    diviner_path: Path,
    target_shape: tuple[int, int],
) -> np.ndarray:
    """Load Diviner and resample using lat/lon sampling grid."""
    import rasterio
    from rasterio.transform import xy

    with rasterio.open(str(diviner_path)) as src:
        diviner_crs = src.crs
        bounds = src.bounds

        # Create a simple lat/lon grid covering the Diviner south-pole region
        # Diviner GHRM: equirectangular, 70S-70N, 128 pix/deg
        # For south pole: lat range -90 to -75
        lat_min = max(-90.0, bounds.bottom)
        lat_max = min(-75.0, bounds.top)
        lon_min = bounds.left
        lon_max = bounds.right

        n_rows, n_cols = target_shape
        lats = np.linspace(lat_max, lat_min, n_rows)
        lons = np.linspace(lon_min, lon_max, n_cols)
        lon_grid, lat_grid = np.meshgrid(lons, lats)

        # Sample Diviner at these lat/lon positions
        temperature = np.full(target_shape, np.nan, dtype="float64")

        # Convert lat/lon to Diviner pixel coordinates
        inv_transform = ~src.transform
        for r in range(n_rows):
            for c in range(n_cols):
                px, py = inv_transform * (lon_grid[r, c], lat_grid[r, c])
                px_int, py_int = int(px), int(py)
                if 0 <= px_int < src.width and 0 <= py_int < src.height:
                    val = src.read(1, window=rasterio.windows.Window(px_int, py_int, 1, 1))
                    if val.size > 0:
                        temperature[r, c] = float(val[0, 0])

        return temperature


def _load_diviner_pcp(
    diviner_path: Path,
    target_shape: tuple[int, int],
) -> np.ndarray:
    """Load Diviner from PCP ASCII table format.

    PCP files contain columns: x, y, clon, clat, ltim, tbol
    - clon: longitude (degrees)
    - clat: latitude (degrees)
    - tbol: bolometric brightness temperature (Kelvin)

    The function filters to DFSAR coverage area and resamples to target grid.
    Uses vectorized operations for speed.
    """
    import pandas as pd
    from scipy.spatial import cKDTree

    print(f"  Loading PCP data from: {diviner_path.name}")

    # Read the PCP file (comma-separated with spaces)
    df = pd.read_csv(diviner_path, sep='\\s*,\\s*', engine='python')
    df.columns = [c.strip() for c in df.columns]

    print(f"  PCP data shape: {df.shape}")
    print(f"  Latitude range: {df['clat'].min():.2f} to {df['clat'].max():.2f}")
    print(f"  Longitude range: {df['clon'].min():.2f} to {df['clon'].max():.2f}")
    print(f"  Temperature range: {df['tbol'].min():.1f} to {df['tbol'].max():.1f} K")

    # Filter to DFSAR coverage area
    # DFSAR scene corners (approximate):
    # upper_left: -84.76 lat, -12.87 lon
    # upper_right: -83.49 lat, +38.37 lon
    # lower_left: -87.84 lat, -32.79 lon
    # lower_right: -85.57 lat, +65.87 lon
    dfsar_lat_min = -87.84
    dfsar_lat_max = -83.49
    dfsar_lon_min = -32.79
    dfsar_lon_max = 65.87

    coverage = df[
        (df['clat'] >= dfsar_lat_min) & (df['clat'] <= dfsar_lat_max) &
        (df['clon'] >= dfsar_lon_min) & (df['clon'] <= dfsar_lon_max)
    ]

    if len(coverage) == 0:
        print(f"  WARNING: PCP data does not cover DFSAR area")
        print(f"  DFSAR requires: lat {dfsar_lat_min} to {dfsar_lat_max}, lon {dfsar_lon_min} to {dfsar_lon_max}")
        return np.full(target_shape, np.nan, dtype="float64")

    print(f"  Found {len(coverage)} points in DFSAR coverage")
    print(f"  Temperature in DFSAR coverage: {coverage['tbol'].min():.1f} to {coverage['tbol'].max():.1f} K")

    # Create output grid
    n_rows, n_cols = target_shape
    temperature = np.full(target_shape, np.nan, dtype="float64")

    # Build KD-tree from PCP coordinates for fast nearest-neighbor lookup
    pcp_coords = coverage[['clat', 'clon']].values
    tree = cKDTree(pcp_coords)

    # Create DFSAR grid coordinates
    dfsar_lats = np.linspace(dfsar_lat_max, dfsar_lat_min, n_rows)
    dfsar_lons = np.linspace(dfsar_lon_min, dfsar_lon_max, n_cols)

    # Vectorized sampling - create meshgrid and query all points at once
    print(f"  Sampling {n_rows} x {n_cols} grid...")
    lon_grid, lat_grid = np.meshgrid(dfsar_lons, dfsar_lats)
    query_points = np.column_stack([lat_grid.ravel(), lon_grid.ravel()])

    # Query all points at once (much faster than loop)
    dists, idxs = tree.query(query_points, distance_upper_bound=0.5)

    # Map results back to grid
    valid_mask = dists < 0.5
    valid_indices = np.where(valid_mask)[0]
    temperature_flat = query_points[:, 0] * np.nan  # Initialize with NaN

    for i, idx in zip(valid_indices, idxs[valid_mask]):
        temperature_flat[i] = coverage.iloc[idx]['tbol']

    temperature = temperature_flat.reshape(n_rows, n_cols)

    valid_count = np.isfinite(temperature).sum()
    print(f"  Sampled {valid_count} / {n_rows * n_cols} pixels ({valid_count/(n_rows*n_cols)*100:.1f}%)")

    return temperature


def validate_temperature_at_locations(
    temperature: np.ndarray,
    lats: np.ndarray,
    lons: np.ndarray,
    geometry,
    cold_threshold_k: float = COLD_TRAP_THRESHOLD_K,
    dpsr_threshold_k: float = DPSR_THRESHOLD_K,
) -> list[TemperatureResult]:
    """Validate temperature at given lat/lon locations.

    Parameters
    ----------
    temperature : 2D temperature array (Kelvin), same grid as radar data
    lats, lons : 1D arrays of latitude/longitude
    geometry : GeometryGrid for pixel↔lat/lon conversion
    cold_threshold_k : cold trap threshold (default 110 K)
    dpsr_threshold_k : DPSR threshold (default 25 K)

    Returns
    -------
    List of TemperatureResult for each location
    """
    results = []
    for lat, lon in zip(lats, lons):
        # Convert lat/lon to pixel
        row, col = geometry.latlon_to_pixel(float(lat), float(lon))

        # Clamp to array bounds
        row = max(0, min(temperature.shape[0] - 1, row))
        col = max(0, min(temperature.shape[1] - 1, col))

        temp_k = float(temperature[row, col])
        is_cold = np.isfinite(temp_k) and temp_k < cold_threshold_k
        is_dpsr = np.isfinite(temp_k) and temp_k < dpsr_threshold_k

        if is_dpsr:
            classification = "DPSR (super-volatile trap)"
        elif is_cold:
            classification = "Cold trap (water ice stable)"
        else:
            classification = "Not a cold trap"

        results.append(TemperatureResult(
            latitude=float(lat),
            longitude=float(lon),
            temperature_k=temp_k,
            is_cold_trap=is_cold,
            is_dpsr=is_dpsr,
            classification=classification,
        ))

    return results


def validate_dsc_temperature(
    dsc_craters: list,
    temperature: np.ndarray,
    geometry,
    radius_km: float = 5.0,
) -> list[TemperatureResult]:
    """Validate temperature at DSC locations.

    For each DSC, extracts the mean temperature within the crater rim
    and classifies it as cold trap or DPSR.
    """
    results = []
    for dsc in dsc_craters:
        lat = dsc.center_lat
        lon = dsc.center_lon

        # Convert to pixel
        row, col = geometry.latlon_to_pixel(lat, lon)

        # Sample neighborhood (approximate crater radius)
        pixel_radius = max(1, int(radius_km * 1000 / 237))  # ~237 m/pixel
        r0 = max(0, row - pixel_radius)
        r1 = min(temperature.shape[0], row + pixel_radius + 1)
        c0 = max(0, col - pixel_radius)
        c1 = min(temperature.shape[1], col + pixel_radius + 1)

        local_temp = temperature[r0:r1, c0:c1]
        valid = np.isfinite(local_temp)
        mean_temp = float(np.mean(local_temp[valid])) if valid.any() else np.nan

        is_cold = np.isfinite(mean_temp) and mean_temp < COLD_TRAP_THRESHOLD_K
        is_dpsr = np.isfinite(mean_temp) and mean_temp < DPSR_THRESHOLD_K

        if is_dpsr:
            classification = "DPSR (super-volatile trap)"
        elif is_cold:
            classification = "Cold trap (water ice stable)"
        else:
            classification = "Not a cold trap"

        results.append(TemperatureResult(
            latitude=lat,
            longitude=lon,
            temperature_k=mean_temp,
            is_cold_trap=is_cold,
            is_dpsr=is_dpsr,
            classification=classification,
        ))

    return results


def temperature_score(temperature_k: float) -> float:
    """Convert temperature to a scoring factor (0-1).

    T < 25 K  → 1.0 (DPSR, best)
    T < 110 K → 0.5-1.0 (cold trap, linear interpolation)
    T >= 110 K → 0.0 (not a cold trap)
    """
    if not np.isfinite(temperature_k):
        return 0.0
    if temperature_k < DPSR_THRESHOLD_K:
        return 1.0
    elif temperature_k < COLD_TRAP_THRESHOLD_K:
        # Linear from 1.0 (at 25K) to 0.5 (at 110K)
        return 1.0 - 0.5 * (temperature_k - DPSR_THRESHOLD_K) / (COLD_TRAP_THRESHOLD_K - DPSR_THRESHOLD_K)
    else:
        return 0.0
