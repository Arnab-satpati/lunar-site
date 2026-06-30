from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import struct
import xml.etree.ElementTree as ET
import zlib

import numpy as np


@dataclass(frozen=True)
class Raster:
    data: np.ndarray
    profile: dict[str, Any] | None = None


def read_raster(path: str | Path) -> Raster:
    """Read GeoTIFF when rasterio is installed, otherwise read .npy arrays."""
    path = Path(path)
    if path.suffix.lower() == ".npy":
        return Raster(np.load(path), None)

    try:
        import rasterio
    except ImportError:
        if path.suffix.lower() in {".tif", ".tiff"}:
            return Raster(read_pds4_geotiff_array(path), None)
        raise RuntimeError("GeoTIFF input requires rasterio, or a PRADAN/PDS4 XML label beside the TIFF.")

    with rasterio.open(path) as src:
        data = src.read(1).astype("float64")
        profile = src.profile.copy()
    return Raster(data, profile)


def read_raster_window(path: str | Path, row_start: int, row_end: int, col_start: int, col_end: int) -> Raster:
    """Read a window/subset of a GeoTIFF to save memory."""
    path = Path(path)
    try:
        import rasterio
    except ImportError:
        raise RuntimeError("Windowed reading requires rasterio.")

    with rasterio.open(path) as src:
        window = rasterio.windows.Window(col_start, row_start, col_end - col_start, row_end - row_start)
        data = src.read(1, window=window).astype("float64")
        profile = src.profile.copy()
        profile.update(height=data.shape[0], width=data.shape[1])
    return Raster(data, profile)


def read_pds4_geotiff_array(path: str | Path) -> np.ndarray:
    """Read PRADAN PDS4-labeled TIFF arrays directly when GDAL/rasterio is unavailable."""
    path = Path(path)
    label = find_pds4_label(path)
    if label is None:
        raise RuntimeError(f"No PDS4 XML label found for {path}")

    meta = metadata_for_file(label, path.name)
    dtype_map = {
        "UnsignedLSB2": "<u2",
        "IEEE754LSBSingle": "<f4",
        "UnsignedByte": "u1",
    }
    dtype = dtype_map.get(meta["data_type"])
    if dtype is None:
        raise RuntimeError(f"Unsupported PDS4 data type {meta['data_type']} for {path.name}")

    count = int(meta["rows"]) * int(meta["cols"])
    with path.open("rb") as f:
        f.seek(int(meta["offset"]))
        arr = np.fromfile(f, dtype=np.dtype(dtype), count=count)
    if arr.size != count:
        raise RuntimeError(f"Could not read expected {count} pixels from {path}")
    return arr.reshape((int(meta["rows"]), int(meta["cols"]))).astype("float64")


def find_pds4_label(path: Path) -> Path | None:
    direct = path.with_name(path.stem.rsplit("_", 1)[0] + "_xx_m65.xml")
    candidates = list(path.parent.glob("*.xml"))
    if direct.exists():
        return direct
    for label in candidates:
        text = label.read_text(encoding="utf-8", errors="ignore")
        if path.name in text:
            return label
    return None


def metadata_for_file(label: Path, filename: str) -> dict[str, str | int]:
    root = ET.parse(label).getroot()
    ns = {"pds": "http://pds.nasa.gov/pds4/pds/v1"}
    for area in root.findall(".//pds:File_Area_Observational", ns):
        file_name = area.findtext(".//pds:file_name", namespaces=ns)
        if file_name != filename:
            continue
        array = area.find(".//pds:Array_2D_Image", ns)
        if array is None:
            break
        axes = array.findall(".//pds:Axis_Array", ns)
        if len(axes) < 2:
            break
        return {
            "offset": int(array.findtext(".//pds:offset", namespaces=ns) or "0"),
            "data_type": array.findtext(".//pds:data_type", namespaces=ns) or "",
            "rows": int(axes[0].findtext(".//pds:elements", namespaces=ns) or "0"),
            "cols": int(axes[1].findtext(".//pds:elements", namespaces=ns) or "0"),
        }
    raise RuntimeError(f"Could not find {filename} in PDS4 label {label}")


def write_array(path: str | Path, data: np.ndarray, profile: dict[str, Any] | None = None) -> None:
    """Write .npy by default, or GeoTIFF if the suffix is .tif/.tiff and rasterio exists."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.suffix.lower() in {".tif", ".tiff"}:
        try:
            import rasterio
        except ImportError as exc:
            raise RuntimeError("Writing GeoTIFF requires rasterio.") from exc
        if profile is None:
            raise ValueError("A raster profile is required to write GeoTIFF output.")
        out_profile = profile.copy()
        out_profile.update(count=1, dtype=str(data.dtype))
        with rasterio.open(path, "w", **out_profile) as dst:
            dst.write(data, 1)
        return

    np.save(path, data)


def write_pgm(path: str | Path, data: np.ndarray) -> None:
    """Write a simple grayscale preview image without matplotlib/Pillow."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(data, dtype="float64")
    finite = np.isfinite(arr)
    if not finite.any():
        scaled = np.zeros(arr.shape, dtype=np.uint8)
    else:
        lo, hi = np.nanpercentile(arr[finite], [2, 98])
        scaled = np.clip((arr - lo) / max(hi - lo, 1e-12), 0, 1)
        scaled = (scaled * 255).astype(np.uint8)
    with path.open("wb") as f:
        f.write(f"P5\n{scaled.shape[1]} {scaled.shape[0]}\n255\n".encode("ascii"))
        f.write(scaled.tobytes())


def normalize_uint8(data: np.ndarray, pmin: float = 2, pmax: float = 98) -> np.ndarray:
    arr = np.asarray(data, dtype="float64")
    finite = np.isfinite(arr)
    if not finite.any():
        return np.zeros(arr.shape, dtype=np.uint8)
    lo, hi = np.nanpercentile(arr[finite], [pmin, pmax])
    scaled = np.clip((arr - lo) / max(hi - lo, 1e-12), 0, 1)
    return (scaled * 255).astype(np.uint8)


def write_png(path: str | Path, rgb: np.ndarray) -> None:
    """Write an RGB PNG using only the Python standard library."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(rgb, dtype=np.uint8)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError("write_png expects an RGB array with shape rows x cols x 3")

    height, width, _ = arr.shape
    raw = b"".join(b"\x00" + arr[row].tobytes() for row in range(height))

    def chunk(name: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + name
            + payload
            + struct.pack(">I", zlib.crc32(name + payload) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)
