from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import numpy as np

from .io import read_raster

SUPPORTED_SUFFIXES = {".tif", ".tiff", ".npy", ".img", ".jp2"}


def collect_files(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for item in inputs:
        path = Path(item)
        if path.is_dir():
            files.extend(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES)
        elif path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            files.append(path)
    return sorted(files)


def classify_product(path: Path) -> str | None:
    name = path.stem.lower()
    tokens = name.replace("-", "_").replace(".", "_")
    # Skip non-radar .tif files (keep SRI, CP, CPR, DOP, DEM products)
    if path.suffix.lower() == ".tif" and "_d_sri_" not in tokens and "_d_cp_" not in tokens and not any(k in tokens for k in ["cpr", "dop", "dem", "dtm"]):
        return None
    if "cpr" in tokens:
        return "cpr"
    if "dop" in tokens or "degree_of_polarization" in tokens:
        return "dop"
    if "_fp_hh_" in tokens or tokens.endswith("_hh"):
        return "hh"
    if "_fp_hv_" in tokens or tokens.endswith("_hv"):
        return "hv"
    if "_fp_vh_" in tokens or tokens.endswith("_vh"):
        return "vh"
    if "_fp_vv_" in tokens or tokens.endswith("_vv"):
        return "vv"
    if "_fp_xx_" in tokens and "_sri_in_" in tokens:
        return "incidence"
    if "_fp_xx_" in tokens and "_sri_ma_" in tokens:
        return "mask"
    # CP (circular polarization) products — same/opposite circular power
    if "_d_cp_" in tokens and "_sc_" in tokens:
        return "same_circular"
    if "_d_cp_" in tokens and "_oc_" in tokens:
        return "opposite_circular"
    if any(k in tokens for k in ["same_circular", "samepol", "same_sense", "sc_power", "_sc_"]):
        return "same_circular"
    if any(k in tokens for k in ["opposite_circular", "opp_circular", "oppol", "opposite_sense", "oc_power", "_oc_"]):
        return "opposite_circular"
    if tokens.endswith("_i") or "stokes_i" in tokens:
        return "stokes_i"
    if tokens.endswith("_q") or "stokes_q" in tokens:
        return "stokes_q"
    if tokens.endswith("_u") or "stokes_u" in tokens:
        return "stokes_u"
    if tokens.endswith("_v") or "stokes_v" in tokens:
        return "stokes_v"
    if "dem" in tokens or "dtm" in tokens or "ldem" in tokens:
        return "dem"
    if "slope" in tokens:
        return "slope"
    if "illum" in tokens or "solar" in tokens:
        return "illumination"
    if "hazard" in tokens or "boulder" in tokens or "rock" in tokens:
        return "hazard"
    if "psr" in tokens or "shadow" in tokens:
        return "psr"
    return None


def load_grouped_products(inputs: list[str]) -> tuple[dict[str, np.ndarray], dict[str, list[str]], list[str]]:
    grouped: dict[str, list[Path]] = defaultdict(list)
    ignored: list[str] = []
    for path in collect_files(inputs):
        kind = classify_product(path)
        if kind is None:
            ignored.append(str(path))
        else:
            grouped[kind].append(path)

    products: dict[str, np.ndarray] = {}
    sources: dict[str, list[str]] = {}
    for kind, paths in grouped.items():
        arrays = [read_raster(path).data for path in paths]
        shape = arrays[0].shape
        if any(arr.shape != shape for arr in arrays):
            raise ValueError(
                f"Multiple {kind} files have different shapes. Reproject/coregister them in QGIS/GDAL first: "
                + ", ".join(str(p) for p in paths)
            )
        products[kind] = np.nanmedian(np.stack(arrays, axis=0), axis=0)
        sources[kind] = [str(path) for path in paths]
    return products, sources, ignored
