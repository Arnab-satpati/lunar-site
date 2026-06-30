"""
Download and prepare Moon south pole base map imagery.
Uses LROC WAC mosaic from USGS and generates tile pyramids.
"""
import os
import sys
import json
from pathlib import Path
import urllib.request
import urllib.error

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_STATIC = Path(__file__).resolve().parent / "frontend" / "public" / "lunar"
TILES_DIR = WEB_STATIC / "tiles"

# Lunar south pole extent
SOUTH_POLE_BOUNDS = {
    "north": -80.0,
    "south": -90.0,
    "west": -180.0,
    "east": 180.0,
}

# Try multiple sources for lunar imagery
TILE_SOURCES = [
    # USGS LROC WAC global mosaic tiles (publicly available)
    {
        "name": "LROC WAC",
        "url_template": "https://trek.nasa.gov/tiles/Moon/pds/LOLA_LDEM_WAC/{z}/{x}/{y}.png",
        "min_zoom": 3,
        "max_zoom": 8,
    },
    # Moon Trek WAC tiles
    {
        "name": "Moon Trek WAC",
        "url_template": "https://moonmap.nasa.gov/tiles/{z}/{x}/{y}.png",
        "min_zoom": 3,
        "max_zoom": 7,
    },
]

def try_download_tile(url, path):
    """Try to download a single tile."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LunarIceDetection/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read()
            if len(data) > 100:  # Valid image
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "wb") as f:
                    f.write(data)
                return True
    except Exception:
        pass
    return False


def generate_moon_base_map():
    """Generate a realistic Moon south pole base map using numpy/PIL."""
    try:
        import numpy as np
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        print("ERROR: numpy and Pillow required. Run: pip install numpy Pillow")
        return False
    
    print("Generating Moon south pole base map from scratch...")
    
    # High resolution base map
    W, H = 4096, 4096
    img = np.zeros((H, W, 3), dtype=np.float64)
    
    # Create polar stereographic-like projection
    cx, cy = W // 2, H // 2
    Y, X = np.mgrid[0:H, 0:W]
    
    # Distance from center (south pole)
    r = np.sqrt((X - cx)**2 + (Y - cy)**2) / (W // 2)
    theta = np.arctan2(X - cx, -(Y - cy))
    
    # Latitude: -90 at center, -80 at edge
    lat = -90.0 + r * 10.0
    # Longitude: 0-360 around the pole
    lon = np.degrees(theta)
    
    # Base terrain (grey with altitude variation)
    # Simulate craters
    np.random.seed(42)
    
    # Large-scale terrain
    terrain = np.zeros((H, W), dtype=np.float64)
    
    # Add multiple scales of noise for terrain
    for scale in [100, 50, 25, 12, 6]:
        noise = np.random.randn(H // scale + 2, W // scale + 2).astype(np.float64)
        # Upscale
        from scipy.ndimage import zoom as scipy_zoom
        factor_h = H / noise.shape[0]
        factor_w = W / noise.shape[1]
        noise_up = scipy_zoom(noise, (factor_h, factor_w), order=1)
        terrain += noise_up * (scale / 100.0) * 0.3
    
    # Add craters
    crater_centers = []
    for _ in range(80):
        cx_c = np.random.randint(200, W - 200)
        cy_c = np.random.randint(200, H - 200)
        radius = np.random.randint(20, 200)
        depth = np.random.uniform(0.05, 0.2)
        
        Yc, Xc = np.ogrid[0:H, 0:W]
        dist = np.sqrt((Xc - cx_c)**2 + (Yc - cy_c)**2)
        
        # Crater bowl
        crater = np.where(dist < radius, 
                         -depth * (1 - (dist / radius)**2),
                         0)
        # Crater rim
        rim = np.where((dist >= radius) & (dist < radius * 1.3),
                      depth * 0.3 * (1 - (dist - radius) / (radius * 0.3)),
                      0)
        
        terrain += crater + rim
        crater_centers.append((cx_c, cy_c, radius))
    
    # Convert terrain to brightness
    terrain_norm = (terrain - terrain.min()) / (terrain.max() - terrain.min() + 1e-10)
    
    # Apply lighting from a specific angle (simulating sun illumination)
    light_angle = np.radians(45)
    # Create gradient for directional lighting
    light_grad = np.cos(X / W * np.pi * 2 - light_angle) * 0.3
    terrain_lit = terrain_norm * 0.7 + light_grad * 0.3
    
    # Shade based on local slope (simulate shadows)
    grad_y, grad_x = np.gradient(terrain, 2.0)
    slope = np.sqrt(grad_x**2 + grad_y**2)
    shadow = np.clip(1.0 - slope * 5, 0.2, 1.0)
    
    # Final brightness
    brightness = np.clip(terrain_lit * shadow, 0.05, 0.85)
    
    # Apply to RGB (lunar grey)
    img[:, :, 0] = brightness * 0.85
    img[:, :, 1] = brightness * 0.83
    img[:, :, 2] = brightness * 0.80
    
    # Darken near pole (permanently shadowed regions)
    psr_mask = r < 0.15  # ~1.5 degrees from pole
    psr_dark = np.clip(r / 0.15, 0.1, 1.0)
    img[psr_mask] *= psr_dark[psr_mask, np.newaxis]
    
    # Clip and convert
    img = np.clip(img * 255, 0, 255).astype(np.uint8)
    
    # Save full resolution base map
    WEB_STATIC.mkdir(parents=True, exist_ok=True)
    pil_img = Image.fromarray(img)
    pil_img.save(WEB_STATIC / "south_pole_base.png", optimize=True)
    print(f"  Saved full base map: {WEB_STATIC / 'south_pole_base.png'}")
    
    # Generate tile pyramid for OpenLayers
    generate_tile_pyramid(pil_img)
    
    return True


def generate_tile_pyramid(base_img):
    """Generate tile pyramid from base image for slippy map."""
    TILES_DIR.mkdir(parents=True, exist_ok=True)
    
    W, H = base_img.size
    
    for zoom in range(3, 9):
        tiles_at_zoom = 2 ** zoom
        tile_size = 256
        
        # Scale image for this zoom level
        target_w = tiles_at_zoom * tile_size
        scale = target_w / W
        scaled = base_img.resize((target_w, int(H * scale)), Image.LANCZOS)
        
        zoom_dir = TILES_DIR / str(zoom)
        zoom_dir.mkdir(exist_ok=True)
        
        for y in range(tiles_at_zoom):
            for x in range(tiles_at_zoom):
                left = x * tile_size
                top = y * tile_size
                right = left + tile_size
                bottom = top + tile_size
                
                tile = scaled.crop((left, top, right, bottom))
                tile.save(zoom_dir / f"{x}_{y}.png", optimize=True)
        
        print(f"  Generated zoom {zoom}: {tiles_at_zoom}x{tiles_at_zoom} tiles")


def create_osm_compat_config():
    """Create tile config for OpenLayers."""
    config = {
        "url": "/lunar/tiles/{z}/{x}_{y}.png",
        "minZoom": 3,
        "maxZoom": 8,
        "projection": "EPSG:4326",
        "extent": [-180, -90, 180, -10],
        "tileGrid": {
            "extent": [-180, -90, 180, -10],
            "resolutions": [0.703125, 0.3515625, 0.17578125, 0.087890625, 0.0439453125, 0.02197265625],
            "origin": [-180, -10]
        }
    }
    
    config_path = WEB_STATIC / "tile_config.json"
    with open(config_path, "w") as f:
        json.dump(config, f, indent=2)
    print(f"  Saved tile config: {config_path}")


if __name__ == "__main__":
    # Try to download real tiles first
    print("Attempting to download lunar tiles from USGS...")
    downloaded = False
    
    for source in TILE_SOURCES:
        print(f"\nTrying {source['name']}...")
        test_url = source["url_template"].format(z=4, x=8, y=5)
        test_path = TILES_DIR / "test.png"
        test_path.parent.mkdir(parents=True, exist_ok=True)
        
        if try_download_tile(test_url, test_path):
            print(f"  SUCCESS - downloading tile pyramid...")
            downloaded = True
            
            # Download all tiles
            for zoom in range(source["min_zoom"], source["max_zoom"] + 1):
                tiles_per_side = 2 ** zoom
                zoom_dir = TILES_DIR / str(zoom)
                zoom_dir.mkdir(exist_ok=True)
                
                count = 0
                for y in range(tiles_per_side):
                    for x in range(tiles_per_side):
                        tile_url = source["url_template"].format(z=zoom, x=x, y=y)
                        tile_path = zoom_dir / f"{x}_{y}.png"
                        if not tile_path.exists():
                            if try_download_tile(tile_url, tile_path):
                                count += 1
                
                print(f"  Zoom {zoom}: downloaded {count} tiles")
            
            break
        else:
            print(f"  FAILED")
    
    if not downloaded:
        print("\nCould not download tiles. Generating local base map...")
        generate_moon_base_map()
    
    print("\nDone!")
