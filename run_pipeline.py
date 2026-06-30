from __future__ import annotations

import sys
from pathlib import Path

# Add src/ to Python path so lunar_ice can be imported
sys.path.insert(0, str(Path(__file__).parent / "src"))

from lunar_ice.cli import main


def find_all_dfsar_dirs(base_dir: str) -> list[Path]:
    """Scan data/pradan_dfsar/ for all DFSAR directories containing SRI data."""
    dfsar_root = Path(base_dir) / "data" / "pradan_dfsar"
    if not dfsar_root.is_dir():
        return []
    
    dirs = []
    for d in sorted(dfsar_root.iterdir()):
        if not d.is_dir():
            continue
        # Check for calibrated data directory
        for sub in ["data/calibrated", "data"]:
            cal_dir = d / sub
            if cal_dir.is_dir():
                # Check for SRI TIF files
                for f in cal_dir.rglob("*sri*hh*.tif"):
                    dirs.append(d)
                    break
                if dirs and dirs[-1] == d:
                    break
    return dirs


def get_orbit_name(dfsar_path: Path) -> str:
    """Extract orbit name from DFSAR directory name."""
    name = dfsar_path.name
    # e.g., ch2_sar_ncxl_20200326t084516623_d_fp_d18
    # Extract date part: 20200326 or 20220417
    import re
    match = re.search(r'_(\d{8})t', name)
    if match:
        return "orbit_" + match.group(1)
    # Fallback: use first 8 digits found
    for part in name.split("_"):
        if len(part) >= 8 and part[:8].isdigit():
            return "orbit_" + part[:8]
    return "orbit_" + name[:20]


def run_single_dfsar(
    dfsar_path: Path,
    base_dir: str,
    orbit_name: str,
    target_dsc: str,
    use_sli: bool,
    mode_label: str,
) -> bool:
    """Run pipeline for a single DFSAR in one mode. Returns True if successful."""
    out_dir = f"outputs/{orbit_name}_{mode_label}"
    
    # Find data subdirectory
    data_dir = None
    for sub in ["data/calibrated", "data"]:
        cal = dfsar_path / sub
        if cal.is_dir():
            # Check for SRI files
            for f in cal.rglob("*sri*hh*.tif"):
                data_dir = cal
                break
        if data_dir:
            break
    
    if data_dir is None:
        print(f"  WARNING: No calibrated data found in {dfsar_path}")
        return False
    
    # Build argv
    argv = [
        "run_pipeline.py",
        "pipeline",
        "--dfsar", str(data_dir),
        "--out", out_dir,
        "--pixel-size-m", "25",
        "--dem", "data/lola",
        "--psr-dir", "data/psr",
        "--max-slope", "15",
        "--target-dsc", target_dsc,
    ]
    if use_sli:
        argv.append("--use-sli")
    
    sys.argv = argv
    try:
        main()
        return True
    except Exception as exc:
        print(f"  ERROR: {exc}")
        return False


def main_multi():
    """Auto-discover all DFSARs and run both modes for each."""
    base_dir = str(Path(__file__).parent)
    
    # Default target DSC
    target_dsc = "H1"
    use_sli_flag = False
    
    # Check for custom arguments
    if len(sys.argv) > 1:
        if sys.argv[1] == "--target-dsc" and len(sys.argv) > 2:
            target_dsc = sys.argv[2]
        if "--use-sli" in sys.argv:
            use_sli_flag = True
    
    # Find all DFSAR directories
    dfsar_dirs = find_all_dfsar_dirs(base_dir)
    
    if not dfsar_dirs:
        print("No DFSAR directories found in data/pradan_dfsar/")
        print("Running single mode with default settings...")
        sys.argv = [sys.argv[0], "pipeline", "--target-dsc", target_dsc]
        if use_sli_flag:
            sys.argv.append("--use-sli")
        main()
        return
    
    print("=" * 72)
    print("  CHANDRAYAAN-2 DFSAR MULTI-ORBIT PIPELINE")
    print("=" * 72)
    print(f"  Found {len(dfsar_dirs)} DFSAR orbit(s):")
    for d in dfsar_dirs:
        print(f"    - {get_orbit_name(d)} ({d.name})")
    print(f"  Target DSC: {target_dsc}")
    print(f"  Modes: Proxy + True Stokes (SLI)")
    print("=" * 72)
    print()
    
    results = []
    
    for dfsar_path in dfsar_dirs:
        orbit_name = get_orbit_name(dfsar_path)
        print("=" * 72)
        print(f"  ORBIT: {orbit_name} ({dfsar_path.name})")
        print("=" * 72)
        
        # Mode 1: Proxy (no SLI)
        print(f"\n--- Running PROXY mode for {orbit_name} ---")
        ok_proxy = run_single_dfsar(
            dfsar_path, base_dir, orbit_name, target_dsc,
            use_sli=False, mode_label="proxy"
        )
        results.append((orbit_name, "proxy", ok_proxy))
        
        # Mode 2: True Stokes (with SLI)
        print(f"\n--- Running TRUE STOKES mode for {orbit_name} ---")
        ok_true = run_single_dfsar(
            dfsar_path, base_dir, orbit_name, target_dsc,
            use_sli=True, mode_label="true"
        )
        results.append((orbit_name, "true", ok_true))
        
        print()
    
    # Summary
    print("=" * 72)
    print("  ALL RUNS COMPLETE")
    print("=" * 72)
    print(f"  {'Orbit':<15} {'Mode':<10} {'Status':<10} {'Output'}")
    print(f"  {'-'*15} {'-'*10} {'-'*10} {'-'*30}")
    for orbit, mode, ok in results:
        status = "OK" if ok else "FAILED"
        out = f"outputs/{orbit}_{mode}/"
        print(f"  {orbit:<15} {mode:<10} {status:<10} {out}")
    print("=" * 72)


if __name__ == "__main__":
    base = str(Path(__file__).parent)
    
    if len(sys.argv) == 1:
        # No arguments — auto-discover and run all
        main_multi()
    else:
        # Custom arguments — run once as specified
        main()
