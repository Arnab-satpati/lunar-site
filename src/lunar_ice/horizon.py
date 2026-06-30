from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class SunPosition:
    """Solar elevation and azimuth at a given time step."""
    elevation_deg: float
    azimuth_deg: float


def compute_sun_positions(
    latitude_deg: float,
    n_steps: int = 72,
    obliquity_deg: float = 1.54,
) -> list[SunPosition]:
    """Compute approximate Sun positions for one lunar year at a given latitude.

    The Moon's obliquity is ~1.54 degrees. The Sun oscillates between
    +1.54 and -1.54 degrees declination over one orbital period.

    For a given latitude, the Sun elevation at any time depends on:
      elevation = 90 - |latitude| + declination(t)

    This is a simplified model (no terrain, no libration).

    Parameters
    ----------
    latitude_deg : latitude of the point (negative for south)
    n_steps : number of time steps over one year
    obliquity_deg : Moon's axial tilt (default 1.54°)

    Returns
    -------
    list of SunPosition for each time step
    """
    declinations = np.linspace(-obliquity_deg, obliquity_deg, n_steps)
    positions = []
    for dec in declinations:
        elev = 90.0 - abs(latitude_deg) + dec
        positions.append(SunPosition(elevation_deg=elev, azimuth_deg=0.0))
    return positions


def compute_sun_positions_full(
    latitude_deg: float,
    longitude_deg: float = 0.0,
    n_steps: int = 72,
    obliquity_deg: float = 1.54,
) -> list[SunPosition]:
    """Compute Sun positions with azimuth variation for one lunar year.

    More accurate than compute_sun_positions — includes azimuth that
    changes as the Sun orbits. At latitude ~85S, the Sun stays low
    on the horizon and circles around.

    Parameters
    ----------
    latitude_deg : latitude (negative for south pole region)
    longitude_deg : reference longitude
    n_steps : time steps over one year
    obliquity_deg : Moon's axial tilt

    Returns
    -------
    list of SunPosition
    """
    obliquity = np.radians(obliquity_deg)
    lat = np.radians(latitude_deg)
    lon = np.radians(longitude_deg)

    # Sun's ecliptic longitude varies 0-360 over one year
    ecliptic_lons = np.linspace(0, 2 * np.pi, n_steps, endpoint=False)

    positions = []
    for eclon in ecliptic_lons:
        # Solar declination
        dec = np.arcsin(np.sin(obliquity) * np.sin(eclon))

        # Hour angle (simplified — Sun at local noon for worst-case illumination)
        ha = 0.0

        # Elevation angle
        sin_elev = (np.sin(lat) * np.sin(dec)
                    + np.cos(lat) * np.cos(dec) * np.cos(ha))
        elev = np.degrees(np.arcsin(np.clip(sin_elev, -1, 1)))

        # Azimuth (measured from north, clockwise)
        cos_az = (np.sin(dec) - np.sin(lat) * sin_elev) / (
            np.cos(lat) * np.cos(np.arcsin(np.clip(sin_elev, -1, 1))) + 1e-30
        )
        az = np.degrees(np.arccos(np.clip(cos_az, -1, 1)))
        if ha < 0:
            az = 360.0 - az

        positions.append(SunPosition(elevation_deg=elev, azimuth_deg=az))

    return positions


def compute_horizon_angles_single_pixel(
    dem: np.ndarray,
    row: int,
    col: int,
    pixel_size_m: float,
    azimuths: np.ndarray,
    max_range_px: int | None = None,
) -> np.ndarray:
    """Compute horizon elevation angles from one pixel in all azimuth directions.

    For each azimuth, walks outward from (row, col) and tracks the
    maximum elevation angle seen along that ray. This maximum is
    the horizon angle for that azimuth.

    Parameters
    ----------
    dem : 2D elevation array (meters)
    row, col : center pixel
    pixel_size_m : ground spacing per pixel
    azimuths : array of azimuth angles in radians
    max_range_px : maximum search distance in pixels (default: full grid)

    Returns
    -------
    horizon_angles : 1D array, same length as azimuths, in radians
    """
    rows, cols = dem.shape
    center_elev = float(dem[row, col])

    if max_range_px is None:
        max_range_px = max(rows, cols)

    horizon = np.full(len(azimuths), -np.pi / 2, dtype=np.float64)

    for i, az in enumerate(azimuths):
        dr = np.sin(az)
        dc = np.cos(az)
        max_horiz_angle = -np.pi / 2

        for dist in range(1, max_range_px + 1):
            nr = int(round(row + dr * dist))
            nc = int(round(col + dc * dist))

            if not (0 <= nr < rows and 0 <= nc < cols):
                break

            dz = float(dem[nr, nc]) - center_elev
            horiz_angle = np.arctan2(dz, dist * pixel_size_m)

            if horiz_angle > max_horiz_angle:
                max_horiz_angle = horiz_angle

        horizon[i] = max_horiz_angle

    return horizon


def is_psr_from_horizon(
    horizon_angles: np.ndarray,
    azimuths: np.ndarray,
    sun_positions: list[SunPosition],
) -> bool:
    """Determine if a pixel is permanently shadowed given horizon angles.

    A pixel is PSR if the Sun is below the local horizon for ALL
    time steps in the year.

    Parameters
    ----------
    horizon_angles : horizon elevation angle per azimuth (radians)
    azimuths : azimuth angles (radians)
    sun_positions : list of SunPosition for each time step

    Returns
    -------
    True if pixel is permanently shadowed
    """
    for sun in sun_positions:
        sun_elev_rad = np.radians(sun.elevation_deg)
        sun_az_rad = np.radians(sun.azimuth_deg)

        # Find horizon angle closest to Sun azimuth
        az_diff = np.abs(azimuths - sun_az_rad)
        # Handle wraparound
        az_diff = np.minimum(az_diff, 2 * np.pi - az_diff)
        nearest_idx = np.argmin(az_diff)

        if sun_elev_rad >= horizon_angles[nearest_idx]:
            return False  # Sun is above horizon at this time step

    return True  # Sun never rises above horizon


def compute_psr_mask_from_dem(
    dem: np.ndarray,
    pixel_size_m: float,
    lat_grid: np.ndarray | None = None,
    center_lat_deg: float = -87.0,
    azimuth_step_deg: float = 1.0,
    n_sun_steps: int = 72,
    max_range_px: int = 500,
    region_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Compute a PSR mask from DEM using the horizon method.

    For each pixel in the region, computes horizon angles in all
    azimuth directions, then checks if the Sun is always below
    the horizon.

    Parameters
    ----------
    dem : 2D elevation array
    pixel_size_m : ground spacing per pixel
    lat_grid : 2D latitude grid (if None, uses center_lat_deg for all)
    center_lat_deg : default latitude if lat_grid not provided
    azimuth_step_deg : angular step for azimuth raycasting (default 1°)
    n_sun_steps : number of time steps for Sun position
    max_range_px : max raycast distance in pixels
    region_mask : optional boolean mask — only compute PSR where True

    Returns
    -------
    psr_mask : boolean array, True where permanently shadowed
    """
    rows, cols = dem.shape
    azimuths = np.deg2rad(np.arange(0, 360, azimuth_step_deg))

    # Sun positions for the given latitude
    if lat_grid is not None:
        ref_lat = float(np.median(lat_grid))
    else:
        ref_lat = center_lat_deg
    sun_positions = compute_sun_positions_full(ref_lat, n_steps=n_sun_steps)

    psr_mask = np.zeros((rows, cols), dtype=bool)

    # Determine which pixels to process
    if region_mask is not None:
        process_rows, process_cols = np.where(region_mask)
    else:
        # Default: process all pixels (slow for large DEMs)
        process_rows, process_cols = np.where(np.ones((rows, cols), dtype=bool))

    total = len(process_rows)
    for idx in range(total):
        r, c = process_rows[idx], process_cols[idx]

        if idx % 10000 == 0 and idx > 0:
            pct = 100.0 * idx / total
            print("    PSR computation: %d/%d (%.1f%%)" % (idx, total, pct), flush=True)

        horizon = compute_horizon_angles_single_pixel(
            dem, r, c, pixel_size_m, azimuths, max_range_px
        )
        psr_mask[r, c] = is_psr_from_horizon(horizon, azimuths, sun_positions)

    return psr_mask


def compute_illumination_from_horizon(
    dem: np.ndarray,
    pixel_size_m: float,
    lat_grid: np.ndarray | None = None,
    center_lat_deg: float = -87.0,
    azimuth_step_deg: float = 1.0,
    n_sun_steps: int = 72,
    max_range_px: int = 500,
    region_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute illumination fraction and PSR mask from DEM horizon method.

    For each pixel, computes horizon angles and checks how many
    time steps the Sun is above the horizon. The illumination
    fraction = (sunlit time steps) / (total time steps).

    Parameters
    ----------
    dem : 2D elevation array
    pixel_size_m : ground spacing
    lat_grid : 2D latitude grid
    center_lat_deg : default latitude
    azimuth_step_deg : azimuth resolution
    n_sun_steps : time steps per year
    max_range_px : max raycast distance
    region_mask : optional region to process

    Returns
    -------
    illumination : float32 array, 0.0 (permanent shadow) to 1.0 (always lit)
    psr_mask : boolean array, True where PSR
    """
    rows, cols = dem.shape
    azimuths = np.deg2rad(np.arange(0, 360, azimuth_step_deg))

    if lat_grid is not None:
        ref_lat = float(np.median(lat_grid))
    else:
        ref_lat = center_lat_deg
    sun_positions = compute_sun_positions_full(ref_lat, n_steps=n_sun_steps)

    illumination = np.zeros((rows, cols), dtype=np.float32)
    psr_mask = np.zeros((rows, cols), dtype=bool)

    if region_mask is not None:
        process_rows, process_cols = np.where(region_mask)
    else:
        process_rows, process_cols = np.where(np.ones((rows, cols), dtype=bool))

    total = len(process_rows)
    for idx in range(total):
        r, c = process_rows[idx], process_cols[idx]

        if idx % 10000 == 0 and idx > 0:
            pct = 100.0 * idx / total
            print("    Horizon illumination: %d/%d (%.1f%%)" % (idx, total, pct), flush=True)

        horizon = compute_horizon_angles_single_pixel(
            dem, r, c, pixel_size_m, azimuths, max_range_px
        )

        # Count sunlit time steps
        sunlit_count = 0
        for sun in sun_positions:
            sun_elev_rad = np.radians(sun.elevation_deg)
            sun_az_rad = np.radians(sun.azimuth_deg)

            az_diff = np.abs(azimuths - sun_az_rad)
            az_diff = np.minimum(az_diff, 2 * np.pi - az_diff)
            nearest_idx = np.argmin(az_diff)

            if sun_elev_rad >= horizon[nearest_idx]:
                sunlit_count += 1

        illum_fraction = sunlit_count / len(sun_positions)
        illumination[r, c] = illum_fraction
        psr_mask[r, c] = (illum_fraction == 0.0)

    return illumination, psr_mask


def build_horizon_database(
    dem: np.ndarray,
    pixel_size_m: float,
    azimuth_step_deg: float = 1.0,
    max_range_px: int = 500,
    region_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Precompute and cache horizon angles for all pixels in a region.

    This builds the horizon database that can be reused for both
    PSR identification and double-shadow testing.

    Parameters
    ----------
    dem : 2D elevation array
    pixel_size_m : ground spacing
    azimuth_step_deg : azimuth resolution
    max_range_px : max raycast distance
    region_mask : boolean mask of pixels to process

    Returns
    -------
    horizon_db : 3D array (n_pixels, n_azimuths) of horizon angles in radians
                  Only for pixels where region_mask is True
    pixel_coords : 2D array (n_pixels, 2) of (row, col) for each entry
    azimuths : 1D array of azimuth angles in radians
    """
    rows, cols = dem.shape
    azimuths = np.deg2rad(np.arange(0, 360, azimuth_step_deg))
    n_az = len(azimuths)

    if region_mask is not None:
        proc_rows, proc_cols = np.where(region_mask)
    else:
        proc_rows, proc_cols = np.where(np.ones((rows, cols), dtype=bool))

    n_pixels = len(proc_rows)
    horizon_db = np.zeros((n_pixels, n_az), dtype=np.float32)
    pixel_coords = np.column_stack([proc_rows, proc_cols])

    for idx in range(n_pixels):
        r, c = proc_rows[idx], proc_cols[idx]

        if idx % 5000 == 0 and idx > 0:
            pct = 100.0 * idx / n_pixels
            print("    Building horizon DB: %d/%d (%.1f%%)" % (idx, n_pixels, pct), flush=True)

        horizon_db[idx] = compute_horizon_angles_single_pixel(
            dem, r, c, pixel_size_m, azimuths, max_range_px
        )

    return horizon_db, pixel_coords, azimuths
