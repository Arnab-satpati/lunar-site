"""
Convert NPY rasters to web-friendly PNGs with proper color mapping.
Run this once after pipeline generates outputs, or re-run to update.
"""
import os
import sys
import numpy as np
from pathlib import Path
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

def normalize(arr, clip_min=None, clip_max=None):
    a = arr.copy().astype(np.float32)
    if clip_min is not None:
        a = np.clip(a, clip_min, None)
    if clip_max is not None:
        a = np.clip(a, None, clip_max)
    mn, mx = np.nanmin(a), np.nanmax(a)
    if mx - mn < 1e-10:
        return np.zeros_like(a, dtype=np.uint8)
    return ((a - mn) / (mx - mn) * 255).astype(np.uint8)

def apply_colormap(gray, cmap_name):
    """Apply a colormap to a grayscale uint8 array, returns RGB uint8."""
    h, w = gray.shape
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    
    if cmap_name == "cpr":
        # Blue (low) -> Cyan -> Green -> Yellow -> Red (high)
        for i in range(256):
            t = i / 255.0
            if t < 0.25:
                s = t / 0.25
                r, g, b = 0, int(128*s), int(255 - 127*s)
            elif t < 0.5:
                s = (t - 0.25) / 0.25
                r, g, b = 0, int(128 + 127*s), int(255*s)
            elif t < 0.75:
                s = (t - 0.5) / 0.25
                r, g, b = int(255*s), 255, 0
            else:
                s = (t - 0.75) / 0.25
                r, g, b = 255, int(255*(1-s)), 0
            rgb[gray == i] = [r, g, b]
    elif cmap_name == "dop":
        # Hot colormap: Black -> Red -> Yellow -> White
        for i in range(256):
            t = i / 255.0
            if t < 0.33:
                s = t / 0.33
                r, g, b = int(255*s), 0, 0
            elif t < 0.66:
                s = (t - 0.33) / 0.33
                r, g, b = 255, int(255*s), 0
            else:
                s = (t - 0.66) / 0.34
                r, g, b = 255, 255, int(255*s)
            rgb[gray == i] = [r, g, b]
    elif cmap_name == "ice":
        # Ice probability: Dark blue -> Blue -> Cyan -> Yellow -> Red
        for i in range(256):
            t = i / 255.0
            if t < 0.2:
                r, g, b = 0, 0, int(100 + 155*t/0.2)
            elif t < 0.4:
                s = (t - 0.2) / 0.2
                r, g, b = 0, int(200*s), 255
            elif t < 0.6:
                s = (t - 0.4) / 0.2
                r, g, b = int(255*s), 255, int(255*(1-s))
            elif t < 0.8:
                s = (t - 0.6) / 0.2
                r, g, b = 255, int(255*(1-s)), 0
            else:
                s = (t - 0.8) / 0.2
                r, g, b = 255, int(50*(1-s)), 0
            rgb[gray == i] = [r, g, b]
    elif cmap_name == "terrain":
        # Terrain: dark brown -> brown -> green -> light green -> white
        for i in range(256):
            t = i / 255.0
            if t < 0.25:
                s = t / 0.25
                r, g, b = int(80+60*s), int(40+30*s), int(20+10*s)
            elif t < 0.5:
                s = (t - 0.25) / 0.25
                r, g, b = int(140-40*s), int(70+100*s), int(30+20*s)
            elif t < 0.75:
                s = (t - 0.5) / 0.25
                r, g, b = int(100+100*s), int(170+60*s), int(50+100*s)
            else:
                s = (t - 0.75) / 0.25
                r, g, b = int(200+55*s), int(230+25*s), int(150+105*s)
            rgb[gray == i] = [r, g, b]
    elif cmap_name == "binary_ice":
        # Binary ice mask: Gray (no ice) -> Blue (ice)
        for i in range(256):
            t = i / 255.0
            if t < 0.5:
                r, g, b = 60, 60, 60
            else:
                r, g, b = 30, 120, 255
            rgb[gray == i] = [r, g, b]
    else:
        # Grayscale
        rgb[:, :, 0] = gray
        rgb[:, :, 1] = gray
        rgb[:, :, 2] = gray
    
    return rgb

def process_orbit(orbit_dir):
    """Process one orbit output directory."""
    orbit_name = orbit_dir.name
    web_dir = orbit_dir / "web"
    web_dir.mkdir(exist_ok=True)
    
    print(f"\nProcessing {orbit_name}...")
    
    # 1. CPR grayscale -> colorized
    cpr_path = orbit_dir / "cpr.npy"
    if cpr_path.exists():
        print(f"  Converting cpr.npy ({cpr_path.stat().st_size / 1e6:.1f} MB)...")
        cpr = np.load(cpr_path)
        gray = normalize(cpr, 0, 2.0)
        rgb = apply_colormap(gray, "cpr")
        img = Image.fromarray(rgb)
        img.save(web_dir / "cpr_color.png", optimize=True)
        print(f"    -> cpr_color.png saved")
    
    # 2. DOP grayscale -> colorized
    dop_path = orbit_dir / "dop.npy"
    if dop_path.exists():
        print(f"  Converting dop.npy ({dop_path.stat().st_size / 1e6:.1f} MB)...")
        dop = np.load(dop_path)
        gray = normalize(dop, 0, 1.0)
        rgb = apply_colormap(gray, "dop")
        img = Image.fromarray(rgb)
        img.save(web_dir / "dop_color.png", optimize=True)
        print(f"    -> dop_color.png saved")
    
    # 3. Ice score -> heatmap
    score_path = orbit_dir / "ice_score.npy"
    if score_path.exists():
        print(f"  Converting ice_score.npy ({score_path.stat().st_size / 1e6:.1f} MB)...")
        score = np.load(score_path)
        gray = normalize(score, 0, 1.0)
        rgb = apply_colormap(gray, "ice")
        img = Image.fromarray(rgb)
        img.save(web_dir / "ice_heatmap.png", optimize=True)
        print(f"    -> ice_heatmap.png saved")
    
    # 4. Ice mask -> binary
    mask_path = orbit_dir / "ice_mask.npy"
    if mask_path.exists():
        print(f"  Converting ice_mask.npy ({mask_path.stat().st_size / 1e6:.1f} MB)...")
        mask = np.load(mask_path)
        gray = (mask.astype(np.uint8)) * 255
        rgb = apply_colormap(gray, "binary_ice")
        img = Image.fromarray(rgb)
        img.save(web_dir / "ice_mask_web.png", optimize=True)
        print(f"    -> ice_mask_web.png saved")
    
    # 5. Generate downsampled versions for map overlay
    for npy_name, cmap in [("cpr", "cpr"), ("dop", "dop"), ("ice_score", "ice")]:
        npy_path = orbit_dir / f"{npy_name}.npy"
        if npy_path.exists():
            arr = np.load(npy_path)
            # Downsample by 4x
            ds = arr[::4, ::4]
            gray = normalize(ds, 0, 2.0 if cmap == "cpr" else 1.0)
            rgb = apply_colormap(gray, cmap)
            img = Image.fromarray(rgb)
            img.save(web_dir / f"{npy_name}_overlay.png", optimize=True)
            print(f"    -> {npy_name}_overlay.png (downsampled) saved")
    
    # 6. Copy existing PNGs to web dir for easy serving
    for png in orbit_dir.glob("*.png"):
        dest = web_dir / png.name
        if not dest.exists():
            import shutil
            shutil.copy2(png, dest)
            print(f"    -> Copied {png.name}")

def main():
    if not OUTPUTS_DIR.exists():
        print(f"Outputs directory not found: {OUTPUTS_DIR}")
        sys.exit(1)
    
    orbit_dirs = sorted([d for d in OUTPUTS_DIR.iterdir() 
                         if d.is_dir() and d.name.startswith("orbit_")])
    
    if not orbit_dirs:
        print("No orbit output directories found.")
        sys.exit(1)
    
    print(f"Found {len(orbit_dirs)} orbit(s): {[d.name for d in orbit_dirs]}")
    
    for orbit_dir in orbit_dirs:
        process_orbit(orbit_dir)
    
    print("\nDone! Web-ready images generated in outputs/*/web/")

if __name__ == "__main__":
    main()
