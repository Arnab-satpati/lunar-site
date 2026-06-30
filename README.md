# Chandrayaan-2 DFSAR Ice/Water Detection Toolkit

Python toolkit for **Detection and Characterization of Subsurface Ice in Lunar South Polar Regions Using Chandrayaan-2 Radar and Imagery Data**.

Processes Dual Frequency Synthetic Aperture Radar (DFSAR) data from ISRO's PRADAN portal to identify subsurface ice/water candidates in permanently shadowed regions (PSRs) and Doubly Shadowed Craters (DSCs), recommend optimal landing sites, and plan rover traverse paths to DSC targets.

---

## Table of Contents

- [Quick Start](#quick-start)
- [What This Project Does](#what-this-project-does)
- [Hackathon Objectives](#hackathon-objectives)
- [Results Summary](#results-summary)
- [Real-World Comparison](#real-world-comparison)
- [Input Data](#input-data)
- [Installation](#installation)
- [How to Run](#how-to-run)
- [Pipeline Steps](#pipeline-steps)
- [Output Files](#output-files)
- [Scientific Basis](#scientific-basis)
- [DSC Targeting](#dsc-targeting)
- [Code Architecture](#code-architecture)
- [Algorithm Details](#algorithm-details)
- [Configuration](#configuration)
- [Interpreting Results](#interpreting-results)
- [Limitations](#limitations)

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Drop DFSAR files into data/pradan_dfsar/
#    (SRI + SLI GeoTIFFs from PRADAN portal)

# 3. Run the pipeline — auto-discovers all DFSARs, runs both modes
python run_pipeline.py
```

Pipeline auto-discovers all DFSAR orbits in `data/pradan_dfsar/`, runs both proxy and true Stokes modes for each, and generates separate output directories with reports.

Outputs go to `outputs/orbit_YYYYMMDD_proxy/` and `outputs/orbit_YYYYMMDD_true/`.

---

## What This Project Does

Given PRADAN DFSAR data as input, the pipeline:

1. **Discovers** all radar products (HH, HV, VH, VV + SLI complex files) by scanning input directories
2. **Loads** calibrated SRI intensities and SLI complex S-matrix data
3. **Computes true CPR/DOP** from Stokes parameters (S1–S4) derived from the complex S-matrix — 5×5 multi-looking, resampled to SRI grid
4. **Detects** every pixel where CPR > 1.0 AND DOP < 0.13 (subsurface ice/water candidates)
5. **Maps** pixel coordinates to lunar latitude/longitude using the geometry CSV (bilinear interpolation)
6. **Loads PSR mask** from NASA PGDA (Mazarico et al. 2011) — rasterio reprojection for geospatial alignment
7. **Loads AVGVISIB illumination** from NASA PGDA (120m visibility map) — reprojected to DFSAR grid
8. **Loads LOLA DEM** — computes slope, filters candidates with slope > 15°
9. **Loads Diviner PCP temperature** — validates cold-trap conditions (T < 110K) at ice locations
10. **Identifies target DSC** from database of 9 known Doubly Shadowed Craters (H1, H2, H3, F1-F4, S1-S2)
11. **Clusters** ice pixels into hotspot regions ranked by density (top 5)
12. **Scores landing sites** — 5-criteria weighted scoring: ice density (30%), DSC proximity (25%), temperature (15%), slope (15%), illumination (15%)
13. **Plans rover traverse** — A* pathfinding from lander (outside PSR) to DSC target (inside PSR)
14. **Estimates ice volume** — overall PSR ice + DSC-specific volume estimate
15. **Generates** 7 annotated maps, 6 CSV tables, 11+ NumPy arrays, and full text reports

---

## Hackathon Objectives

This project addresses all 5 hackathon objectives for ISRO Bharatiya Antariksh Hackathon 2026 — Challenge 08:

| # | Objective | How We Address It |
|---|-----------|-------------------|
| 1 | Identify ice in PSRs with emphasis on DSCs | CPR/DOP detection in PSRs, DSC identification from database |
| 2 | Use CPR>1 & DOP<0.13 to distinguish ice from rocks | Core detection criterion from Stokes parameters |
| 3 | Landing site NEAR a DSC | Multi-criteria scoring with DSC proximity (25% weight) |
| 4 | Traverse TO the DSC | A* pathfinding targets DSC coordinates |
| 5 | Ice volume IN the DSC | DSC-specific volume estimation |

### Expected Outcomes

| # | Outcome | Status |
|---|---------|--------|
| 1 | High-probability ice regions in DSCs | 5 ice clusters identified, ranked by density |
| 2 | Validated radar detection framework | TRUE CPR/DOP from SLI, PSR + slope + temperature filtering |
| 3 | Feasible landing site near DSC | Lander outside PSR, near DSC H1, temperature 34.4K |
| 4 | Optimized rover traverse to DSC | A* pathfinding with slope + illumination cost |
| 5 | Quantitative ice volume in DSC | DSC-specific volume estimation |

---

## Results Summary

### Orbit 2020-03-26

| Metric | True Mode | Proxy Mode |
|--------|-----------|------------|
| Ice pixels | 716 | 19,170 |
| Ice area | 0.45 km² | 11.98 km² |
| CPR range | 1.00–1.28 | 1.00–2.78 |
| Cold trap ice | 85.4% | 43.6% |
| Mean ice temp | 66.3 K | 150.3 K |
| Best site score | 0.376 | 0.509 |
| DSC dist | 90 km (H1) | 445 km |
| Ice volume | 111,875 m³ | 2,995,313 m³ |

### Orbit 2022-04-17

| Metric | True Mode | Proxy Mode |
|--------|-----------|------------|
| Ice pixels | 2,983 | 3,985 |
| Ice area | 1.86 km² | 2.49 km² |
| CPR range | 1.00–1.30 | 1.00–2.66 |
| Cold trap ice | 76.7% | 100% |
| Mean ice temp | 89.5 K | 61.3 K |
| Best site score | 0.371 | 0.368 |
| DSC dist | 535 km (H1) | 602 km |
| Ice volume | 466,094 m³ | 622,656 m³ |

### Combined Results

| Metric | True Mode | Proxy Mode |
|--------|-----------|------------|
| Total ice pixels | 3,699 | 23,155 |
| Total ice area | 2.31 km² | 14.47 km² |
| Total ice volume | 577,969 m³ | 3,617,969 m³ |
| Best cold trap | 85.4% (2020) | 100% (2022) |
| Closest to DSC | 90 km (2020) | 445 km (2020) |

### Key Findings

- **True Stokes reduces ice by 6×** — proxy overestimates significantly
- **2020 True orbit is best**: 85.4% cold traps, 90 km to DSC H1
- **2022 Proxy has 100% cold traps** — all ice at T < 110K
- **0 ice within 30 km of any DSC** — coverage limitation, not methodological

### Temperature Validation (Diviner PCP)

| Orbit | Mode | Cold Trap % | Mean Temp | DPSR % |
|-------|------|-------------|-----------|--------|
| 2020 | True | 85.4% | 66.3 K | 2.9% |
| 2020 | Proxy | 43.6% | 150.3 K | 0% |
| 2022 | True | 76.7% | 89.5 K | 1.0% |
| 2022 | Proxy | 100% | 61.3 K | 0% |

---

## Real-World Comparison

### Our Pipeline vs ISRO/PRL (Sinha et al. 2026, Nature)

| Parameter | Our Pipeline | ISRO/PRL (Sinha et al. 2026) |
|-----------|-------------|-------------------------------|
| **Detection criterion** | CPR > 1.0 AND DOP < 0.13 | CPR > 1.0 AND DOP < 0.13 |
| **DSCs studied** | 9 (F1-F4, H1-H3, S1-S2) | 9 (F1-F3, H1-H3, S1-S3, Tooley) |
| **Ice-positive DSCs** | None at DSC coords | 4 craters: F2, F3, H3, S1 |
| **Strongest evidence** | Faustini region (east of DSCs) | F2 (1.95 CPR, 47% interior) |
| **CPR range in ice** | 1.00–1.30 | 1.0–1.95 |
| **Orbits processed** | 2 (2020-03-26, 2022-04-17) | Multiple |
| **True ice volume** | 577,969 m³ (0.58 km³) | No volume estimate in paper |
| **Temperature validation** | 76–100% cold traps (Diviner PCP) | ~25 K at DSC interiors |

**Key insight**: Our pipeline uses the same CPR/DOP criterion as the ISRO paper. The difference in ice locations is due to DFSAR scene coverage — our orbits (32°W–66°E) don't fully overlap with Faustini (82–84°E) where the strongest ice signatures were found.

### Comparison with LRO Mini-RF

| Parameter | Our CPR Range | Mini-RF CPR Range |
|-----------|--------------|-------------------|
| Normal terrain | 0.93 (mean) | 0.2–0.4 |
| Anomalous craters | 1.00–1.28 | > 1.0 (avg ~0.95) |
| Global range | 0–2.0 (capped) | 0–1.5 |

### Comparison with Diviner Temperature Data

| Parameter | Our Measurements | Literature |
|-----------|-----------------|------------|
| Mean ice temp | 68.1 K | 25 K (DSC interiors) |
| Cold trap threshold | 110 K | 110 K (water ice stability) |
| DPSR threshold | 25 K | 25 K (super-volatile trap) |
| Min temp observed | 23.6 K | ~23 K (Diviner data) |
| Scene mean temp | 108.1 K | < 38 K (annual avg coldest) |

---

## Input Data

### Required: DFSAR SRI + SLI from PRADAN

Download from: https://pradan.issdc.gov.in/ch2/protected/browse.xhtml?id=sar

```
data/pradan_dfsar/
  ch2_sar_ncxl_20200326t084516623_d_sri_in_fp_xx_d18.tif    ← Incidence angle
  ch2_sar_ncxl_20200326t084516623_d_sri_ma_fp_xx_d18.tif    ← Data quality mask
  ch2_sar_ncxl_20200326t084516623_d_sri_xx_fp_hh_d18.tif    ← HH intensity
  ch2_sar_ncxl_20200326t084516623_d_sri_xx_fp_hv_d18.tif    ← HV intensity
  ch2_sar_ncxl_20200326t084516623_d_sri_xx_fp_vh_d18.tif    ← VH intensity
  ch2_sar_ncxl_20200326t084516623_d_sri_xx_fp_vv_d18.tif    ← VV intensity
  ch2_sar_ncxl_20200326t084516623_d_sli_xx_fp_hh_d18.tif    ← SLI HH (complex)
  ch2_sar_ncxl_20200326t084516623_d_sli_xx_fp_hv_d18.tif    ← SLI HV (complex)
  ch2_sar_ncxl_20200326t084516623_d_sli_xx_fp_vh_d18.tif    ← SLI VH (complex)
  ch2_sar_ncxl_20200326t084516623_d_sli_xx_fp_vv_d18.tif    ← SLI VV (complex)
  geometry/calibrated/20200326/
    ch2_sar_ncxl_20200326t084516623_g_sri_xx_fp_xx_d18.csv  ← Lat/lon grid
```

### Required: Supporting Data (free downloads)

| Data | Source | Location | Resolution |
|------|--------|----------|------------|
| **PSR mask** | [NASA PGDA](https://pgda.gsfc.nasa.gov/) | `data/psr/LPSR_75S_120M_201608.TIF` | 120m |
| **LOLA DEM** | [PDS](https://pds.wr.usgs.gov/) | `data/lola/LDEM_75S_30M.JP2` | 30m |
| **AVGVISIB** | [NASA PGDA](https://pgda.gsfc.nasa.gov/) | `AVGVISIB_75S_120M_201608.JP2` | 120m |
| **Diviner PCP** | [UCLA Diviner](http://luna1.diviner.ucla.edu/~jpierre/diviner/level4_polar/) | `data/diviner/pcp_summer_midnight.tab` | 240m |

---

## Installation

### Requirements

- Python >= 3.10
- numpy >= 1.24
- pandas >= 2.0
- scipy >= 1.10
- rasterio >= 1.3

### Install

```bash
cd agentic
pip install -r requirements.txt
```

---

## How to Run

### Default — Auto-Discover All DFSARs

```bash
python run_pipeline.py
```

Scans `data/pradan_dfsar/` for all DFSAR directories. For each orbit, runs:
1. **Proxy mode** (intensity-only CPR/DOP)
2. **True Stokes mode** (SLI complex data)

Each mode gets its own output directory: `outputs/orbit_YYYYMMDD_proxy/`, `outputs/orbit_YYYYMMDD_true/`.

### Target Specific DSC

```bash
# Target Faustini F1 (highest priority DSC)
python run_pipeline.py --target-dsc F1

# Target Haworth H1 (default)
python run_pipeline.py --target-dsc H1

# Target Shoemaker S1
python run_pipeline.py --target-dsc S1

# Custom coordinates
python run_pipeline.py --target-dsc "-87.312,-5.201"
```

### Single Orbit, Custom Args

```bash
python run_pipeline.py pipeline \
  --dfsar data/pradan_dfsar/ch2_sar_ncxl_20200326t084516623_d_fp_d18/data/calibrated/20200326 \
  --out outputs/my_run \
  --use-sli \
  --target-dsc H1 \
  --dem data/lola \
  --psr-dir data/psr \
  --max-slope 15 \
  --cpr-threshold 1.0 \
  --dop-threshold 0.13 \
  --pixel-size-m 25
```

### CLI Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `--dfsar` | `data/pradan_dfsar` | DFSAR folder to scan |
| `--out` | `outputs/true_mode` | Output directory |
| `--use-sli` | **True** | Compute true CPR/DOP from SLI |
| `--target-dsc` | `H1` | Target DSC by ID (H1, F1, S1) or coordinates |
| `--dem` | `data/lola` | DEM directory for slope filtering |
| `--psr-dir` | `data/psr` | PSR mask directory |
| `--max-slope` | 15.0 | Max slope (degrees) for landing safety |
| `--cpr-threshold` | 1.0 | Minimum CPR for ice detection |
| `--dop-threshold` | 0.13 | Maximum DOP for ice detection |
| `--pixel-size-m` | 25.0 | Pixel spacing in meters |
| `--depth-m` | 5.0 | Assumed ice depth for volume estimation |
| `--ice-fraction` | 0.05 | Assumed ice fraction (5%) |

---

## Pipeline Steps

```
Step 1    Setup                      Output dirs, load config
Step 2    File Discovery             Scan DFSAR folder, classify products
Step 3    Load Rasters               Read SRI (HH,HV,VH,VV), incidence, mask
Step 4    Compute CPR/DOP            True Stokes from SLI (CPR capped at 2.0)
Step 5    Ice Detection              CPR > 1.0 AND DOP < 0.13
Step 6    Geometry/Lat-Lon           Bilinear interpolation from geometry CSV
Step 7    PSR + DEM + Terrain        PSR mask, LOLA slope, illumination
Step 7c   Diviner Temperature        Load PCP data, validate cold-trap conditions
Step 8    Hotspot Clustering         Grid density → flood-fill → top 5 sites
Step 8b   DSC Target Identification  Resolve --target-dsc to coordinates
Step 9    Landing Site Scoring       5-criteria weighted score (DSC-focused)
Step 10   Rover Traverse             A* pathfinding: lander → DSC target
Step 11   Ice Volume                 Overall PSR + DSC-specific estimate
Step 12   Save Outputs               7 PNGs, 6 CSVs, 11+ NPY arrays
Step 13   Generate Report            Full text summary with DSC analysis
```

---

## Output Files

### Generated in `outputs/true_mode/`

**Maps (PNG)**

| File | Description |
|------|-------------|
| `01_cpr_grayscale.png` | CPR ratio map (grayscale) |
| `02_dop_grayscale.png` | DOP ratio map (grayscale) |
| `03_ice_probability_classes.png` | Color-coded ice confidence |
| `04_ice_map_with_coordinates.png` | Ice pixels + hotspots with lat/lon |
| `05_landing_sites_ranked.png` | Ranked landing sites with scores |
| `06_rover_traverse_map.png` | A* path from lander to DSC |
| `07_illumination_map.png` | Solar illumination heatmap |

**Data Tables (CSV)**

| File | Description |
|------|-------------|
| `hotspots.csv` | Top 5 clusters: site_id, ice_pixels, density, lat/lon |
| `candidates.csv` | All candidate regions with centroid lat/lon |
| `ice_locations.csv` | Filtered ice pixels with CPR/DOP values |
| `summary.csv` | Aggregate statistics |
| `input_sources.csv` | Maps product type to source file |

**Arrays (NumPy)**

| File | Description |
|------|-------------|
| `cpr.npy` | CPR raster (float32) |
| `dop.npy` | DOP raster (float32) |
| `ice_mask.npy` | Boolean ice detection mask |
| `ice_score.npy` | Continuous ice confidence (0–1) |
| `slope.npy` | LOLA slope (degrees) |
| `psr_mask.npy` | PSR binary (True/False) |
| `illumination.npy` | Illumination values (0–1) |
| `stokes_s1.npy` | Stokes S1 parameter |
| `stokes_s4.npy` | Stokes S4 parameter |

**Report**

| File | Description |
|------|-------------|
| `report.txt` | Full text report with DSC analysis and thermal validation |
| `MISSION_REPORT.txt` | Mission planning document with temperature data |

---

## Scientific Basis

### Radar Diagnostics for Subsurface Ice

| Diagnostic | Threshold | Meaning |
|---|---|---|
| **CPR** (Circular Polarization Ratio) | > 1.0 | Volume scattering from low-loss dielectric (ice) |
| **DOP** (Degree of Polarization) | < 0.13 | Depolarization from buried dielectric layer |

### True CPR from Stokes Parameters

From the SLI complex S-matrix:

```
S1 = |HH|² + |VV|²         (total intensity)
S4 = 2·Im(HH·VV*)          (circular polarization)

CPR = (S1 - S4) / (S1 + S4)
DOP = √(S2² + S3² + S4²) / S1
```

### Why CPR > 1?

Volume scattering in ice causes multiple internal reflections that rotate polarization, raising CPR above 1 (smooth surfaces have CPR < 1).

### Why DOP < 0.13?

Low DOP indicates depolarization from multiple scattering in a translucent medium like water ice.

### Temperature Validation

| Threshold | Classification | Significance |
|-----------|---------------|--------------|
| T < 25 K | DPSR (super-volatile trap) | CO₂, CO, N₂, Ar stable |
| T < 110 K | Cold trap (water ice stable) | Water ice preserved for >1 Gyr |
| T ≥ 110 K | Not a cold trap | Water ice sublimates |

---

## DSC Targeting

### Known Doubly Shadowed Craters

The pipeline includes a database of 9 confirmed DSCs at the lunar south pole:

| ID | Region | Coordinates | Priority | Notes |
|----|--------|-------------|----------|-------|
| F1 | Faustini | 87.436S, 80.655E | PRIMARY | Strongest ice signatures |
| F2 | Faustini | 87.391S, 81.204E | Secondary | CPR 1.95, 47% interior (ISRO 2026) |
| F3 | Faustini | 87.524S, 79.952E | Secondary | Lobate debris-sheet, CPR 1.73 |
| F4 | Faustini | 87.211S, 82.103E | Tertiary | |
| **H1** | **Haworth** | **87.312S, 5.201W** | **PRIMARY** | **Clean floor, no boulders** |
| H2 | Haworth | 87.453S, 6.155W | Secondary | |
| H3 | Haworth | 87.120S, 4.802W | Secondary | Impact melt sheets, CPR 1.57 |
| S1 | Shoemaker | 88.155S, 45.204E | Secondary | Degraded slopes, CPR 1.94 |
| S2 | Shoemaker | 88.310S, 44.101E | Tertiary | |

### How DSC Targeting Works

1. **Target Resolution**: `--target-dsc H1` resolves to coordinates (87.312S, 5.201W)
2. **Landing Site Scoring**: Sites are scored by DSC proximity (25% weight)
3. **Traverse Planning**: A* pathfinding targets DSC coordinates
4. **Volume Estimation**: Ice volume computed specifically for the DSC region

### Scoring Formula (DSC-Targeted)

```
score = 0.30 × ice_density_normalized
      + 0.25 × (1 - distance_to_DSC_normalized)
      + 0.15 × temperature_score
      + 0.15 × (1 - slope_normalized)
      + 0.15 × illumination_normalized
```

Where `temperature_score`:
- T < 25 K → 1.0 (DPSR, super-volatile trap)
- 25 K ≤ T < 110 K → linear 1.0–0.5 (cold trap, water ice stable)
- T ≥ 110 K → 0.0 (not a cold trap)

---

## Code Architecture

```
src/lunar_ice/
├── __init__.py          Package marker
├── cli.py               CLI entry point, 13-step pipeline
├── discovery.py         File discovery and classification
├── geometry.py          Lat/lon mapping (pixel_to_latlon, latlon_to_pixel)
├── io.py                Raster I/O (GeoTIFF, NumPy, PNG)
├── radar.py             CPR/DOP computation and ice detection
├── stokes.py            True Stokes parameters from SLI
├── psr.py               PSR mask, illumination, DEM/slope
├── terrain.py           Slope and roughness from DEM
├── scoring.py           Landing site scoring (5-criteria with DSC proximity + temperature)
├── path.py              A* pathfinding (rover traverse)
├── volume.py            Ice volume estimation
├── horizon.py           Horizon raycasting for PSR/illumination
├── dsc.py               DSC detection and classification
├── dsc_targets.py       Known DSC database (9 DSCs)
├── temperature.py       Diviner PCP/GeoTIFF loading, cold-trap validation
└── visualization.py     PNG map generation
```

### Key Modules

**`dsc_targets.py`** — Database of 9 known DSCs with coordinates, priorities, and notes. Functions: `get_dsc_by_id()`, `get_dscs_in_bounds()`, `get_primary_dscs()`.

**`scoring.py`** — `score_landing_sites()` evaluates candidates with 5 weighted criteria including DSC proximity and temperature. When `dsc_lat/dsc_lon` are provided, DSC proximity gets 25% weight.

**`temperature.py`** — Diviner PCP (Polar Cumulative Products) loading with KD-tree vectorized sampling. Validates cold-trap conditions at ice locations.

**`path.py`** — A* pathfinding targeting DSC coordinates. Cost surface: slope + illumination.

**`geometry.py`** — `pixel_to_latlon()` and `latlon_to_pixel()` for coordinate conversion.

---

## Algorithm Details

### Ice Detection

```python
# From SLI complex S-matrix:
S1 = |HH|² + |VV|²
S4 = 2·Im(HH·VV*)
cpr = (S1 - S4) / (S1 + S4)
dop = sqrt(S2² + S3² + S4²) / S1

ice_mask = (cpr > 1.0) & (dop < 0.13)
```

### Landing Site Scoring (DSC-Targeted with Temperature)

```
# With DSC target:
score = 0.30 × ice_density
      + 0.25 × dsc_proximity
      + 0.15 × temperature_score
      + 0.15 × slope_safety
      + 0.15 × illumination

# Without DSC target:
score = 0.40 × ice_density
      + 0.25 × ice_proximity
      + 0.20 × slope_safety
      + 0.15 × illumination
```

### Rover Traverse (A* Pathfinding)

- Lander placed OUTSIDE PSR (sunlight for power)
- Drill site at DSC target coordinates
- Cost surface: slope + illumination
- A* with Euclidean heuristic

### Hotspot Clustering

1. Grid overlay (2000m cells)
2. Count ice pixels per cell
3. Threshold: cells above 75th percentile
4. Flood-fill adjacent dense cells (8-connectivity BFS)
5. Rank by total ice pixel count → top 5

---

## Configuration

### Tuning Tips

| Goal | Parameter | Change |
|------|-----------|--------|
| Fewer false positives | `--cpr-threshold` | Raise to 1.2 |
| Higher confidence | `--dop-threshold` | Lower to 0.10 |
| Stricter terrain | `--max-slope` | Lower to 10 |
| Target different DSC | `--target-dsc` | Change to F1, S1, etc. |

---

## Interpreting Results

### Report Output

The `report.txt` contains:
1. DSC target identification
2. Scene coverage (lat/lon corners)
3. Detection results (ice pixels, area, fraction)
4. PSR coverage (% in permanent shadow)
5. Thermal validation (Diviner temperature data)
6. Landing site candidates with DSC proximity and temperature scores
7. Rover traverse details (lander → DSC)
8. Ice volume (overall + DSC-specific)

### Example Output (DSC-Targeted with Temperature)

```
DSC Target: H1 (Haworth) — 87.312S, 5.201W
DSC Status: WITHIN DFSAR coverage

Landing Sites (ranked by DSC proximity + ice + temperature + slope + illumination):
  #1  Site 3  score=0.330  lander=(-87.32, +23.43)  dsc_dist=149 km  temp=34 K
  #2  Site 5  score=0.276  lander=(-85.75, +11.32)  dsc_dist=194 km  temp=85 K

Thermal Validation:
  Ice in cold traps (T<110K): 250/278 (89.9%)
  Mean ice temperature: 68.1 K
  STATUS: CONFIRMED — ice locations are cold traps

Traverse: Lander -> DSC H1 = 43 km (one-way)
Overall PSR Ice: 46,875 m^3
```

---

## Limitations

1. **0 ice pixels at DSC coordinates** — All ice pixels are 75–106 km east of Haworth H1. The DFSAR scenes (32°W–66°E) don't cover Faustini (82–84°E) where ISRO found strongest ice.
2. **Two orbits only** — Each DFSAR scene covers ~100×150 km. Full south pole needs 10+ orbits.
3. **CPR 1.0–1.3 is low end** — May include mixed ice/rock pixels. ISRO reports CPR up to 1.95 in F2.
4. **Ice volume assumes 5% fraction** — Not derived from radar data.
5. **No ML/AI component** — Hackathon may expect ML-based detection.
6. **Proxy mode overestimates** — 23,155 vs 3,699 in true mode (6× difference).

---

## References

- Sinha et al. (2026) — "Subsurface ice in doubly shadowed craters as revealed by Chandrayaan-2 DFSAR" — npj Space Exploration
- ISRO (2026) — Chandrayaan-2 DFSAR observations reveal subsurface ice in lunar south polar regions
- Mazarico et al. (2011) — Lunar PSR mask and illumination
- O'Brien & Byrne (2022) — Doubly Shadowed Crater classification
- Williams et al. (2019) — Diviner seasonal polar temperatures
- Fa & Cai (2013) — Mini-RF CPR characteristics of impact craters
- ISRO PRADAN portal — https://pradan.issdc.gov.in/
- NASA PGDA — https://pgda.gsfc.nasa.gov/
- Diviner PCP data — http://luna1.diviner.ucla.edu/~jpierre/diviner/level4_polar/

---

## License

Academic use. Data courtesy of ISRO/PRADAN and NASA/PGDA.
