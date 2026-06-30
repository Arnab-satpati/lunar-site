"""
Prepare LDEM basemap for web visualization.
Uses LDEM_85S_10M overviews for fast reads; generates hillshade at 50 m/px.
"""
import sys
import time
import numpy as np
import rasterio
from rasterio.transform import from_bounds
from rasterio.crs import CRS
from rasterio.windows import Window
from pyproj import Transformer
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LDEM_JP2 = PROJECT_ROOT / "ldem_85s_10m.jp2"
OUT_DIR = PROJECT_ROOT / "web" / "frontend" / "public" / "lunar"

MISSION_BOUNDS_GEO = {
    "lat_min": -88.0669,
    "lat_max": -83.9681,
    "lon_min": -19.4065,
    "lon_max": 40.2130,
}

DFSAR_SPS_PROJ4 = "+proj=stere +lat_0=-90 +lon_0=0 +x_0=0 +y_0=0 +R=1737400 +units=m +no_defs"
_to_sps = Transformer.from_crs("GCS_Moon_2000", DFSAR_SPS_PROJ4, always_xy=True)

DFSAR_CRS_WKT = (
    'PROJCS["POLARSTEREOGRAPHIC MOON",'
    'GEOGCS["GCS_MOON",'
    'DATUM["D_MOON",SPHEROID["MOON_polarRadius",1737400,0]],'
    'PRIMEM["Reference_Meridian",0],'
    'UNIT["degree",0.0174532925199433]],'
    'PROJECTION["Polar_Stereographic"],'
    'PARAMETER["latitude_of_origin",-90],'
    'PARAMETER["central_meridian",0],'
    'PARAMETER["false_easting",0],'
    'PARAMETER["false_northing",0],'
    'UNIT["metre",1],'
    'AXIS["Easting",EAST],'
    'AXIS["Northing",NORTH]]'
)


def generate_hillshade(elevation, resolution=50.0, azimuth=315, altitude=45):
    azimuth = np.radians(azimuth)
    altitude = np.radians(altitude)
    dy, dx = np.gradient(elevation, resolution)
    slope = np.arctan(np.sqrt(dx**2 + dy**2))
    aspect = np.arctan2(-dx, dy)
    shaded = np.cos(altitude) * np.cos(slope) + np.sin(altitude) * np.sin(slope) * np.cos(azimuth - aspect)
    shaded = np.clip(shaded, 0, 1)
    return (shaded * 255).astype(np.uint8)


def generate_terrain_shading(elevation, resolution=50.0):
    print("    hillshade pass 1/4...", flush=True)
    hs1 = generate_hillshade(elevation, resolution, azimuth=315, altitude=45).astype(np.float32)
    print("    hillshade pass 2/4...", flush=True)
    hs2 = generate_hillshade(elevation, resolution, azimuth=45, altitude=55).astype(np.float32)
    print("    hillshade pass 3/4...", flush=True)
    hs3 = generate_hillshade(elevation, resolution, azimuth=135, altitude=35).astype(np.float32)
    print("    hillshade pass 4/4...", flush=True)
    hs4 = generate_hillshade(elevation, resolution, azimuth=225, altitude=50).astype(np.float32)

    combined = (hs1 * 0.35 + hs2 * 0.25 + hs3 * 0.2 + hs4 * 0.2)

    print("    slope-based darkening...", flush=True)
    dy, dx = np.gradient(elevation, resolution)
    slope_deg = np.degrees(np.arctan(np.sqrt(dx**2 + dy**2)))
    slope_factor = np.clip(1.0 - slope_deg / 60.0, 0.3, 1.0)

    result = combined * slope_factor
    result = np.clip(result, 0, 255).astype(np.uint8)
    return result, slope_deg


def create_geotiff(data, output_path, crs_wkt, transform, dtype=None):
    if dtype is None:
        dtype = data.dtype
    h, w = data.shape
    with rasterio.open(
        output_path, "w",
        driver="GTiff",
        height=h, width=w,
        count=1, dtype=dtype,
        crs=CRS.from_wkt(crs_wkt),
        transform=transform,
        compress="deflate",
    ) as dst:
        dst.write(data, 1)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 60, flush=True)
    print("STEP 1: Reading LDEM metadata", flush=True)
    print("=" * 60, flush=True)

    if not LDEM_JP2.exists():
        print(f"ERROR: LDEM file not found: {LDEM_JP2}")
        return

    with rasterio.open(LDEM_JP2) as src:
        ldem_w, ldem_h = src.width, src.height
        ldem_transform = src.transform
        ldem_bounds = src.bounds
        overviews = src.overviews(1)
        print(f"  Dimensions: {ldem_w} x {ldem_h}")
        print(f"  Bounds: {ldem_bounds}")
        print(f"  Available overviews: {overviews}")

    print(f"\n{'=' * 60}", flush=True)
    print("STEP 2: Computing crop window", flush=True)
    print("=" * 60, flush=True)

    xs, ys = [], []
    for lat, lon in [
        (MISSION_BOUNDS_GEO["lat_min"], MISSION_BOUNDS_GEO["lon_min"]),
        (MISSION_BOUNDS_GEO["lat_min"], MISSION_BOUNDS_GEO["lon_max"]),
        (MISSION_BOUNDS_GEO["lat_max"], MISSION_BOUNDS_GEO["lon_min"]),
        (MISSION_BOUNDS_GEO["lat_max"], MISSION_BOUNDS_GEO["lon_max"]),
    ]:
        x, y = _to_sps.transform(lon, lat)
        xs.append(x)
        ys.append(y)
        print(f"  ({lat:.4f}, {lon:.4f}) -> ({x:.0f}, {y:.0f}) m")

    mission_x_min, mission_x_max = min(xs), max(xs)
    mission_y_min, mission_y_max = min(ys), max(ys)

    print(f"\n  Mission Moon SPS bounds:")
    print(f"    X: {mission_x_min:.0f} to {mission_x_max:.0f} (width: {mission_x_max - mission_x_min:.0f} m)")
    print(f"    Y: {mission_y_min:.0f} to {mission_y_max:.0f} (height: {mission_y_max - mission_y_min:.0f} m)")

    pad_m = 10000
    crop_x_min = mission_x_min - pad_m
    crop_x_max = mission_x_max + pad_m
    crop_y_min = mission_y_min - pad_m
    crop_y_max = mission_y_max + pad_m

    inv = ~ldem_transform
    px_x_min, px_y_max = inv * (crop_x_min, crop_y_min)
    px_x_max, px_y_min = inv * (crop_x_max, crop_y_max)

    col_off = max(0, int(px_x_min))
    row_off = max(0, int(px_y_min))
    col_end = min(ldem_w, int(px_x_max) + 1)
    row_end = min(ldem_h, int(px_y_max) + 1)

    crop_w = col_end - col_off
    crop_h = row_end - row_off

    print(f"  Full-res crop: cols {col_off}..{col_end}, rows {row_off}..{row_end}")
    print(f"  Full-res pixels: {crop_w} x {crop_h} = {crop_w * crop_h:,}")

    overview_level = 8
    native_res = 10.0
    overview_res = native_res * overview_level
    print(f"\n  Using overview level {overview_level} -> {overview_res:.0f} m/pixel")

    ds_w = crop_w // overview_level
    ds_h = crop_h // overview_level
    print(f"  Downsampled crop: {ds_w} x {ds_h} = {ds_w * ds_h:,} pixels")
    print(f"  Memory: {ds_w * ds_h * 4 / 1e6:.1f} MB (float32)")

    print(f"\n{'=' * 60}", flush=True)
    print("STEP 3: Reading LDEM at overview resolution", flush=True)
    print("=" * 60, flush=True)

    t0 = time.time()
    with rasterio.open(LDEM_JP2) as src:
        window = Window(col_off, row_off, crop_w, crop_h)
        elevation = src.read(
            1, window=window,
            out_shape=(ds_h, ds_w),
        ).astype(np.float32)
    t1 = time.time()
    print(f"  Read {ds_w}x{ds_h} in {t1-t0:.1f}s")
    print(f"  Elevation range: {np.nanmin(elevation):.1f} to {np.nanmax(elevation):.1f} m")
    print(f"  Mean: {np.nanmean(elevation):.1f} m, StdDev: {np.nanstd(elevation):.1f} m")

    effective_res = overview_res
    crop_transform = from_bounds(
        crop_x_min, crop_y_min, crop_x_max, crop_y_max,
        ds_w, ds_h,
    )

    print(f"\n{'=' * 60}", flush=True)
    print("STEP 4: Saving DEM", flush=True)
    print("=" * 60, flush=True)

    dem_path = OUT_DIR / "dem_mosps.tif"
    create_geotiff(elevation, dem_path, DFSAR_CRS_WKT, crop_transform, dtype="float32")
    print(f"  Saved: {dem_path} ({dem_path.stat().st_size/1e6:.1f} MB)")

    print(f"\n{'=' * 60}", flush=True)
    print("STEP 5: Generating terrain shading", flush=True)
    print("=" * 60, flush=True)

    t0 = time.time()
    hs, slope_deg = generate_terrain_shading(elevation, resolution=effective_res)
    t1 = time.time()
    print(f"  Hillshade computed in {t1-t0:.1f}s")

    hs_path = OUT_DIR / "hillshade_mosps.tif"
    create_geotiff(hs, hs_path, DFSAR_CRS_WKT, crop_transform, dtype="uint8")
    print(f"  Saved hillshade: {hs_path} ({hs_path.stat().st_size/1e6:.1f} MB)")

    print(f"\n  Generating PNG version for web...", flush=True)
    try:
        from PIL import Image
        png_path = OUT_DIR / "hillshade_mosps.png"
        im = Image.fromarray(hs, mode='L')
        im.save(png_path, format='PNG', optimize=True)
        print(f"  Saved PNG: {png_path} ({png_path.stat().st_size/1e6:.1f} MB)")
    except Exception as e:
        print(f"  PNG generation failed: {e}")

    slope_path = OUT_DIR / "slope_mosps.tif"
    create_geotiff(slope_deg, slope_path, DFSAR_CRS_WKT, crop_transform, dtype="float32")
    print(f"  Saved slope: {slope_path} ({slope_path.stat().st_size/1e6:.1f} MB)")

    center_lat = (MISSION_BOUNDS_GEO["lat_min"] + MISSION_BOUNDS_GEO["lat_max"]) / 2
    center_lon = (MISSION_BOUNDS_GEO["lon_min"] + MISSION_BOUNDS_GEO["lon_max"]) / 2
    cx, cy = _to_sps.transform(center_lon, center_lat)

    print(f"\n{'=' * 60}", flush=True)
    print("SUMMARY", flush=True)
    print("=" * 60, flush=True)
    print(f"  Center Moon SPS: ({cx:.0f}, {cy:.0f}) m")
    print(f"  Crop: {ds_w} x {ds_h} pixels at {effective_res:.0f} m/pixel")
    print(f"  Output files:")
    for f in sorted(OUT_DIR.glob("*.tif")):
        sz = f.stat().st_size / 1e6
        print(f"    {f.name}  ({sz:.1f} MB)")
    print(f"\nDone.", flush=True)


if __name__ == "__main__":
    main()
