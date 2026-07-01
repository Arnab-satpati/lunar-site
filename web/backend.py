"""
FastAPI backend for Lunar Ice Detection Dashboard.
Auto-discovers outputs from the Python processing pipeline.
Serves LDEM hillshade basemap and DFSAR scientific overlays.
"""
import os
import csv
import json
import re
import urllib.request
import urllib.parse
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
import numpy as np

app = FastAPI(title="Lunar Ice Detection API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
LUNAR_DIR = Path(__file__).resolve().parent / "frontend" / "public" / "lunar"

# Authoritative mission coordinates
MISSION_BOUNDS = {
    "lat_min": -88.0669,
    "lat_max": -83.9681,
    "lon_min": -19.4065,
    "lon_max": 40.2130,
}

PRIMARY_LANDING_SITE = {
    "lat": -87.3448,
    "lon": 13.4454,
    "name": "Primary Landing Site",
}

DRILL_TARGET = {
    "lat": -87.3025,
    "lon": -5.2111,
    "name": "Drill Target",
}


def parse_report(report_path: Path) -> dict:
    """Parse report.txt into structured data."""
    text = report_path.read_text(encoding="utf-8", errors="replace")
    result = {}
    
    # Extract key values with regex
    patterns = {
        "generated": r"Generated:\s*(.+)",
        "detection_method": r"Detection method:\s*(.+)",
        "cpr_threshold": r"CPR threshold:\s*(.+)",
        "dop_threshold": r"DOP threshold:\s*(.+)",
        "raster_rows": r"(\d+) rows x (\d+) cols",
        "pixel_spacing": r"Pixel spacing:\s*([\d.]+) m",
        "ice_pixels": r"Ice/water candidate pixels:\s*([\d,]+)",
        "total_pixels": r"([\d,]+)\s*\(",
        "ice_area_km2": r"Estimated ice/water area:\s*([\d.]+)\s*km",
        "mean_cpr_candidates": r"Mean CPR in candidates:\s*([\d.]+)",
        "mean_dop_candidates": r"Mean DOP in candidates:\s*([\d.]+)",
        "lat_min": r"Latitude:\s*([-\d.]+)\s*to\s*([-\d.]+)",
        "lon_min": r"Longitude:\s*([-\d.]+)\s*to\s*([-\d.]+)",
        "volume_m3": r"Estimated volume:\s*([\d,.]+)\s*m",
        "traverse_distance": r"One-way distance:\s*([\d,]+)\s*m",
        "round_trip": r"Round-trip distance:\s*([\d,]+)\s*m",
        "waypoints": r"Path waypoints:\s*(\d+)",
    }
    
    for key, pattern in patterns.items():
        m = re.search(pattern, text)
        if m:
            result[key] = m.groups() if len(m.groups()) > 1 else m.group(1)
    
    # Parse landing sites section
    sites = []
    site_blocks = re.findall(r"SITE (\d+)\s+\(ranked #(\d+) by density\)(.*?)(?=SITE \d+|$)", text, re.DOTALL)
    for site_id, rank, block in site_blocks:
        site = {"site_id": int(site_id), "rank": int(rank)}
        for field, label in [
            ("center_lat", r"Center lat/lon:\s*([-\d.]+)"),
            ("center_lon", r"Center lat/lon:\s*[-\d.]+\s*deg lat,\s*([+\-\d.]+)"),
            ("ice_pixels", r"Ice pixels:\s*([\d,]+)"),
            ("bbox_area_km2", r"Bounding box area:\s*([\d.]+)"),
            ("density", r"Ice density:\s*([\d.]+)"),
            ("mean_cpr", r"Mean CPR:\s*([\d.]+)"),
            ("max_cpr", r"max:\s*([\d.]+)"),
            ("mean_dop", r"Mean DOP:\s*([\d.]+)"),
            ("min_dop", r"min:\s*([\d.]+)"),
        ]:
            m = re.search(label, block)
            if m:
                site[field] = float(m.group(1).replace(",", ""))
        sites.append(site)
    result["hotspot_sites"] = sites
    
    # Parse scored sites
    scored = []
    scored_blocks = re.findall(r"#(\d+)\s+Site (\d+)\s+Score:\s*([\d.]+)(.*?)(?=#\d+|ICE VOLUME)", text, re.DOTALL)
    for rank, site_id, score, block in scored_blocks:
        s = {"rank": int(rank), "site_id": int(site_id), "score": float(score)}
        for field, label in [
            ("lander_lat", r"Lander lat/lon:\s*([-\d.]+)"),
            ("lander_lon", r"Lander lat/lon:\s*[-\d.]+\s*deg lat,\s*([+\-\d.]+)"),
            ("drill_lat", r"Drill lat/lon:\s*([-\d.]+)"),
            ("drill_lon", r"Drill lat/lon:\s*[-\d.]+\s*deg lat,\s*([+\-\d.]+)"),
            ("traverse_m", r"Traverse distance:\s*([\d,]+)"),
            ("ice_density", r"Ice density:\s*([\d.]+)"),
            ("proximity_score", r"Proximity score:\s*([\d.]+)"),
            ("dsc_distance", r"DSC distance:\s*([\d,]+)"),
        ]:
            m = re.search(label, block)
            if m:
                val = m.group(1).replace(",", "")
                s[field] = float(val) if "." in val else int(val)
        scored.append(s)
    result["scored_sites"] = scored
    
    # Scene bounds
    try:
        result["scene_bounds"] = {
            "north": float(result.get("lat_min", [-84.76])[0]) if isinstance(result.get("lat_min"), tuple) else -83.49,
            "south": float(result.get("lat_min", [-87.84])[-1]) if isinstance(result.get("lat_min"), tuple) else -87.84,
            "west": float(result.get("lon_min", [-32.79])[0]) if isinstance(result.get("lon_min"), tuple) else -32.79,
            "east": float(result.get("lon_min", [65.87])[-1]) if isinstance(result.get("lon_min"), tuple) else 65.87,
        }
    except:
        result["scene_bounds"] = {"north": -83.49, "south": -87.84, "west": -32.79, "east": 65.87}
    
    return result


def read_csv_file(csv_path: Path, limit: int = None) -> list:
    """Read a CSV file into a list of dicts."""
    rows = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            if limit and i >= limit:
                break
            # Convert numeric values
            for k, v in row.items():
                try:
                    row[k] = float(v)
                except (ValueError, TypeError):
                    pass
            rows.append(row)
    return rows


def read_npy_stats(npy_path: Path) -> dict:
    """Return shape and summary statistics for a NumPy raster."""
    arr = np.load(npy_path, mmap_mode="r")
    return {
        "shape": list(arr.shape),
        "dtype": str(arr.dtype),
        "size_bytes": int(npy_path.stat().st_size),
        "min": float(np.nanmin(arr)),
        "max": float(np.nanmax(arr)),
        "mean": float(np.nanmean(arr)),
        "std": float(np.nanstd(arr)),
    }


def read_geotiff_metadata(tiff_path: Path) -> dict:
    """Return core GeoTIFF metadata when rasterio is available."""
    try:
        import rasterio
    except Exception:
        return {"path": tiff_path.name, "available": False}

    with rasterio.open(tiff_path) as src:
        return {
            "path": tiff_path.name,
            "available": True,
            "width": src.width,
            "height": src.height,
            "count": src.count,
            "dtype": src.dtypes[0],
            "crs": src.crs.to_string() if src.crs else None,
            "crs_wkt": src.crs.to_wkt() if src.crs else None,
            "transform": list(src.transform)[:6],
            "bounds": [src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top],
            "res": list(src.res),
            "nodata": src.nodata,
            "tags": src.tags(),
        }


def discover_source_crs(orbit_dir: Path) -> dict:
    """Discover the source DFSAR CRS and transform from input_sources.csv.

    Reads the first source GeoTIFF to extract the native Polar Stereographic
    Moon CRS and affine transform, which defines the correct pixel-to-meter
    mapping for the NPY rasters (they share the same grid).

    Returns dict with keys: crs_wkt, crs_proj4, transform (6 floats),
    bounds (4 floats: left/bottom/right/top in meters), width, height.
    Returns empty dict on failure.
    """
    csv_path = orbit_dir / "input_sources.csv"
    if not csv_path.exists():
        return {}

    try:
        import rasterio
        import csv as _csv
    except Exception:
        return {}

    try:
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = _csv.DictReader(f)
            for row in reader:
                tif_path = Path(row.get("file", ""))
                if tif_path.exists() and tif_path.suffix.lower() == ".tif":
                    with rasterio.open(tif_path) as src:
                        if src.crs and src.transform:
                            return {
                                "crs_wkt": src.crs.to_wkt(),
                                "crs_proj4": src.crs.to_proj4() if hasattr(src.crs, 'to_proj4') else None,
                                "transform": list(src.transform)[:6],
                                "bounds": [src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top],
                                "width": src.width,
                                "height": src.height,
                                "res": list(src.res),
                            }
    except Exception:
        pass

    return {}


def ensure_geotiffs_from_npy(orbit_dir: Path) -> list:
    """Create properly georeferenced MOON_SPS GeoTIFFs from NPY rasters.

    The NPY arrays share the same pixel grid as the source DFSAR GeoTIFFs
    (Polar Stereographic Moon, 25m pixels). This function reads the source
    CRS/transform and creates GeoTIFFs that OpenLayers can render correctly
    in the MOON_SPS view projection without distortion.

    Returns list of created GeoTIFF filenames.
    """
    created = []
    web_dir = orbit_dir / "web"
    web_dir.mkdir(exist_ok=True)

    try:
        import rasterio
        from rasterio.transform import from_bounds
        from rasterio.crs import CRS
        import numpy as np
    except Exception:
        return created

    source_info = discover_source_crs(orbit_dir)
    if not source_info or not source_info.get("crs_wkt"):
        return created

    crs = CRS.from_wkt(source_info["crs_wkt"])
    src_transform = source_info["transform"]
    src_bounds = source_info["bounds"]

    products = [
        ("cpr", "cpr.npy", crs, src_transform, src_bounds, np.float64, 0.0, 2.0),
        ("dop", "dop.npy", crs, src_transform, src_bounds, np.float64, 0.0, 1.0),
        ("ice_mask", "ice_mask.npy", crs, src_transform, src_bounds, np.uint8, None, None),
        ("ice_score", "ice_score.npy", crs, src_transform, src_bounds, np.float64, 0.0, 1.0),
    ]

    for name, npy_name, tif_crs, tif_transform, tif_bounds, out_dtype, clip_min, clip_max in products:
        npy_path = orbit_dir / f"{npy_name}.tif"
        if npy_path.exists():
            continue

        npy_path_raw = orbit_dir / f"{npy_name}"
        if not npy_path_raw.exists():
            continue

        out_tif = web_dir / f"{name}_mosps.tif"
        if out_tif.exists():
            try:
                with rasterio.open(out_tif) as check:
                    if check.width == source_info["width"] and check.height == source_info["height"]:
                        continue
            except Exception:
                pass

        try:
            data = np.load(npy_path_raw)
            if data.dtype == bool:
                data = data.astype(np.uint8)

            if clip_min is not None or clip_max is not None:
                d = data.astype(np.float64)
                if clip_min is not None:
                    d = np.clip(d, clip_min, None)
                if clip_max is not None:
                    d = np.clip(d, None, clip_max)
                if out_dtype == np.uint8:
                    mn, mx = float(np.nanmin(d)), float(np.nanmax(d))
                    if mx > mn:
                        data = ((d - mn) / (mx - mn) * 255.0).astype(np.uint8)
                    else:
                        data = np.zeros_like(d, dtype=np.uint8)
                else:
                    data = d.astype(out_dtype)

            h, w = data.shape[:2]
            tf = rasterio.transform.Affine(*tif_transform[:6])

            with rasterio.open(
                out_tif, "w",
                driver="GTiff",
                height=h, width=w,
                count=1, dtype=data.dtype,
                crs=tif_crs,
                transform=tf,
                compress="deflate",
            ) as dst:
                dst.write(data, 1)

            created.append(out_tif.name)
        except Exception:
            continue

    return created


def ensure_geopngs(orbit_dir: Path) -> list:
    """Create georeferenced PNG derivatives for GeoTIFFs in orbit_dir/web.

    This helper generates lightweight PNGs that match the GeoTIFF pixel grid
    so the frontend can display overlays without pixel:extent mismatches.
    If rasterio or Pillow are not available, it skips generation quietly.
    Returns list of created PNG filenames.
    """
    created = []
    web_dir = orbit_dir / "web"
    if not web_dir.exists():
        return created

    try:
        import rasterio
        from PIL import Image
        import numpy as np
    except Exception:
        return created

    for tif in sorted(web_dir.glob("*.tif")):
        png_path = web_dir / f"{tif.stem}.png"
        if png_path.exists():
            try:
                with Image.open(png_path) as im:
                    with rasterio.open(tif) as rs:
                        if im.size == (rs.width, rs.height):
                            continue
            except Exception:
                pass

        try:
            with rasterio.open(tif) as src:
                arr = src.read()
                bands = arr.shape[0]
                if bands == 1:
                    data = arr[0]
                    if src.nodata is not None:
                        data = np.where(data == src.nodata, np.nan, data)
                    amin = float(np.nanmin(data))
                    amax = float(np.nanmax(data))
                    if amax == amin:
                        norm = np.zeros_like(data, dtype=np.uint8)
                    else:
                        norm = ((data - amin) / (amax - amin) * 255.0).astype(np.uint8)
                    im = Image.fromarray(norm, mode='L')
                elif bands >= 3:
                    def norm_band(band):
                        band = band.astype('float64')
                        if src.nodata is not None:
                            band = np.where(band == src.nodata, np.nan, band)
                        mn = float(np.nanmin(band))
                        mx = float(np.nanmax(band))
                        if mx == mn:
                            return np.zeros_like(band, dtype=np.uint8)
                        return ((band - mn) / (mx - mn) * 255.0).astype(np.uint8)
                    rgb = np.dstack([norm_band(arr[0]), norm_band(arr[1]), norm_band(arr[2])])
                    im = Image.fromarray(rgb, mode='RGB')
                else:
                    band = arr[0].astype('float64')
                    mn, mx = float(np.nanmin(band)), float(np.nanmax(band))
                    norm = np.zeros_like(band, dtype=np.uint8) if mx == mn else ((band - mn) / (mx - mn) * 255.0).astype(np.uint8)
                    im = Image.fromarray(norm, mode='L')

                im = im.resize((src.width, src.height)) if im.size != (src.width, src.height) else im
                im.save(png_path, format='PNG')
                created.append(png_path.name)
        except Exception:
            continue

    return created


def scan_outputs() -> dict:
    """Scan all output directories and build manifest."""
    manifest = {"orbits": []}
    
    if not OUTPUTS_DIR.exists():
        return manifest
    
    for orbit_dir in sorted(OUTPUTS_DIR.iterdir()):
        if not orbit_dir.is_dir() or not orbit_dir.name.startswith("orbit_"):
            continue
        
        orbit = {
            "name": orbit_dir.name,
            "path": str(orbit_dir),
            "mode": "proxy" if "proxy" in orbit_dir.name else "true",
            "pngs": [],
            "csvs": [],
            "npys": [],
            "txts": [],
            "web_pngs": [],
        }
        
        for f in orbit_dir.iterdir():
            if f.suffix == ".png":
                orbit["pngs"].append(f.name)
            elif f.suffix == ".csv":
                orbit["csvs"].append(f.name)
            elif f.suffix == ".npy":
                orbit["npys"].append(f.name)
            elif f.suffix == ".txt":
                orbit["txts"].append(f.name)
        
        web_dir = orbit_dir / "web"
        if web_dir.exists():
            for f in web_dir.iterdir():
                if f.suffix == ".png":
                    orbit["web_pngs"].append(f.name)
        
        manifest["orbits"].append(orbit)
    
    return manifest


@app.get("/api/manifest")
def get_manifest():
    """Get full manifest of available outputs."""
    return scan_outputs()


@app.get("/api/orbits")
def list_orbits():
    """List all available orbit output directories."""
    manifest = scan_outputs()
    return manifest["orbits"]


@app.get("/api/orbit/{orbit_name}/summary")
def get_summary(orbit_name: str):
    """Get summary statistics for an orbit."""
    summary_path = OUTPUTS_DIR / orbit_name / "summary.csv"
    if not summary_path.exists():
        raise HTTPException(404, f"Summary not found for {orbit_name}")
    rows = read_csv_file(summary_path)
    return rows[0] if rows else {}


@app.get("/api/orbit/{orbit_name}/report")
def get_report(orbit_name: str):
    """Get parsed report for an orbit."""
    report_path = OUTPUTS_DIR / orbit_name / "report.txt"
    if not report_path.exists():
        raise HTTPException(404, f"Report not found for {orbit_name}")
    return parse_report(report_path)


@app.get("/api/orbit/{orbit_name}/hotspots")
def get_hotspots(orbit_name: str):
    """Get hotspot landing site candidates."""
    csv_path = OUTPUTS_DIR / orbit_name / "hotspots.csv"
    if not csv_path.exists():
        raise HTTPException(404, f"Hotspots not found for {orbit_name}")
    return read_csv_file(csv_path)


@app.get("/api/orbit/{orbit_name}/candidates")
def get_candidates(orbit_name: str, limit: int = 50):
    """Get candidate ice locations."""
    csv_path = OUTPUTS_DIR / orbit_name / "candidates.csv"
    if not csv_path.exists():
        raise HTTPException(404, f"Candidates not found for {orbit_name}")
    return read_csv_file(csv_path, limit=limit)


@app.get("/api/orbit/{orbit_name}/ice_locations")
def get_ice_locations(orbit_name: str, limit: int = 500):
    """Get ice detection locations (paginated)."""
    csv_path = OUTPUTS_DIR / orbit_name / "ice_locations.csv"
    if not csv_path.exists():
        raise HTTPException(404, f"Ice locations not found for {orbit_name}")
    return read_csv_file(csv_path, limit=limit)


@app.get("/api/orbit/{orbit_name}/ice_locations/stats")
def get_ice_location_stats(orbit_name: str):
    """Get statistics about ice locations without loading all rows."""
    csv_path = OUTPUTS_DIR / orbit_name / "ice_locations.csv"
    if not csv_path.exists():
        raise HTTPException(404)
    
    count = 0
    cpr_sum = 0.0
    dop_sum = 0.0
    cpr_min = float("inf")
    cpr_max = float("-inf")
    dop_min = float("inf")
    dop_max = float("-inf")
    lat_min = float("inf")
    lat_max = float("-inf")
    lon_min = float("inf")
    lon_max = float("-inf")
    
    with open(csv_path, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            count += 1
            cpr = float(row["cpr"])
            dop = float(row["dop"])
            lat = float(row["latitude"])
            lon = float(row["longitude"])
            cpr_sum += cpr
            dop_sum += dop
            cpr_min = min(cpr_min, cpr)
            cpr_max = max(cpr_max, cpr)
            dop_min = min(dop_min, dop)
            dop_max = max(dop_max, dop)
            lat_min = min(lat_min, lat)
            lat_max = max(lat_max, lat)
            lon_min = min(lon_min, lon)
            lon_max = max(lon_max, lon)
    
    return {
        "count": count,
        "mean_cpr": cpr_sum / max(count, 1),
        "mean_dop": dop_sum / max(count, 1),
        "cpr_range": [cpr_min, cpr_max],
        "dop_range": [dop_min, dop_max],
        "lat_range": [lat_min, lat_max],
        "lon_range": [lon_min, lon_max],
    }


@app.get("/api/orbit/{orbit_name}/files/{filename:path}")
def serve_file(orbit_name: str, filename: str):
    """Serve any output file (PNG, CSV, TXT, etc.)."""
    # Try the exact path first
    file_path = OUTPUTS_DIR / orbit_name / filename
    if not file_path.exists():
        # Try web subdirectory (for web-processed PNGs)
        file_path = OUTPUTS_DIR / orbit_name / "web" / filename
    if not file_path.exists():
        raise HTTPException(404, f"File not found: {filename}")
    
    media_types = {
        ".png": "image/png",
        ".csv": "text/csv",
        ".txt": "text/plain",
        ".json": "application/json",
        ".npy": "application/octet-stream",
    }
    media_type = media_types.get(file_path.suffix, "application/octet-stream")
    return FileResponse(file_path, media_type=media_type)


@app.get("/api/orbit/{orbit_name}/raster/{raster_name}/info")
def get_raster_info(orbit_name: str, raster_name: str):
    """Get metadata about a numpy raster."""
    npy_path = OUTPUTS_DIR / orbit_name / f"{raster_name}.npy"
    if not npy_path.exists():
        raise HTTPException(404, f"Raster not found: {raster_name}")

    result = read_npy_stats(npy_path)
    result["name"] = raster_name
    return result


@app.get("/api/orbit/{orbit_name}/diagnostics")
def get_orbit_diagnostics(orbit_name: str):
    """Get raster, GeoTIFF, and output-directory diagnostics for an orbit."""
    orbit_dir = OUTPUTS_DIR / orbit_name
    if not orbit_dir.exists():
        raise HTTPException(404, f"Orbit not found: {orbit_name}")

    report_path = orbit_dir / "report.txt"
    try:
        report = parse_report(report_path) if report_path.exists() else {}
    except Exception:
        report = {}

    diagnostics = {
        "orbit": orbit_name,
        "report": report,
        "npy_stats": {},
        "web_pngs": [],
        "geotiffs": {},
        "generated_geopngs": [],
        "source_crs": {},
        "raster_extent_srs": None,
    }

    for name in ["cpr", "dop", "ice_mask", "ice_score", "slope", "psr_mask", "illumination", "dpsr_mask", "stokes_s1", "stokes_s4"]:
        npy_path = orbit_dir / f"{name}.npy"
        if npy_path.exists():
            diagnostics["npy_stats"][name] = read_npy_stats(npy_path)

    source_info = discover_source_crs(orbit_dir)
    if source_info:
        diagnostics["source_crs"] = source_info
        diagnostics["raster_extent_srs"] = source_info.get("bounds")

    web_dir = orbit_dir / "web"
    if web_dir.exists():
        try:
            created_geotiffs = ensure_geotiffs_from_npy(orbit_dir)
            diagnostics["generated_geopngs"].extend(created_geotiffs)
        except Exception:
            pass

        diagnostics["web_pngs"] = sorted([f.name for f in web_dir.iterdir() if f.is_file() and f.suffix.lower() in (".png", ".tif")])

        for tiff_path in sorted(web_dir.glob("*.tif")):
            diagnostics["geotiffs"][tiff_path.name] = read_geotiff_metadata(tiff_path)

        try:
            created_pngs = ensure_geopngs(orbit_dir)
            diagnostics["generated_geopngs"].extend(created_pngs)
            diagnostics["web_pngs"] = sorted([f.name for f in web_dir.iterdir() if f.is_file() and f.suffix.lower() in (".png", ".tif")])
        except Exception:
            pass

    return diagnostics


@app.get("/api/all_results")
def get_all_results():
    """Get combined results from all orbits."""
    results = []
    
    for orbit_dir in sorted(OUTPUTS_DIR.iterdir()):
        if not orbit_dir.is_dir() or not orbit_dir.name.startswith("orbit_"):
            continue
        
        summary_path = orbit_dir / "summary.csv"
        if summary_path.exists():
            rows = read_csv_file(summary_path)
            if rows:
                row = rows[0]
                row["orbit"] = orbit_dir.name
                row["mode"] = "proxy" if "proxy" in orbit_dir.name else "true"
                results.append(row)
    
    return results


@app.get("/api/stats/combined")
def get_combined_stats():
    """Get combined statistics across all orbits."""
    total_ice_pixels = 0
    total_area_km2 = 0.0
    total_volume_m3 = 0.0
    best_score = 0.0
    best_site = None
    orbit_count = 0
    
    for orbit_dir in sorted(OUTPUTS_DIR.iterdir()):
        if not orbit_dir.is_dir() or not orbit_dir.name.startswith("orbit_"):
            continue
        
        summary_path = orbit_dir / "summary.csv"
        if summary_path.exists():
            rows = read_csv_file(summary_path)
            if rows:
                row = rows[0]
                orbit_count += 1
                try:
                    total_ice_pixels += int(float(row.get("ice_pixels", 0)))
                    total_area_km2 += float(row.get("ice_area_km2", 0))
                    total_volume_m3 += float(row.get("estimated_volume_m3", 0))
                    score = float(row.get("best_site_score", 0))
                    if score > best_score:
                        best_score = score
                        best_site = {
                            "orbit": orbit_dir.name,
                            "lat": row.get("lander_lat"),
                            "lon": row.get("lander_lon"),
                            "score": score,
                        }
                except (ValueError, TypeError):
                    pass
    
    return {
        "orbit_count": orbit_count,
        "total_ice_pixels": total_ice_pixels,
        "total_area_km2": round(total_area_km2, 2),
        "total_volume_m3": round(total_volume_m3, 0),
        "best_score": round(best_score, 4),
        "best_site": best_site,
    }


# ─────────────────────────────────────────────────────────────────────
#  DEM & MISSION ENDPOINTS
# ─────────────────────────────────────────────────────────────────────

@app.get("/api/dem/info")
def get_dem_info():
    """Get LDEM hillshade metadata for the basemap."""
    hillshade_path = LUNAR_DIR / "hillshade_mosps.tif"
    dem_path = LUNAR_DIR / "dem_mosps.tif"
    slope_path = LUNAR_DIR / "slope_mosps.tif"
    
    info = {
        "hillshade_available": hillshade_path.exists(),
        "dem_available": dem_path.exists(),
        "slope_available": slope_path.exists(),
        "mission_bounds": MISSION_BOUNDS,
        "primary_landing_site": PRIMARY_LANDING_SITE,
        "drill_target": DRILL_TARGET,
        "crs": "MOON_SPS",
        "projection": "Polar Stereographic",
        "crs_wkt": (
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
        ),
        "proj4": "+proj=stere +lat_0=-90 +lon_0=0 +x_0=0 +y_0=0 +R=1737400 +units=m +no_defs",
    }
    
    if hillshade_path.exists():
        try:
            import rasterio
            with rasterio.open(hillshade_path) as src:
                info["hillshade"] = {
                    "width": src.width,
                    "height": src.height,
                    "bounds": [src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top],
                    "transform": list(src.transform)[:6],
                    "res": list(src.res),
                    "crs": src.crs.to_string() if src.crs else None,
                }
        except Exception:
            info["hillshade"] = {"error": "Could not read"}
    
    if dem_path.exists():
        try:
            import rasterio
            with rasterio.open(dem_path) as src:
                info["dem"] = {
                    "width": src.width,
                    "height": src.height,
                    "bounds": [src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top],
                    "transform": list(src.transform)[:6],
                    "res": list(src.res),
                    "dtype": src.dtypes[0],
                }
        except Exception:
            info["dem"] = {"error": "Could not read"}
    
    return info


@app.get("/api/dem/hillshade")
def serve_hillshade():
    """Serve the hillshade GeoTIFF basemap."""
    path = LUNAR_DIR / "hillshade_mosps.tif"
    if not path.exists():
        raise HTTPException(404, "Hillshade basemap not found")
    return FileResponse(path, media_type="image/tiff")


@app.get("/api/dem/dem")
def serve_dem():
    """Serve the DEM GeoTIFF (elevation values)."""
    path = LUNAR_DIR / "dem_mosps.tif"
    if not path.exists():
        raise HTTPException(404, "DEM basemap not found")
    return FileResponse(path, media_type="image/tiff")


@app.get("/api/dem/slope")
def serve_slope():
    """Serve the slope GeoTIFF."""
    path = LUNAR_DIR / "slope_mosps.tif"
    if not path.exists():
        raise HTTPException(404, "Slope raster not found")
    return FileResponse(path, media_type="image/tiff")


@app.get("/api/mission/bounds")
def get_mission_bounds():
    """Get the authoritative mission bounds."""
    return {
        "bounds": MISSION_BOUNDS,
        "primary_landing_site": PRIMARY_LANDING_SITE,
        "drill_target": DRILL_TARGET,
    }


@app.get("/api/mission/report")
def get_mission_report():
    """Get the combined mission report from all orbits."""
    report = {
        "orbits": [],
        "combined": {
            "total_ice_pixels": 0,
            "total_ice_area_km2": 0.0,
            "total_volume_m3": 0.0,
            "best_score": 0.0,
            "best_site": None,
        },
    }
    
    for orbit_dir in sorted(OUTPUTS_DIR.iterdir()):
        if not orbit_dir.is_dir() or not orbit_dir.name.startswith("orbit_"):
            continue
        
        orbit_name = orbit_dir.name
        mode = "proxy" if "proxy" in orbit_name else "true"
        
        orbit_data = {
            "name": orbit_name,
            "mode": mode,
            "summary": {},
            "report": {},
            "landing_sites": [],
            "drill_sites": [],
            "traverse": {},
        }
        
        summary_path = orbit_dir / "summary.csv"
        if summary_path.exists():
            rows = read_csv_file(summary_path)
            if rows:
                orbit_data["summary"] = rows[0]
                try:
                    report["combined"]["total_ice_pixels"] += int(float(rows[0].get("ice_pixels", 0)))
                    report["combined"]["total_ice_area_km2"] += float(rows[0].get("ice_area_km2", 0))
                    report["combined"]["total_volume_m3"] += float(rows[0].get("estimated_volume_m3", 0))
                    score = float(rows[0].get("best_site_score", 0))
                    if score > report["combined"]["best_score"]:
                        report["combined"]["best_score"] = score
                        report["combined"]["best_site"] = {
                            "orbit": orbit_name,
                            "lat": rows[0].get("lander_lat"),
                            "lon": rows[0].get("lander_lon"),
                            "score": score,
                        }
                except (ValueError, TypeError):
                    pass
        
        report_path = orbit_dir / "report.txt"
        if report_path.exists():
            orbit_data["report"] = parse_report(report_path)
        
        report["orbits"].append(orbit_data)
    
    report["combined"]["total_ice_area_km2"] = round(report["combined"]["total_ice_area_km2"], 2)
    report["combined"]["total_volume_m3"] = round(report["combined"]["total_volume_m3"], 0)
    report["combined"]["best_score"] = round(report["combined"]["best_score"], 4)
    
    return report


@app.get("/api/raster/pixel")
def get_pixel_value(orbit: str, raster: str, x: float, y: float):
    """Get the value of a raster at a specific Moon SPS coordinate."""
    npy_path = OUTPUTS_DIR / orbit / f"{raster}.npy"
    if not npy_path.exists():
        raise HTTPException(404, f"Raster not found: {raster}")
    
    try:
        import rasterio
        tif_candidates = [
            OUTPUTS_DIR / orbit / "web" / f"{raster}_mosps.tif",
            OUTPUTS_DIR / orbit / f"{raster}.tif",
        ]
        for tif_path in tif_candidates:
            if tif_path.exists():
                with rasterio.open(tif_path) as src:
                    row, col = rasterio.transform.rowcol(src.transform, x, y)
                    if 0 <= row < src.height and 0 <= col < src.width:
                        data = src.read(1)
                        value = float(data[row, col])
                        return {"value": value, "row": int(row), "col": int(col), "raster": raster}
        
        arr = np.load(npy_path, mmap_mode="r")
        return {"value": None, "error": "No GeoTIFF for georeferenced lookup", "shape": list(arr.shape)}
    except Exception as e:
        raise HTTPException(500, f"Error reading raster: {str(e)}")


@app.get("/api/dem/pixel")
def get_dem_pixel_value(x: float, y: float):
    """Get DEM elevation at Moon SPS coordinates."""
    dem_path = LUNAR_DIR / "dem_mosps.tif"
    if not dem_path.exists():
        raise HTTPException(404, "DEM not found")
    
    try:
        import rasterio
        with rasterio.open(dem_path) as src:
            row, col = rasterio.transform.rowcol(src.transform, x, y)
            if 0 <= row < src.height and 0 <= col < src.width:
                data = src.read(1)
                elevation = float(data[row, col])
                return {"elevation_m": elevation, "row": int(row), "col": int(col)}
            return {"elevation_m": None, "error": "Coordinates out of DEM bounds"}
    except Exception as e:
        raise HTTPException(500, f"Error reading DEM: {str(e)}")


# ─────────────────────────────────────────────────────────────────────
#  NASA MOON TREK PROXY
# ─────────────────────────────────────────────────────────────────────

NASA_BASE = "https://trek.nasa.gov/moon/trekarcgis/rest/services/LRO_WAC_Mosaic_SPole60_100m_v02/ImageServer/exportImage"
NASA_SPS_WKT = (
    'PROJCS["PolarStereographic_Moon",'
    'GEOGCS["GCS_Moon",'
    'DATUM["D_Moon",SPHEROID["Moon",1737400.0,0.0]],'
    'PRIMEM["Reference_Meridian",0.0],'
    'UNIT["Degree",0.0174532925199433]],'
    'PROJECTION["Stereographic_South_Pole"],'
    'PARAMETER["false_easting",0.0],'
    'PARAMETER["false_northing",0.0],'
    'PARAMETER["central_meridian",0.0],'
    'PARAMETER["standard_parallel_1",-90.0],'
    'UNIT["Meter",1.0]]'
)


@app.get("/api/nasa-trek")
async def proxy_nasa_trek(request: Request):
    """Proxy NASA Moon Trek requests, replacing SR codes with WKT."""
    qs = dict(request.query_params)
    bbox = qs.get("BBOX") or qs.get("bbox")
    if not bbox:
        raise HTTPException(400, "BBOX parameter required")

    params = {
        "BBOX": bbox,
        "BBOXSR": NASA_SPS_WKT,
        "IMAGESR": NASA_SPS_WKT,
        "SIZE": qs.get("SIZE") or qs.get("size") or "1024,1024",
        "FORMAT": qs.get("FORMAT") or qs.get("format") or "png",
        "F": "image",
        "TRANSPARENT": qs.get("TRANSPARENT") or qs.get("transparent") or "false",
        "DPI": qs.get("DPI") or qs.get("dpi") or "90",
    }

    url = f"{NASA_BASE}?{urllib.parse.urlencode(params)}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ISRO-Hackathon/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
            ct = resp.headers.get("Content-Type", "image/png")
            return FileResponse(
                __import__("io").BytesIO(data),
                media_type=ct,
                headers={"Cache-Control": "public, max-age=86400"},
            )
    except Exception as e:
        raise HTTPException(502, f"NASA proxy error: {str(e)}")


# ─────────────────────────────────────────────────────────────────────
#  STATIC FILE SERVING (production: serve built Next.js frontend)
# ─────────────────────────────────────────────────────────────────────

FRONTEND_OUT = Path(__file__).resolve().parent / "frontend" / "out"


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    """Serve the Next.js static export for all non-API routes."""
    if full_path.startswith("api/"):
        raise HTTPException(404, "API route not found")
    if FRONTEND_OUT.exists():
        file_path = FRONTEND_OUT / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        index = FRONTEND_OUT / "index.html"
        if index.is_file():
            return FileResponse(index)
    raise HTTPException(404, "Not found")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
