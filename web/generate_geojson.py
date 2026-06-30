"""Convert CSV outputs to GeoJSON for map overlay."""
import csv
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
WEB_DIR = Path(__file__).resolve().parent / "frontend" / "public" / "lunar"

def csv_to_geojson(csv_path, output_name):
    """Convert ice_locations.csv to GeoJSON points."""
    features = []
    with open(csv_path, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            lat = float(row["latitude"])
            lon = float(row["longitude"])
            cpr = float(row["cpr"])
            dop = float(row["dop"])
            
            # Determine ice class
            if cpr > 1.0 and dop < 0.13:
                ice_class = "high"
            elif cpr > 0.8:
                ice_class = "moderate"
            else:
                ice_class = "low"
            
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "cpr": round(cpr, 4),
                    "dop": round(dop, 4),
                    "ice_class": ice_class,
                    "lat": round(lat, 4),
                    "lon": round(lon, 4),
                }
            })
    
    geojson = {"type": "FeatureCollection", "features": features}
    out_path = WEB_DIR / output_name
    with open(out_path, "w") as f:
        json.dump(geojson, f)
    print(f"  {output_name}: {len(features)} points")
    return geojson


def hotspots_to_geojson(csv_path, output_name):
    """Convert hotspots.csv to GeoJSON."""
    features = []
    with open(csv_path, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            features.append({
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(row["center_longitude"]), float(row["center_latitude"])]
                },
                "properties": {
                    "site_id": int(row["site_id"]),
                    "ice_pixels": int(row["ice_pixels"]),
                    "density": float(row["density_per_km2"]),
                    "mean_cpr": float(row["mean_cpr"]),
                    "mean_dop": float(row["mean_dop"]),
                }
            })
    
    geojson = {"type": "FeatureCollection", "features": features}
    out_path = WEB_DIR / output_name
    with open(out_path, "w") as f:
        json.dump(geojson, f)
    print(f"  {output_name}: {len(features)} sites")
    return geojson


def scored_sites_to_geojson(report_path, output_name):
    """Parse report and extract scored landing sites."""
    import re
    text = report_path.read_text()
    
    features = []
    blocks = re.findall(
        r"#(\d+)\s+Site (\d+)\s+Score:\s*([\d.]+)(.*?)(?=#\d+|ICE VOLUME)",
        text, re.DOTALL
    )
    
    for rank, site_id, score, block in blocks:
        lat_m = re.search(r"Lander lat/lon:\s*([-\d.]+)", block)
        lon_m = re.search(r"Lander lat/lon:\s*[-\d.]+\s*deg lat,\s*([+\-.\d]+)", block)
        drill_lat_m = re.search(r"Drill lat/lon:\s*([-\d.]+)", block)
        drill_lon_m = re.search(r"Drill lat/lon:\s*[-\d.]+\s*deg lat,\s*([+\-.\d]+)", block)
        traverse_m = re.search(r"Traverse distance:\s*([\d,]+)", block)
        dsc_dist = re.search(r"DSC distance:\s*([\d,]+)", block)
        
        if lat_m and lon_m:
            lat = float(lat_m.group(1))
            lon = float(lon_m.group(1))
            
            # Lander point
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "type": "lander",
                    "rank": int(rank),
                    "site_id": int(site_id),
                    "score": float(score),
                    "traverse_m": int(traverse_m.group(1).replace(",", "")) if traverse_m else 0,
                    "dsc_distance": int(dsc_dist.group(1).replace(",", "")) if dsc_dist else 0,
                }
            })
            
            # Drill site point
            if drill_lat_m and drill_lon_m:
                dlat = float(drill_lat_m.group(1))
                dlon = float(drill_lon_m.group(1))
                features.append({
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [dlon, dlat]},
                    "properties": {
                        "type": "drill_site",
                        "rank": int(rank),
                        "site_id": int(site_id),
                    }
                })
                
                # Traverse line from lander to drill
                features.append({
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[lon, lat], [dlon, dlat]]
                    },
                    "properties": {
                        "type": "traverse",
                        "rank": int(rank),
                        "site_id": int(site_id),
                        "distance_m": int(traverse_m.group(1).replace(",", "")) if traverse_m else 0,
                    }
                })
    
    geojson = {"type": "FeatureCollection", "features": features}
    out_path = WEB_DIR / output_name
    with open(out_path, "w") as f:
        json.dump(geojson, f)
    print(f"  {output_name}: {len(features)} features")
    return geojson


if __name__ == "__main__":
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    
    for orbit_dir in sorted(OUTPUTS_DIR.iterdir()):
        if not orbit_dir.is_dir() or not orbit_dir.name.startswith("orbit_"):
            continue
        
        name = orbit_dir.name
        print(f"\n{name}:")
        
        ice_csv = orbit_dir / "ice_locations.csv"
        if ice_csv.exists():
            csv_to_geojson(ice_csv, f"{name}_ice_points.geojson")
        
        hotspots_csv = orbit_dir / "hotspots.csv"
        if hotspots_csv.exists():
            hotspots_to_geojson(hotspots_csv, f"{name}_hotspots.geojson")
        
        report_txt = orbit_dir / "report.txt"
        if report_txt.exists():
            scored_sites_to_geojson(report_txt, f"{name}_sites.geojson")
    
    print("\nDone!")
