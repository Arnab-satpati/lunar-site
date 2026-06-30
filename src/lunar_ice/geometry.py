from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class GeometryGrid:
    """Geolocation grid mapping pixel (row, col) to latitude/longitude."""

    lat_grid: np.ndarray
    lon_grid: np.ndarray
    raster_rows: int
    raster_cols: int
    grid_rows: int
    grid_cols: int

    def pixel_to_latlon(self, row: float | np.ndarray, col: float | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Convert pixel coordinates to latitude/longitude via bilinear interpolation."""
        row = np.asarray(row, dtype="float64")
        col = np.asarray(col, dtype="float64")

        grid_r = row * (self.grid_rows - 1) / max(self.raster_rows - 1, 1)
        grid_c = col * (self.grid_cols - 1) / max(self.raster_cols - 1, 1)

        r0 = np.clip(np.floor(grid_r).astype(int), 0, self.grid_rows - 2)
        c0 = np.clip(np.floor(grid_c).astype(int), 0, self.grid_cols - 2)
        r1 = r0 + 1
        c1 = c0 + 1

        fr = grid_r - r0
        fc = grid_c - c0

        lat = (
            (1 - fr) * (1 - fc) * self.lat_grid[r0, c0]
            + (1 - fr) * fc * self.lat_grid[r0, c1]
            + fr * (1 - fc) * self.lat_grid[r1, c0]
            + fr * fc * self.lat_grid[r1, c1]
        )
        lon = (
            (1 - fr) * (1 - fc) * self.lon_grid[r0, c0]
            + (1 - fr) * fc * self.lon_grid[r0, c1]
            + fr * (1 - fc) * self.lon_grid[r1, c0]
            + fr * fc * self.lon_grid[r1, c1]
        )
        return lat, lon

    def latlon_to_pixel(self, lat: float, lon: float) -> tuple[int, int]:
        """Convert latitude/longitude to nearest pixel coordinates.

        Uses nearest-neighbor search on the geometry grid.
        """
        # Find the closest grid point
        lat_dist = np.abs(self.lat_grid - lat)
        lon_dist = np.abs(self.lon_grid - lon)
        total_dist = lat_dist + lon_dist
        idx = np.unravel_index(np.argmin(total_dist), total_dist.shape)
        grid_r, grid_c = idx

        # Convert grid coords back to raster coords
        row = int(grid_r * (self.raster_rows - 1) / max(self.grid_rows - 1, 1))
        col = int(grid_c * (self.raster_cols - 1) / max(self.grid_cols - 1, 1))
        return row, col

    def corners(self) -> dict[str, tuple[float, float]]:
        """Return the four corner lat/lon coordinates."""
        return {
            "upper_left": (float(self.lat_grid[0, 0]), float(self.lon_grid[0, 0])),
            "upper_right": (float(self.lat_grid[0, -1]), float(self.lon_grid[0, -1])),
            "lower_left": (float(self.lat_grid[-1, 0]), float(self.lon_grid[-1, 0])),
            "lower_right": (float(self.lat_grid[-1, -1]), float(self.lon_grid[-1, -1])),
        }


def load_geometry_grid(
    csv_path: str | Path,
    raster_rows: int,
    raster_cols: int,
    grid_rows: int | None = None,
    grid_cols: int | None = None,
) -> GeometryGrid:
    """Load a PRADAN DFSAR geometry CSV and build a geolocation grid.

    Parameters
    ----------
    csv_path : path to the geometry CSV (e.g. g_sri_xx_fp_xx_d18.csv)
    raster_rows : number of rows in the corresponding raster
    raster_cols : number of columns in the corresponding raster
    grid_rows : number of azimuth grid points (auto-detected if None)
    grid_cols : number of range grid points (auto-detected if None)
    """
    df = pd.read_csv(csv_path)
    n_rows = len(df)

    if grid_rows is not None and grid_cols is not None:
        expected = grid_rows * grid_cols
        if n_rows != expected:
            raise ValueError(
                f"Geometry CSV has {n_rows} rows, expected {expected} ({grid_rows} x {grid_cols})"
            )
    else:
        # Auto-detect grid dimensions from CSV row count and raster dimensions.
        # The grid is (grid_rows x grid_cols) = n_rows total cells.
        # grid_cols/grid_rows should approximate raster_cols/raster_rows.
        target_aspect = raster_cols / raster_rows

        # Find all factor pairs of n_rows, pick the one closest to target aspect
        best = None
        for r in range(1, int(n_rows**0.5) + 1):
            if n_rows % r == 0:
                c = n_rows // r
                aspect = c / r
                err = abs(aspect - target_aspect)
                if best is None or err < best[0]:
                    best = (err, r, c)
                # Also check the transposed pair
                err2 = abs(r / c - target_aspect)
                if err2 < best[0]:
                    best = (err2, c, r)

        if best is not None:
            grid_rows, grid_cols = best[1], best[2]
        else:
            # Should never happen, but fallback
            grid_cols = int(round((n_rows * target_aspect) ** 0.5))
            grid_rows = n_rows // grid_cols
            while grid_rows * grid_cols < n_rows:
                grid_cols += 1
                grid_rows = n_rows // grid_cols

    lat_grid = df.iloc[:, 0].values.reshape(grid_rows, grid_cols)
    lon_grid = df.iloc[:, 1].values.reshape(grid_rows, grid_cols)

    return GeometryGrid(
        lat_grid=lat_grid,
        lon_grid=lon_grid,
        raster_rows=raster_rows,
        raster_cols=raster_cols,
        grid_rows=grid_rows,
        grid_cols=grid_cols,
    )


def find_geometry_csvs(dfsar_dir: str | Path) -> dict[str, Path]:
    """Find geometry CSV files in a PRADAN DFSAR directory.

    Returns a dict mapping product type ('sri', 'sli', 'gri') to CSV path.
    """
    dfsar_dir = Path(dfsar_dir)
    csv_files = list(dfsar_dir.rglob("*.csv"))
    result: dict[str, Path] = {}
    for csv in csv_files:
        name = csv.stem.lower()
        if "_sri_" in name and csv.name not in result:
            result["sri"] = csv
        elif "_sli_" in name and csv.name not in result:
            result["sli"] = csv
        elif "_gri_" in name and csv.name not in result:
            result["gri"] = csv
    return result
