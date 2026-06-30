"""Ultra-fast Moon basemap at 2048."""
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageEnhance
from scipy.ndimage import gaussian_filter

dest = Path(r"D:\Isro hackathon\dfsar_mapping_cpr_dop\web\frontend\public\lunar")
dest.mkdir(parents=True, exist_ok=True)

np.random.seed(42)
S = 2048
print(f"Generating {S}x{S}...")

Y, X = np.mgrid[0:S, 0:S].astype(np.float32)

# Terrain noise (simple)
terrain = np.random.randn(S, S).astype(np.float32) * 0.05
terrain = gaussian_filter(terrain, sigma=4)

# Craters
craters = [
    (1024,1024,120,0.35),(717,860,80,0.28),(1270,778,60,0.22),
    (922,1228,100,0.30),(574,1126,70,0.25),(1434,1064,75,0.27),
    (1126,1434,60,0.20),(778,614,50,0.18),(1474,614,45,0.17),
    (410,819,110,0.32),(1597,1331,90,0.29),(307,1331,65,0.23),
    (1679,922,55,0.20),(1024,410,50,0.19),(1024,1638,60,0.21),
]

for cx, cy, r, depth in craters:
    dist = np.sqrt((X - cx)**2 + (Y - cy)**2)
    terrain += np.where(dist < r, -depth * np.clip(1 - (dist/r)**1.5, 0, 1), 0)
    rim_o = r * 1.35
    terrain += np.where((dist >= r) & (dist < rim_o), depth * 0.25 * np.exp(-((dist-r)/(r*0.12))**2), 0)

# Small craters
for i in range(200):
    cx, cy = np.random.randint(30, S-30, 2)
    r = np.random.randint(3, 20)
    d = np.random.uniform(0.03, 0.08)
    dist = np.sqrt((X - cx)**2 + (Y - cy)**2)
    terrain += np.where(dist < r, -d * (1 - (dist/r)**1.5), 0)

# Lighting
ts = gaussian_filter(terrain, sigma=2)
gy, gx = np.gradient(ts, 2.0)
bright = np.zeros((S, S), dtype=np.float32)
for a in [120, 210, 330]:
    rad = math.radians(a)
    lx, ly = math.cos(rad), math.sin(rad)*0.5
    bright += np.clip((-gx*lx - gy*ly + 0.35) / np.sqrt(gx**2 + gy**2 + 1), 0, 1) * 0.35

# Polar mask
r_dist = np.sqrt((X - S//2)**2 + (Y - S//2)**2)
max_r = S * 0.48
disk = np.clip(1 - (r_dist - max_r*0.92)/(max_r*0.08), 0, 1)
final_b = bright * disk * np.clip(r_dist/(max_r*0.3), 0.15, 1.0)

img = np.stack([final_b*185, final_b*180, final_b*175], axis=-1)
img = np.clip(img, 0, 255).astype(np.uint8)
pil_img = Image.fromarray(img)
pil_img = ImageEnhance.Contrast(pil_img).enhance(1.4)

pil_img.save(dest / "south_pole_base.png", "PNG", optimize=True)
# Upscale to 4096 for quality
pil_img_4k = pil_img.resize((4096, 4096), Image.LANCZOS)
pil_img_4k.save(dest / "south_pole_base_4k.png", "PNG", optimize=True)
print(f"Saved! ({(dest / 'south_pole_base_4k.png').stat().st_size/1024/1024:.1f} MB)")
