@echo off
echo ============================================
echo   Lunar Ice Detection Dashboard
echo   ISRO Hackathon 2026
echo ============================================
echo.

REM Step 0: Prepare DEM basemap (hillshade, slope, cropped DEM)
echo [0/4] Preparing LDEM basemap...
cd /d "%~dp0"
python prepare_dem.py
echo.

REM Step 1: Generate GeoJSON vector features
echo [1/4] Generating GeoJSON features...
python generate_geojson.py
echo.

REM Step 2: Convert NPY outputs to web PNGs and GeoTIFFs
echo [2/4] Converting outputs to web format...
python convert_outputs.py
echo.

REM Step 3: Start FastAPI backend
echo [3/4] Starting backend server on port 8000...
start "Lunar Ice Backend" cmd /k "cd /d %~dp0 && python backend.py"
timeout /t 3 /nobreak > nul

REM Step 4: Start Next.js frontend
echo [4/4] Starting frontend on port 3000...
cd /d "%~dp0frontend"
start "Lunar Ice Frontend" cmd /k "npm run dev"

echo.
echo ============================================
echo   Dashboard is starting...
echo   Backend:  http://localhost:8000
echo   Frontend: http://localhost:3000
echo.
echo   Basemap: LDEM_85S_10M Hillshade
echo   CRS: Polar Stereographic (MOON_SPS)
echo   Mission Area: -88.07 to -83.97 lat
echo ============================================
echo.
pause
