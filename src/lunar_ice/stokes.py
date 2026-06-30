from __future__ import annotations

from pathlib import Path

import numpy as np


def load_complex_sli(sli_path: str | Path) -> np.ndarray:
    """Load a SLI GeoTIFF as complex64 array.

    SLI files have 2 bands: Band 1 = Real, Band 2 = Imaginary.
    Returns complex64 array of shape (rows, cols).
    """
    import rasterio

    with rasterio.open(sli_path) as src:
        real = src.read(1).astype(np.float32)
        imag = src.read(2).astype(np.float32)
    return (real + 1j * imag).astype(np.complex64)


def load_complex_sli_chunked(sli_path: str | Path, chunk_rows: int = 10000) -> np.ndarray:
    """Load SLI in chunks to reduce peak memory usage.

    For large SLI files (>500MB), reads row chunks and computes
    Stokes parameters incrementally. Returns complex64 array.
    """
    import rasterio

    with rasterio.open(sli_path) as src:
        total_rows = src.height
        total_cols = src.width
        
        # If small enough, load directly
        if total_rows * total_cols * 8 < 500e6:  # <500MB
            real = src.read(1).astype(np.float32)
            imag = src.read(2).astype(np.float32)
            return (real + 1j * imag).astype(np.complex64)
        
        # Large file: read in chunks
        result = np.empty((total_rows, total_cols), dtype=np.complex64)
        for start in range(0, total_rows, chunk_rows):
            end = min(start + chunk_rows, total_rows)
            real = src.read(1, window=((start, end), (0, total_cols))).astype(np.float32)
            imag = src.read(2, window=((start, end), (0, total_cols))).astype(np.float32)
            result[start:end] = (real + 1j * imag).astype(np.complex64)
            del real, imag
            
    return result


def compute_stokes_from_smatrix(
    s_hh: np.ndarray,
    s_hv: np.ndarray,
    s_vh: np.ndarray,
    s_vv: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute Stokes parameters from the 2x2 scattering matrix.

    For LCP transmitted wave (circular polarization synthesis):

        E_h = (S_HH + i * S_HV) / sqrt(2)
        E_v = (S_VH + i * S_VV) / sqrt(2)

        S1 = |E_h|^2 + |E_v|^2       (total intensity)
        S2 = |E_h|^2 - |E_v|^2       (linear pol difference)
        S3 = 2 * Re(E_h * E_v*)       (45° linear component)
        S4 = 2 * Im(E_h * E_v*)       (circular component)

    Parameters
    ----------
    s_hh, s_hv, s_vh, s_vv : complex scattering matrix components

    Returns
    -------
    s1, s2, s3, s4 : Stokes parameters (same shape as input)
    """
    e_h = (s_hh + 1j * s_hv) / np.sqrt(2.0)
    e_v = (s_vh + 1j * s_vv) / np.sqrt(2.0)

    s1 = np.abs(e_h) ** 2 + np.abs(e_v) ** 2
    s2 = np.abs(e_h) ** 2 - np.abs(e_v) ** 2
    s3 = 2.0 * np.real(e_h * np.conj(e_v))
    s4 = 2.0 * np.imag(e_h * np.conj(e_v))

    return s1, s2, s3, s4


def multi_look(arr: np.ndarray, window: int = 5) -> np.ndarray:
    """Apply boxcar multi-looking (spatial averaging) to reduce speckle.

    Parameters
    ----------
    arr : 2D array to smooth
    window : averaging window size (odd integer)

    Returns
    -------
    smoothed : array of same shape, edge-padded
    """
    from scipy.ndimage import uniform_filter
    return uniform_filter(arr.astype(np.float64), size=window, mode="nearest")


def compute_true_cpr_dop(
    s_hh: np.ndarray,
    s_hv: np.ndarray,
    s_vh: np.ndarray,
    s_vv: np.ndarray,
    ml_window: int = 5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute TRUE CPR and DOP from complex S-matrix with multi-looking.

    Pipeline:
        1. Compute Stokes parameters S1-S4
        2. Apply multi-looking (5x5 boxcar average) to all Stokes
        3. Compute DOP = sqrt(<S2>^2 + <S3>^2 + <S4>^2) / <S1>
        4. Compute CPR = (<S1> - <S4>) / (<S1> + <S4>)

    Parameters
    ----------
    s_hh, s_hv, s_vh, s_vv : complex scattering matrix (rows x cols)
    ml_window : multi-looking window size (default 5)

    Returns
    -------
    cpr : Circular Polarization Ratio
    dop : Degree of Polarization
    s1, s2, s3, s4 : Averaged Stokes parameters
    """
    # Step 1: Compute raw Stokes parameters
    s1, s2, s3, s4 = compute_stokes_from_smatrix(s_hh, s_hv, s_vh, s_vv)

    # Step 2: Multi-look (average over window to reduce speckle)
    s1_avg = multi_look(s1, ml_window)
    s2_avg = multi_look(s2, ml_window)
    s3_avg = multi_look(s3, ml_window)
    s4_avg = multi_look(s4, ml_window)

    # Free intermediate arrays
    del s1, s2, s3, s4

    # Step 3: Compute DOP
    eps = 1e-10
    dop = np.sqrt(s2_avg ** 2 + s3_avg ** 2 + s4_avg ** 2) / (s1_avg + eps)

    # Step 4: Compute CPR
    cpr = (s1_avg - s4_avg) / (s1_avg + s4_avg + eps)

    # Clamp to physical range
    dop = np.clip(dop, 0.0, 1.0)
    cpr = np.clip(cpr, 0.0, 2.0)

    return cpr, dop, s1_avg, s2_avg, s3_avg, s4_avg


def compute_true_cpr_dop_chunked(
    sli_paths: dict[str, str | Path],
    target_shape: tuple[int, int],
    ml_window: int = 5,
    chunk_rows: int = 10000,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Memory-efficient CPR/DOP computation for large SLI files.

    Reads SLI files in chunks, computes Stokes parameters incrementally,
    applies multi-looking per chunk, then resamples to target grid.

    Parameters
    ----------
    sli_paths : dict with keys 'hh', 'hv', 'vh', 'vv' → file paths
    target_shape : (rows, cols) of output SRI grid
    ml_window : multi-looking window size
    chunk_rows : rows to process at a time

    Returns
    -------
    cpr, dop, s1, s4 : resampled to target_shape
    """
    import rasterio

    # Get SLI dimensions from first file
    with rasterio.open(str(sli_paths['hh'])) as src:
        sli_rows = src.height
        sli_cols = src.width

    print("    SLI dimensions: %d x %d" % (sli_rows, sli_cols))

    # Compute multi-looked dimensions
    ml_rows = (sli_rows // ml_window) * ml_window
    ml_cols = (sli_cols // ml_window) * ml_window
    out_rows = ml_rows // ml_window
    out_cols = ml_cols // ml_window

    # Allocate output Stokes arrays (multi-looked resolution)
    s1_ml = np.zeros((out_rows, out_cols), dtype=np.float64)
    s2_ml = np.zeros((out_rows, out_cols), dtype=np.float64)
    s3_ml = np.zeros((out_rows, out_cols), dtype=np.float64)
    s4_ml = np.zeros((out_rows, out_cols), dtype=np.float64)

    # Process in chunks
    n_chunks = (sli_rows + chunk_rows - 1) // chunk_rows
    files = {k: rasterio.open(str(v)) for k, v in sli_paths.items()}

    for ci in range(n_chunks):
        start = ci * chunk_rows
        end = min(start + chunk_rows, sli_rows)
        # Ensure chunk end aligns with multi-looking window
        end = (end // ml_window) * ml_window
        if end <= start:
            continue

        print("    Processing chunk %d/%d (rows %d-%d)..." % (ci+1, n_chunks, start, end))

        # Read chunk from all 4 files
        s_hh = (files['hh'].read(1, window=((start, end), (0, sli_cols))).astype(np.float32)
                 + 1j * files['hh'].read(2, window=((start, end), (0, sli_cols))).astype(np.float32))
        s_hv = (files['hv'].read(1, window=((start, end), (0, sli_cols))).astype(np.float32)
                 + 1j * files['hv'].read(2, window=((start, end), (0, sli_cols))).astype(np.float32))
        s_vh = (files['vh'].read(1, window=((start, end), (0, sli_cols))).astype(np.float32)
                 + 1j * files['vh'].read(2, window=((start, end), (0, sli_cols))).astype(np.float32))
        s_vv = (files['vv'].read(1, window=((start, end), (0, sli_cols))).astype(np.float32)
                 + 1j * files['vv'].read(2, window=((start, end), (0, sli_cols))).astype(np.float32))

        # Compute Stokes for this chunk
        s1_chunk, s2_chunk, s3_chunk, s4_chunk = compute_stokes_from_smatrix(s_hh, s_hv, s_vh, s_vv)
        del s_hh, s_hv, s_vh, s_vv

        # Multi-look this chunk
        chunk_h = end - start
        ml_h = chunk_h // ml_window
        ml_w = sli_cols // ml_window

        s1_chunk = s1_chunk[:ml_h*ml_window, :ml_w*ml_window].reshape(ml_h, ml_window, ml_w, ml_window).mean(axis=(1,3))
        s2_chunk = s2_chunk[:ml_h*ml_window, :ml_w*ml_window].reshape(ml_h, ml_window, ml_w, ml_window).mean(axis=(1,3))
        s3_chunk = s3_chunk[:ml_h*ml_window, :ml_w*ml_window].reshape(ml_h, ml_window, ml_w, ml_window).mean(axis=(1,3))
        s4_chunk = s4_chunk[:ml_h*ml_window, :ml_w*ml_window].reshape(ml_h, ml_window, ml_w, ml_window).mean(axis=(1,3))

        # Place in output arrays
        out_start = start // ml_window
        out_end = out_start + ml_h
        s1_ml[out_start:out_end] = s1_chunk
        s2_ml[out_start:out_end] = s2_chunk
        s3_ml[out_start:out_end] = s3_chunk
        s4_ml[out_start:out_end] = s4_chunk

        del s1_chunk, s2_chunk, s3_chunk, s4_chunk

    for f in files.values():
        f.close()

    # Compute CPR and DOP from multi-looked Stokes
    eps = 1e-10
    dop = np.sqrt(s2_ml**2 + s3_ml**2 + s4_ml**2) / (s1_ml + eps)
    cpr = (s1_ml - s4_ml) / (s1_ml + s4_ml + eps)
    dop = np.clip(dop, 0.0, 1.0)
    cpr = np.clip(cpr, 0.0, 2.0)

    # Resample to target grid
    from scipy.ndimage import zoom
    zoom_y = target_shape[0] / s1_ml.shape[0]
    zoom_x = target_shape[1] / s1_ml.shape[1]

    cpr_full = zoom(cpr, (zoom_y, zoom_x), order=1)[:target_shape[0], :target_shape[1]]
    dop_full = zoom(dop, (zoom_y, zoom_x), order=1)[:target_shape[0], :target_shape[1]]
    s1_full = zoom(s1_ml, (zoom_y, zoom_x), order=1)[:target_shape[0], :target_shape[1]]
    s4_full = zoom(s4_ml, (zoom_y, zoom_x), order=1)[:target_shape[0], :target_shape[1]]

    return cpr_full, dop_full, s1_full, s4_full


def sli_to_sri_grid(
    arr_sli: np.ndarray,
    sri_shape: tuple[int, int],
) -> np.ndarray:
    """Resample SLI-resolution array to SRI grid.

    SLI: 247,624 x 244 (single-look, full azimuth)
    SRI: 3,482 x 4,317  (multi-looked, ground-projected)

    The azimuth ML factor = 247624 / 3482 ≈ 71.1
    The range ML factor  = 4317 / 244 ≈ 17.7

    Uses scipy.zoom for resampling.
    """
    from scipy.ndimage import zoom

    zoom_y = sri_shape[0] / arr_sli.shape[0]
    zoom_x = sri_shape[1] / arr_sli.shape[1]

    resampled = zoom(arr_sli, (zoom_y, zoom_x), order=1)
    return resampled[:sri_shape[0], :sri_shape[1]]
