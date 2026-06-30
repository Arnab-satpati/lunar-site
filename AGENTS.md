# AGENTS.md

## What this is

Python toolkit for detecting subsurface ice in lunar south-pole craters using Chandrayaan-2 DFSAR radar data. ISRO Hackathon project.

## Setup

```bash
pip install -r requirements.txt
```

Python >= 3.10 required. Key deps: numpy, pandas, rasterio, scipy, matplotlib.

## Running the pipeline

```bash
# Auto-discover all DFSARs, run both proxy + true Stokes for each
python run_pipeline.py

# Target specific DSC
python run_pipeline.py --target-dsc F1

# Single orbit, custom args
python run_pipeline.py pipeline --dfsar "data/pradan_dfsar/..." --target-dsc H1 --use-sli
```

All CLI flags: `--dfsar`, `--out`, `--use-sli`, `--target-dsc`, `--dem`, `--psr-dir`, `--max-slope`, `--cpr-threshold`, `--dop-threshold`, `--pixel-size-m`. See `README.md` for defaults.

## Source layout

```
src/lunar_ice/      # Main package
  cli.py            # Entry point (argparse, 13-step pipeline)
  radar.py          # CPR/DOP computation
  stokes.py         # True Stokes from SLI complex data
  scoring.py        # Landing site scoring (5-criteria with temperature)
  path.py           # A* pathfinding
  dsc_targets.py    # Known DSC database (9 craters)
  geometry.py       # Lat/lon ↔ pixel mapping
  temperature.py    # Diviner PCP/GeoTIFF loading, cold-trap validation
  ...
run_pipeline.py     # Auto-discovers all DFSARs, runs both modes per orbit
```

## Gotchas

- **No tests, lint, typecheck, or CI** — don't waste time looking for them.
- **PYTHONPATH**: `run_pipeline.py` adds `src/` to `sys.path` automatically. The `.bat` files set `PYTHONPATH`. If importing `lunar_ice` directly, ensure `src/` is on your path.
- **Data files are large and gitignored** — must exist in `data/` before running. Key dirs: `data/pradan_dfsar/`, `data/lola/`, `data/psr/`, `data/diviner/`.
- **Outputs go to `outputs/`** (also gitignored). Default subdirs: `outputs/orbit_YYYYMMDD_proxy/`, `outputs/orbit_YYYYMMDD_true/`.
- **AVGVISIB CRS mismatch** — the file header says npole but contains south-pole data. Code handles this.
- **CPR is capped at 2.0** — values above are clamped in `stokes.py`.
- **Diviner GHRM doesn't cover south pole** — use PCP files instead (`data/diviner/pcp_summer_midnight.tab`).
- **Geometry search** — pipeline searches up 3 parent directories for geometry CSVs.

## Current Results (June 29, 2026)

### Orbit 2020-03-26
| Mode | Ice Pixels | Ice Area | Cold Trap % | Mean Temp | Best Score | DSC Dist |
|------|-----------|----------|-------------|-----------|------------|----------|
| True | 716 | 0.45 km² | 85.4% | 66.3 K | 0.376 | 90 km |
| Proxy | 19,170 | 11.98 km² | 43.6% | 150.3 K | 0.509 | 445 km |

### Orbit 2022-04-17
| Mode | Ice Pixels | Ice Area | Cold Trap % | Mean Temp | Best Score | DSC Dist |
|------|-----------|----------|-------------|-----------|------------|----------|
| True | 2,983 | 1.86 km² | 76.7% | 89.5 K | 0.371 | 535 km |
| Proxy | 3,985 | 2.49 km² | 100% | 61.3 K | 0.368 | 602 km |

### Combined
- **True ice volume**: 577,969 m³ (0.58 km³)
- **Hackathon compliance**: ~80% (all 5 objectives addressed)

## More info

`README.md` is comprehensive — covers algorithm details, output files, DSC targeting, scoring formula, scientific basis, and real-world comparison with ISRO/PRL results.
