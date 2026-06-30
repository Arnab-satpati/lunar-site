# Lunar Ice Detection Dashboard

Professional geospatial web application for visualizing Chandrayaan-2 DFSAR ice detection results.

## Quick Start

```bash
# 1. Install backend dependencies
cd web
pip install -r requirements.txt

# 2. Install frontend dependencies
cd frontend
npm install

# 3. Convert outputs to web format
cd ..
python convert_outputs.py

# 4. Start both servers
# Option A: Use startup script (Windows)
start.bat

# Option B: Manual start
# Terminal 1 - Backend
python backend.py

# Terminal 2 - Frontend
cd frontend
npm run dev
```

## URLs

- Frontend: http://localhost:3000
- Backend API: http://localhost:8000/api

## Architecture

```
web/
├── backend.py          # FastAPI server (serves outputs)
├── convert_outputs.py  # NPY → web PNG converter
├── requirements.txt    # Python dependencies
├── start.bat           # Windows startup script
└── frontend/           # Next.js application
    ├── package.json
    ├── src/
    │   ├── app/
    │   │   ├── layout.tsx
    │   │   ├── page.tsx
    │   │   └── globals.css
    │   ├── components/
    │   │   ├── HeroSection.tsx       # Landing/hero with canvas animation
    │   │   ├── LunarMap.tsx          # Interactive OpenLayers map
    │   │   ├── IceDetection.tsx      # Ice detection analysis
    │   │   ├── LandingSitePlanner.tsx # Landing site ranking
    │   │   ├── RoverTraverse.tsx     # Rover path + elevation
    │   │   ├── ScientificDashboard.tsx # Metric cards
    │   │   ├── PipelineViz.tsx       # Pipeline diagram
    │   │   └── ResultsSection.tsx    # Final results
    │   └── lib/
    │       └── api.ts               # API client
    └── tailwind.config.js
```

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /api/manifest` | Full output manifest |
| `GET /api/orbits` | List all orbits |
| `GET /api/orbit/{name}/summary` | Summary statistics |
| `GET /api/orbit/{name}/report` | Parsed report |
| `GET /api/orbit/{name}/hotspots` | Hotspot clusters |
| `GET /api/orbit/{name}/candidates` | Candidate locations |
| `GET /api/orbit/{name}/ice_locations` | Ice pixel locations |
| `GET /api/orbit/{name}/files/{file}` | Serve any output file |
| `GET /api/stats/combined` | Combined statistics |

## How It Works

The backend auto-discovers all output directories in `outputs/orbit_*`. Adding or
replacing output files automatically updates the dashboard without code changes.
