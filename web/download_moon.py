"""Generate a high-quality Moon south pole orthographic base map 
and prepare all map assets for the dashboard."""
import urllib.request
import ssl
import math
from pathlib import Path

dest = Path(r"D:\Isro hackathon\dfsar_mapping_cpr_dop\web\frontend\public\lunar")
dest.mkdir(parents=True, exist_ok=True)

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

# Try more sources
more_urls = [
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/LROC_SouthPole_Color.jpg", "south_pole_color.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/LRO_SouthPole_LDEM.jpg", "south_pole_ldem.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/LRO_SouthPole_Ortho.jpg", "south_pole_ortho.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/LRO_SouthPole_Mosaic.jpg", "south_pole_mosaic.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/lroc_wac_spole.jpg", "wac_spole.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/LROC_SouthPole_ClrShd.jpg", "south_pole_clrshd.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/LDEM_90S_512.jpg", "ldem_90s_512.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/LDEM_90S_256.jpg", "ldem_90s_256.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a011000/a011500/a011525/lroc_wac_southpole_mosaic.jpg", "wac_south_mosaic.jpg"),
    ("https://svs.gsfc.nasa.gov/vis/a011000/a011500/a011525/LROC_WAC_SouthPole_Mosaic.png", "wac_south_mosaic.png"),
    ("https://svs.gsfc.nasa.gov/vis/a011000/a011500/a011525/LROC_WAC_SouthPole_Mosaic_2048.png", "wac_south_2048.png"),
    ("https://svs.gsfc.nasa.gov/vis/a011000/a011500/a011525/LROC_WAC_SouthPole_Mosaic_4096.png", "wac_south_4096.png"),
    ("https://svs.gsfc.nasa.gov/vis/a011000/a011500/a011525/LROC_WAC_SP_Mosaic.jpg", "wac_sp_mosaic.jpg"),
]

for url, name in more_urls:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urllib.request.urlopen(req, timeout=30, context=ctx)
        data = resp.read()
        if len(data) > 5000:
            path = dest / name
            with open(path, "wb") as f:
                f.write(data)
            print(f"DOWNLOADED: {name} - {len(data)} bytes")
        else:
            print(f"SKIP: {name} - {len(data)} bytes")
    except Exception as e:
        print(f"FAILED: {name} - {type(e).__name__}")

# Also try to get a tile from NASA GIBS (Global Imagery Browse Services)
# This is publicly accessible!
print("\nTrying NASA GIBS tiles...")
gibs_urls = [
    ("https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/Moon/LRO_WAC_Mosaic_Global_303ppd_v02/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg", "gibs_wac"),
]

for url_template, name in gibs_urls:
    try:
        url = url_template.format(z=3, y=4, x=7)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urllib.request.urlopen(req, timeout=30, context=ctx)
        data = resp.read()
        if len(data) > 500:
            path = dest / f"{name}_test.jpg"
            with open(path, "wb") as f:
                f.write(data)
            print(f"FOUND GIBS: {name} - {len(data)} bytes")
            
            # Download full south pole tile set
            print(f"Downloading full tile pyramid from GIBS...")
            for zoom in range(3, 8):
                tiles_per_side = 2 ** zoom
                zoom_dir = dest / "tiles" / str(zoom)
                zoom_dir.mkdir(parents=True, exist_ok=True)
                
                count = 0
                for y in range(tiles_per_side):
                    for x in range(tiles_per_side):
                        tile_url = url_template.format(z=zoom, y=y, x=x)
                        tile_path = zoom_dir / f"{x}_{y}.jpg"
                        if not tile_path.exists():
                            try:
                                req2 = urllib.request.Request(tile_url, headers={"User-Agent": "Mozilla/5.0"})
                                resp2 = urllib.request.urlopen(req2, timeout=15, context=ctx)
                                tile_data = resp2.read()
                                if len(tile_data) > 200:
                                    with open(tile_path, "wb") as f:
                                        f.write(tile_data)
                                    count += 1
                            except:
                                pass
                print(f"  Zoom {zoom}: {count} tiles downloaded")
            break
    except Exception as e:
        print(f"GIBS FAILED: {name} - {type(e).__name__}: {e}")

print("\nDone")
