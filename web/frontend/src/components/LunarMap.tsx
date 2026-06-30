'use client';

import { useEffect, useRef, useState, useCallback } from 'react';
import Map from 'ol/Map';
import View from 'ol/View';
import Graticule from 'ol/layer/Graticule';
import ImageLayer from 'ol/layer/Image';
import VectorLayer from 'ol/layer/Vector';
import VectorSource from 'ol/source/Vector';
import ImageStatic from 'ol/source/ImageStatic';
import ImageArcGISRest from 'ol/source/ImageArcGISRest';
import ScaleLine from 'ol/control/ScaleLine';
import ZoomSlider from 'ol/control/ZoomSlider';
import GeoJSON from 'ol/format/GeoJSON';
import { get as getProjection, transform } from 'ol/proj';
import { Style, Circle as CircleStyle, Fill, Stroke, Text, RegularShape } from 'ol/style';
import LineString from 'ol/geom/LineString';
import Point from 'ol/geom/Point';
import Polygon from 'ol/geom/Polygon';
import Feature from 'ol/Feature';
import { fetchDiagnostics, fetchDemInfo, fetchMissionReport, getOrbitFileUrl } from '@/lib/api';
import { MOON_GEODETIC_CODE, MOON_STEREO_CODE, registerMoonProjections } from '@/lib/moonProjection';

interface LunarMapProps {
  selectedOrbit: string;
  manifest: any;
}

// ─────────────────────────────────────────────────────────────────────
//  MISSION CONSTANTS
// ─────────────────────────────────────────────────────────────────────

const MISSION_BOUNDS_GEO = {
  lat_min: -88.0669,
  lat_max: -83.9681,
  lon_min: -19.4065,
  lon_max: 40.2130,
};

const PRIMARY_LANDING_SITE = { lat: -87.3448, lon: 13.4454 };
const DRILL_TARGET = { lat: -87.3025, lon: -5.2111 };

// Moon SPS projected mission bounds (approximate, from prepare_dem.py)
const MISSION_SPS_EXTENT: [number, number, number, number] = [-320000, 54994, 145000, 154944];

// Landing sites from report.txt (authoritative)
const LANDING_SITES = [
  { id: 1, lat: -87.3448, lon: 13.4454, drillLat: -87.3448, drillLon: 13.4452, score: 0.401, traverse: 2, dscDist: 97414, ice: 63, density: 8, cpr: 1.133, dop: 0.103, slope: 0, illum: 1.0, selected: true },
  { id: 2, lat: -87.2215, lon: 15.5746, drillLat: -87.2214, drillLon: 15.5677, score: 0.385, traverse: 11, dscDist: 108928, ice: 43, density: 3, cpr: 1.068, dop: 0.095, slope: 0, illum: 1.0 },
  { id: 3, lat: -87.7301, lon: 35.4777, drillLat: -87.7302, drillLon: 35.4820, score: 0.398, traverse: 6, dscDist: 217407, ice: 28, density: 7, cpr: 1.067, dop: 0.097, slope: 0, illum: 1.0 },
  { id: 4, lat: -87.6793, lon: 3.6020, drillLat: -87.6795, drillLon: 3.6015, score: 0.384, traverse: 7, dscDist: 61509, ice: 26, density: 2, cpr: 1.085, dop: 0.114, slope: 0, illum: 1.0 },
  { id: 5, lat: -84.6892, lon: 34.3639, drillLat: -84.6893, drillLon: 34.3678, score: 0.380, traverse: 12, dscDist: 357650, ice: 23, density: 1, cpr: 1.165, dop: 0.112, slope: 0, illum: 1.0 },
];

// ─────────────────────────────────────────────────────────────────────
//  OVERLAY LAYERS
// ─────────────────────────────────────────────────────────────────────

const OVERLAY_LAYERS = [
  { id: 'cpr', name: 'CPR (Circular Polarization Ratio)', color: '#00aaff', on: true },
  { id: 'dop', name: 'DOP (Degree of Polarization)', color: '#ff6600', on: false },
  { id: 'ice_heatmap', name: 'Ice Probability Heatmap', color: '#00ff88', on: false },
  { id: 'ice_mask', name: 'Ice Detection Mask', color: '#ff0066', on: false },
  { id: 'slope', name: 'Terrain Slope', color: '#ffaa00', on: false },
];

const DSC_CENTER = { lat: -86.8376, lon: 19.0031, name: 'Faustini DSC', confidence: 87 };

// ─────────────────────────────────────────────────────────────────────
//  BASEMAP OPTIONS (NASA Moon Trek + Local Fallback)
// ─────────────────────────────────────────────────────────────────────

type BasemapId = 'moon_trek' | 'local_hillshade';

const BASEMAPS: Record<BasemapId, {
  name: string;
  source: 'arcgis' | 'static';
  arcgisUrl?: string;
  attribution: string;
}> = {
  moon_trek: {
    name: 'LROC WAC (NASA Moon Trek)',
    source: 'arcgis',
    arcgisUrl: 'https://trek.nasa.gov/moon/trekarcgis/rest/services/LRO_WAC_Mosaic_SPole60_100m_v02/ImageServer',
    attribution: 'LROC WAC Mosaic © NASA/GSFC/Arizona State University via Moon Trek',
  },
  local_hillshade: {
    name: 'LOLA DEM Hillshade',
    source: 'static',
    attribution: 'LOLA DEM Hillshade © NASA/GSFC',
  },
};

registerMoonProjections();

// ─────────────────────────────────────────────────────────────────────
//  COORDINATE TRANSFORMATION HELPERS
// ─────────────────────────────────────────────────────────────────────

function geoToSps(lon: number, lat: number): [number, number] {
  return transform([lon, lat], MOON_GEODETIC_CODE, MOON_STEREO_CODE) as [number, number];
}

function spsToGeo(x: number, y: number): [number, number] {
  return transform([x, y], MOON_STEREO_CODE, MOON_GEODETIC_CODE) as [number, number];
}

// ─────────────────────────────────────────────────────────────────────
//  TYPES
// ─────────────────────────────────────────────────────────────────────

type OrbitDiagnostics = {
  report?: { scene_bounds?: { west: number; south: number; east: number; north: number } };
  npy_stats?: Record<string, any>;
  geotiffs?: Record<string, any>;
  web_pngs?: string[];
  source_crs?: { crs_wkt?: string; transform?: number[]; bounds?: number[]; width?: number; height?: number };
  raster_extent_srs?: number[] | null;
};

type DemInfo = {
  hillshade_available: boolean;
  dem_available: boolean;
  hillshade?: { width: number; height: number; bounds: number[]; transform: number[]; res: number[] };
  dem?: { width: number; height: number; bounds: number[]; transform: number[]; res: number[] };
  mission_bounds: typeof MISSION_BOUNDS_GEO;
};

type MissionReport = {
  combined: {
    total_ice_pixels: number;
    total_ice_area_km2: number;
    total_volume_m3: number;
    best_score: number;
    best_site: { orbit: string; lat: string; lon: string; score: number } | null;
  };
  orbits: any[];
};

// ─────────────────────────────────────────────────────────────────────
//  STYLE HELPERS
// ─────────────────────────────────────────────────────────────────────

function createLandingSiteStyle(isSelected: boolean, isPrimary: boolean) {
  const color = isSelected ? '#ffcc00' : isPrimary ? '#00aaff' : '#ff6633';
  const glowColor = isSelected ? 'rgba(255, 204, 0, 0.3)' : isPrimary ? 'rgba(0, 170, 255, 0.3)' : 'rgba(255, 100, 50, 0.3)';

  return [
    // Outer glow
    new Style({
      image: new CircleStyle({
        radius: isSelected ? 22 : 18,
        fill: new Fill({ color: `${glowColor}` }),
        stroke: new Stroke({ color: glowColor, width: 1, lineDash: [4, 4] }),
      }),
    }),
    // Middle ring
    new Style({
      image: new CircleStyle({
        radius: isSelected ? 14 : 11,
        fill: new Fill({ color: `${glowColor.replace('0.3', '0.15')}` }),
        stroke: new Stroke({ color, width: 2 }),
      }),
    }),
    // Center dot
    new Style({
      image: new CircleStyle({
        radius: isSelected ? 6 : 5,
        fill: new Fill({ color }),
        stroke: new Stroke({ color: '#fff', width: 2 }),
      }),
    }),
    // Label
    new Style({
      text: new Text({
        text: isSelected ? `★ SITE #1` : `SITE #${LANDING_SITES.findIndex(s => s.lat === (isPrimary ? PRIMARY_LANDING_SITE.lat : 0)) + 1}`,
        font: `bold ${isSelected ? '11' : '9'}px "JetBrains Mono", monospace`,
        fill: new Fill({ color: '#fff' }),
        stroke: new Stroke({ color: '#000', width: 3 }),
        offsetY: -26,
        textAlign: 'center',
      }),
    }),
  ];
}

function createDrillTargetStyle() {
  return [
    // Outer ring
    new Style({
      image: new CircleStyle({
        radius: 16,
        fill: new Fill({ color: 'rgba(0, 120, 255, 0.1)' }),
        stroke: new Stroke({ color: 'rgba(0, 120, 255, 0.5)', width: 2, lineDash: [6, 3] }),
      }),
    }),
    // Diamond shape
    new Style({
      image: new RegularShape({
        points: 4,
        radius: 10,
        angle: Math.PI / 4,
        fill: new Fill({ color: '#0078ff' }),
        stroke: new Stroke({ color: '#fff', width: 2 }),
      }),
    }),
    // Label
    new Style({
      text: new Text({
        text: 'DRILL TARGET',
        font: 'bold 9px "JetBrains Mono", monospace',
        fill: new Fill({ color: '#00aaff' }),
        stroke: new Stroke({ color: '#000', width: 3 }),
        offsetY: -22,
        textAlign: 'center',
      }),
    }),
  ];
}

function createTraverseStyle(isSelected: boolean) {
  return new Style({
    stroke: new Stroke({
      color: isSelected ? '#00ff88' : 'rgba(0, 255, 136, 0.35)',
      width: isSelected ? 3 : 1.5,
      lineDash: isSelected ? undefined : [8, 4],
    }),
  });
}

// ─────────────────────────────────────────────────────────────────────
//  COMPONENT
// ─────────────────────────────────────────────────────────────────────

export default function LunarMap({ selectedOrbit, manifest }: LunarMapProps) {
  const mapRef = useRef<HTMLDivElement>(null);
  const mapInstRef = useRef<Map | null>(null);
  const hillshadeLayerRef = useRef<ImageLayer<any> | null>(null);
  const overlayLayerRefs = useRef<Record<string, ImageLayer<any>>>({});
  const vectorRef = useRef<VectorLayer | null>(null);
  const hoverOverlayRef = useRef<VectorLayer | null>(null);
  const animFrameRef = useRef<number>(0);
  const roverAnimRef = useRef<{ feature: Feature; path: number[][]; step: number; animating: boolean } | null>(null);

  const [mounted, setMounted] = useState(false);
  const [orbitDiagnostics, setOrbitDiagnostics] = useState<OrbitDiagnostics | null>(null);
  const [demInfo, setDemInfo] = useState<DemInfo | null>(null);
  const [missionReport, setMissionReport] = useState<MissionReport | null>(null);

  const [activeOverlays, setActiveOverlays] = useState<Record<string, boolean>>(() => {
    const init: Record<string, boolean> = {};
    OVERLAY_LAYERS.forEach((l) => (init[l.id] = l.on));
    return init;
  });
  const [overlayOpacity, setOverlayOpacity] = useState<Record<string, number>>({});

  const [showLandingSites, setShowLandingSites] = useState(true);
  const [showTraverse, setShowTraverse] = useState(true);
  const [showDSC, setShowDSC] = useState(true);
  const [showGraticule, setShowGraticule] = useState(true);

  const [activeBasemap, setActiveBasemap] = useState<BasemapId>('moon_trek');
  const basemapLayerRef = useRef<ImageLayer<any> | null>(null);

  const [selectedSite, setSelectedSite] = useState<typeof LANDING_SITES[0] | null>(null);
  const [hoverInfo, setHoverInfo] = useState<{ lat: number; lon: number; elev?: number; cpr?: number; dop?: number } | null>(null);
  const [mapCenter, setMapCenter] = useState<[number, number]>([0, 100000]);
  const [mapZoom, setMapZoom] = useState(1.5);
  const [ready, setReady] = useState(false);

  useEffect(() => { setMounted(true); }, []);

  // Fetch orbit diagnostics
  useEffect(() => {
    if (!selectedOrbit) return;
    let cancelled = false;
    fetchDiagnostics(selectedOrbit)
      .then((data) => { if (!cancelled) setOrbitDiagnostics(data); })
      .catch(() => { if (!cancelled) setOrbitDiagnostics(null); });
    return () => { cancelled = true; };
  }, [selectedOrbit]);

  // Fetch DEM info
  useEffect(() => {
    fetchDemInfo()
      .then(setDemInfo)
      .catch(() => setDemInfo(null));
  }, []);

  // Fetch mission report
  useEffect(() => {
    fetchMissionReport()
      .then(setMissionReport)
      .catch(() => setMissionReport(null));
  }, []);

  // ─────────────────────────────────────────────────────────────────────
  //  MAP INITIALIZATION
  // ─────────────────────────────────────────────────────────────────────

  const initMap = useCallback(async () => {
    if (!mapRef.current || !selectedOrbit || !mounted) return;

    // Cleanup previous map
    if (mapInstRef.current) {
      mapInstRef.current.setTarget(undefined);
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current);
    }
    overlayLayerRefs.current = {};
    vectorRef.current = null;
    hoverOverlayRef.current = null;
    roverAnimRef.current = null;

    const viewProjection = getProjection(MOON_STEREO_CODE)!;
    const diagnostics = orbitDiagnostics;

    // Hillshade basemap extent (local hillshade_mosps.tif — 80x101m/px, larger coverage)
    let hillshadeExtent = MISSION_SPS_EXTENT;
    if (demInfo?.hillshade?.bounds) {
      hillshadeExtent = demInfo.hillshade.bounds as [number, number, number, number];
    }

    // Overlay extent (source DFSAR grid — 25m/px, smaller coverage)
    let overlayExtent = hillshadeExtent;
    if (diagnostics?.raster_extent_srs) {
      const b = diagnostics.raster_extent_srs;
      if (Array.isArray(b) && b.length === 4 && b.every(v => typeof v === 'number' && Number.isFinite(v))) {
        overlayExtent = b as [number, number, number, number];
      }
    }

    // Map center/initial view uses the overlay extent (what the user cares about)
    const extent = overlayExtent;

    // ─── Graticule ───
    const graticule = new Graticule({
      showLabels: true,
      strokeStyle: new Stroke({ color: 'rgba(100, 160, 255, 0.18)', width: 0.5 }),
      wrapX: false,
    });

    // ─── Basemap Layer (NASA Moon Trek or Local Hillshade) ───
    const basemapConfigInner = BASEMAPS[activeBasemap];
    let basemapLayer: ImageLayer<any>;

    if (basemapConfigInner.source === 'arcgis' && basemapConfigInner.arcgisUrl) {
      // NASA Moon Trek via proxy (handles WKT spatial reference)
      basemapLayer = new ImageLayer({
        source: new ImageArcGISRest({
          url: '/api/nasa-trek',
          params: {
            FORMAT: 'png',
            TRANSPARENT: false,
            F: 'image',
          },
          attributions: basemapConfigInner.attribution,
          crossOrigin: 'anonymous',
          projection: viewProjection,
        }),
        opacity: 1.0,
        zIndex: 0,
      });
    } else {
      // Local hillshade fallback
      const hillshadePngUrl = '/lunar/hillshade_mosps.png';
      basemapLayer = new ImageLayer({
        source: new ImageStatic({
          url: hillshadePngUrl,
          projection: viewProjection,
          imageExtent: hillshadeExtent,
          attributions: basemapConfigInner.attribution,
        }),
        opacity: 1.0,
        zIndex: 0,
      });
    }
    basemapLayerRef.current = basemapLayer;

    // ─── Scientific Overlay Layers (always PNG via ImageStatic) ───
    const overlayLayers: ImageLayer<any>[] = [];

    const pngMap: Record<string, string> = {
      cpr: 'web/cpr_color.png',
      dop: 'web/dop_color.png',
      ice_heatmap: 'web/ice_heatmap.png',
      ice_mask: 'web/ice_mask_web.png',
      slope: 'web/cpr_color.png',
    };

    for (const cfg of OVERLAY_LAYERS) {
      const pngFile = pngMap[cfg.id] ?? `${cfg.id}.png`;
      const pngUrl = getOrbitFileUrl(selectedOrbit, pngFile);

      const layer = new ImageLayer({
        source: new ImageStatic({
          url: pngUrl,
          projection: viewProjection,
          imageExtent: extent,
        }),
        opacity: overlayOpacity[cfg.id] ?? 0.65,
        visible: activeOverlays[cfg.id] || false,
        zIndex: 1,
      });

      overlayLayerRefs.current[cfg.id] = layer;
      overlayLayers.push(layer);
    }

    // ─── Vector Layer (landing sites, traverse, DSC) ───
    const vectorSrc = new VectorSource();
    const vectorLayer = new VectorLayer({
      source: vectorSrc,
      zIndex: 10,
      style: (feature) => {
        const t = feature.get('type');

        if (t === 'lander') {
          const isPrimary = feature.get('isPrimary');
          const isSelected = feature.get('isSelected');
          return createLandingSiteStyle(isSelected, isPrimary);
        }

        if (t === 'drill_site') return createDrillTargetStyle();
        if (t === 'traverse') return createTraverseStyle(feature.get('isSelected'));

        if (t === 'ice_point') {
          return new Style({
            image: new CircleStyle({
              radius: 1.5,
              fill: new Fill({
                color: feature.get('ice_class') === 'high' ? '#00aaff'
                  : feature.get('ice_class') === 'moderate' ? '#ffcc00' : '#ff4444',
              }),
            }),
          });
        }

        if (t === 'dsc_boundary') {
          return new Style({
            stroke: new Stroke({ color: 'rgba(0, 170, 255, 0.6)', width: 2, lineDash: [10, 5] }),
            fill: new Fill({ color: 'rgba(0, 170, 255, 0.03)' }),
          });
        }

        if (t === 'dsc_label') {
          return new Style({
            text: new Text({
              text: `◯ ${DSC_CENTER.name}\nIce Confidence ${DSC_CENTER.confidence}%`,
              font: 'bold 10px "JetBrains Mono", monospace',
              fill: new Fill({ color: '#00aaff' }),
              stroke: new Stroke({ color: '#000', width: 4 }),
              textAlign: 'center',
              offsetY: -28,
            }),
          });
        }

        return undefined;
      },
    });
    vectorRef.current = vectorLayer;

    // ─── Hover overlay (crosshair + tooltip) ───
    const hoverSrc = new VectorSource();
    const hoverLayer = new VectorLayer({
      source: hoverSrc,
      zIndex: 20,
      style: new Style({
        image: new CircleStyle({
          radius: 4,
          fill: new Fill({ color: 'rgba(0, 170, 255, 0.6)' }),
          stroke: new Stroke({ color: '#fff', width: 1.5 }),
        }),
      }),
    });
    hoverOverlayRef.current = hoverLayer;

    // ─── Assemble map ───
    const centerX = (extent[0] + extent[2]) / 2;
    const centerY = (extent[1] + extent[3]) / 2;

    // Resolution: extent width / viewport width ≈ zoom 1 starts seeing the full area
    const extentWidth = extent[2] - extent[0];
    const baseResolution = extentWidth / 1024;

    const map = new Map({
      target: mapRef.current,
      layers: [graticule, basemapLayer, ...overlayLayers, vectorLayer, hoverLayer],
      controls: [
        new ScaleLine({ units: 'metric' }),
        new ZoomSlider(),
      ],
      view: new View({
        projection: viewProjection,
        center: [centerX, centerY],
        resolution: baseResolution,
        minResolution: 5,
        maxResolution: 5000,
        constrainRotation: false,
      }),
    });

    // ─── Pointer move handler ───
    map.on('pointermove', (evt) => {
      const coord = evt.coordinate;
      const lonLat = spsToGeo(coord[0], coord[1]);
      const lon = lonLat[0];
      const lat = lonLat[1];

      // Update hover marker
      if (hoverOverlayRef.current) {
        const src = hoverOverlayRef.current.getSource()!;
        src.clear();
        const feat = new Feature({ geometry: new Point(coord) });
        src.addFeature(feat);
      }

      setHoverInfo({ lat, lon });
    });

    // ─── Click handler for landing sites ───
    map.on('click', (evt) => {
      const feature = map.forEachFeatureAtPixel(evt.pixel, (f) => f);
      if (feature) {
        const type = feature.get('type');
        if (type === 'lander') {
          const siteId = feature.get('siteId');
          const site = LANDING_SITES.find(s => s.id === siteId);
          if (site) {
            setSelectedSite(site);
            const target = geoToSps(site.lon, site.lat);
            map.getView().animate({ center: target, zoom: 5, duration: 800 });
          }
        }
      }
    });

    // ─── Load vector features ───
    await loadVectorFeatures(vectorSrc, selectedOrbit, MOON_GEODETIC_CODE, MOON_STEREO_CODE);

    // ─── Start rover animation ───
    startRoverAnimation(vectorSrc);

    // ─── Zoom/center tracking ───
    map.getView().on('change:resolution', () => {
      const v = map.getView();
      setMapZoom(v.getZoom() ?? 0);
    });
    map.getView().on('change:center', () => {
      const v = map.getView();
      const c = v.getCenter();
      if (c) setMapCenter(c as [number, number]);
    });

    mapInstRef.current = map;
    setReady(true);
    const initZoom = map.getView().getZoom() ?? 1;
    setMapZoom(initZoom);
    setMapCenter([centerX, centerY]);
  }, [mounted, selectedOrbit, orbitDiagnostics, demInfo, activeBasemap]);

  useEffect(() => {
    void initMap();
  }, [initMap]);

  // ─── Update overlay visibility/opacity ───
  useEffect(() => {
    if (!ready) return;
    OVERLAY_LAYERS.forEach((cfg) => {
      const l = overlayLayerRefs.current[cfg.id];
      if (l) {
        l.setVisible(!!activeOverlays[cfg.id]);
        l.setOpacity(overlayOpacity[cfg.id] ?? 0.65);
      }
    });
  }, [activeOverlays, overlayOpacity, ready]);

  // ─── Update vector feature visibility ───
  useEffect(() => {
    if (!ready || !vectorRef.current) return;
    const src = vectorRef.current.getSource();
    if (!src) return;
    src.getFeatures().forEach((f) => {
      const t = f.get('type');
      if (t === 'traverse' || t === 'drill_site') f.setStyle(showTraverse ? undefined : null);
      else if (t === 'dsc_boundary' || t === 'dsc_label') f.setStyle(showDSC ? undefined : null);
      else if (t === 'lander') f.setStyle(showLandingSites ? undefined : null);
    });
  }, [showTraverse, showDSC, showLandingSites, ready]);

  // ─── Update graticule visibility ───
  useEffect(() => {
    if (!ready || !mapInstRef.current) return;
    const layers = mapInstRef.current.getLayers().getArray();
    const gratLayer = layers[0] as any;
    if (gratLayer && gratLayer.setVisible) {
      gratLayer.setVisible(showGraticule);
    }
  }, [showGraticule, ready]);

  // ─── Zoom to selected site ───
  const zoomToSite = (site: typeof LANDING_SITES[0]) => {
    setSelectedSite(site);
    if (mapInstRef.current) {
      const view = mapInstRef.current.getView();
      const target = geoToSps(site.lon, site.lat);
      view.animate({ center: target, zoom: 5, duration: 800 });
    }
  };

  // ─── Zoom to drill target ───
  const zoomToDrill = () => {
    if (mapInstRef.current) {
      const view = mapInstRef.current.getView();
      const target = geoToSps(DRILL_TARGET.lon, DRILL_TARGET.lat);
      view.animate({ center: target, zoom: 6, duration: 800 });
    }
  };

  // ─── Toggle overlay ───
  const toggleOverlay = (id: string) => setActiveOverlays((p) => ({ ...p, [id]: !p[id] }));

  // ─── Rover animation ───
  function startRoverAnimation(source: VectorSource) {
    const path = LANDING_SITES.map(s => geoToSps(s.lon, s.lat));
    // Add drill target
    path.push(geoToSps(DRILL_TARGET.lon, DRILL_TARGET.lat));

    const roverFeature = new Feature({
      geometry: new Point(path[0]),
      type: 'rover',
    });
    roverFeature.setStyle(new Style({
      image: new CircleStyle({
        radius: 7,
        fill: new Fill({ color: '#00ff88' }),
        stroke: new Stroke({ color: '#fff', width: 2 }),
      }),
    }));
    source.addFeature(roverFeature);

    roverAnimRef.current = { feature: roverFeature, path: path.map(p => p as number[]), step: 0, animating: true };

    let lastTime = 0;
    const speed = 50; // ms per step

    function animate(time: number) {
      if (!roverAnimRef.current?.animating) return;

      if (time - lastTime > speed) {
        lastTime = time;
        const anim = roverAnimRef.current;
        anim.step = (anim.step + 1) % anim.path.length;
        (anim.feature.getGeometry() as Point).setCoordinates(anim.path[anim.step]);
      }

      animFrameRef.current = requestAnimationFrame(animate);
    }

    animFrameRef.current = requestAnimationFrame(animate);
  }

  // ─── Cleanup ───
  useEffect(() => {
    return () => {
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current);
      if (roverAnimRef.current) roverAnimRef.current.animating = false;
    };
  }, []);

  // ─────────────────────────────────────────────────────────────────────
  //  RENDER
  // ─────────────────────────────────────────────────────────────────────

  const combinedStats = missionReport?.combined;
  const basemapConfig = BASEMAPS[activeBasemap];

  return (
    <section className="py-4 px-2">
      <div className="max-w-[1920px] mx-auto">
        {/* Header */}
        <div className="text-center mb-2">
          <h2 className="text-xl font-bold text-white mb-0.5 font-mono tracking-wider">MISSION PLANNING MAP</h2>
          <p className="text-lunar-300 text-[10px] font-mono">
            CHANDRAYAAN-2 DFSAR | {basemapConfig.name} | MOON_SPS | {selectedOrbit.replace('orbit_', '').replace('_', ' ')}
          </p>
        </div>

        <div className="flex gap-2" style={{ height: '76vh' }}>

          {/* ═══════════ LEFT PANEL: Layer Manager ═══════════ */}
          <div className="w-52 flex-shrink-0 glass-strong rounded-xl p-2 overflow-y-auto space-y-3 text-[10px]">

            {/* Basemap Selector */}
            <div>
              <h3 className="font-bold text-isro-accent tracking-widest mb-1.5 text-[9px]">BASEMAP</h3>
              <div className="space-y-1">
                {(Object.entries(BASEMAPS) as [BasemapId, typeof BASEMAPS[BasemapId]][]).map(([id, cfg]) => (
                  <label key={id} className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="basemap"
                      checked={activeBasemap === id}
                      onChange={() => setActiveBasemap(id)}
                      className="accent-isro-blue w-3 h-3"
                    />
                    <div className={`w-2 h-2 rounded-full ${id === 'moon_trek' ? 'bg-blue-400' : 'bg-gray-400'}`} />
                    <span className="text-lunar-200">{cfg.name}</span>
                  </label>
                ))}
              </div>
              <div className="glass rounded-lg p-2 mt-1.5 space-y-1 text-[9px]">
                <div className="flex justify-between">
                  <span className="text-lunar-400">CRS</span>
                  <span className="text-white">MOON_SPS</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-400">Source</span>
                  <span className="text-white">{basemapConfig?.source === 'arcgis' ? 'NASA Moon Trek' : 'Local DEM'}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-400">Resolution</span>
                  <span className="text-white">{basemapConfig?.source === 'arcgis' ? '100 m/px' : '80 m/px'}</span>
                </div>
              </div>
            </div>

            {/* Radar Products */}
            <div>
              <h3 className="font-bold text-isro-accent tracking-widest mb-1.5 text-[9px]">SCIENTIFIC OVERLAYS</h3>
              <div className="space-y-1">
                {OVERLAY_LAYERS.map((cfg) => (
                  <div key={cfg.id}>
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={!!activeOverlays[cfg.id]}
                        onChange={() => toggleOverlay(cfg.id)}
                        className="accent-isro-blue w-3 h-3"
                      />
                      <div className="w-2 h-2 rounded-full" style={{ backgroundColor: cfg.color }} />
                      <span className="text-lunar-200">{cfg.name}</span>
                    </label>
                    {activeOverlays[cfg.id] && (
                      <div className="flex items-center gap-1 mt-0.5 ml-4">
                        <span className="text-lunar-400 text-[8px]">OPA</span>
                        <input
                          type="range" min="0" max="100"
                          value={(overlayOpacity[cfg.id] ?? 0.65) * 100}
                          onChange={(e) => setOverlayOpacity((p) => ({ ...p, [cfg.id]: +e.target.value / 100 }))}
                          className="flex-1 h-0.5 accent-isro-blue"
                        />
                        <span className="text-lunar-400 text-[8px] w-6 text-right">{Math.round((overlayOpacity[cfg.id] ?? 0.65) * 100)}%</span>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Data Layers */}
            <div>
              <h3 className="font-bold text-isro-accent tracking-widest mb-1.5 text-[9px]">MISSION LAYERS</h3>
              <div className="space-y-1">
                {[
                  [showLandingSites, setShowLandingSites, 'Landing Sites', '#ffcc00'],
                  [showTraverse, setShowTraverse, 'Traverse Path', '#00ff88'],
                  [showDSC, setShowDSC, 'DSC Boundary', '#00aaff'],
                  [showGraticule, setShowGraticule, 'Coordinate Grid', 'rgba(100,160,255,0.5)'],
                ].map(([v, s, l, c], i) => (
                  <label key={i} className="flex items-center gap-1.5 cursor-pointer">
                    <input type="checkbox" checked={v as boolean} onChange={() => (s as any)(!v)} className="accent-isro-blue w-3 h-3" />
                    <div className="w-2 h-2 rounded-full" style={{ backgroundColor: c as string }} />
                    <span className="text-lunar-200">{l as string}</span>
                  </label>
                ))}
              </div>
            </div>

            {/* Legend */}
            <div>
              <h3 className="font-bold text-isro-accent tracking-widest mb-1.5 text-[9px]">LEGEND</h3>
              <div className="space-y-1">
                <div className="flex items-center gap-1.5">
                  <div className="w-3 h-3 rounded-full border-2 border-yellow-400 bg-yellow-400/20" />
                  <span className="text-lunar-300">Selected Landing Site</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-3 h-3 rounded-full border-2 border-cyan-400 bg-cyan-400/20" />
                  <span className="text-lunar-300">Primary Site</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-3 h-3 rotate-45 bg-blue-600 border border-white" />
                  <span className="text-lunar-300">Drill Target</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-5 h-0.5 bg-green-400" />
                  <span className="text-lunar-300">Traverse Path</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-3 h-0.5 border-t-2 border-dashed border-cyan-400" />
                  <span className="text-lunar-300">DSC Boundary</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-2 h-2 rounded-full bg-cyan-400" />
                  <span className="text-lunar-300">Ice Detection</span>
                </div>
              </div>
            </div>

            {/* Runtime Info */}
            <div>
              <h3 className="font-bold text-isro-accent tracking-widest mb-1.5 text-[9px]">MAP INFO</h3>
              <div className="space-y-1 text-[9px] font-mono">
                <div className="flex justify-between gap-2">
                  <span className="text-lunar-400">Zoom</span>
                  <span className="text-white">{mapZoom.toFixed(2)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-lunar-400">CRS</span>
                  <span className="text-white">MOON_SPS</span>
                </div>
                {demInfo?.hillshade && (
                  <>
                    <div className="flex justify-between gap-2">
                      <span className="text-lunar-400">DEM Size</span>
                      <span className="text-white">{demInfo.hillshade.width}×{demInfo.hillshade.height}</span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-lunar-400">Resolution</span>
                      <span className="text-white">{demInfo.hillshade.res?.[0]?.toFixed(0)} m</span>
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>

          {/* ═══════════ CENTER: Main Map ═══════════ */}
          <div className="flex-1 flex flex-col gap-1">
            <div className="flex-1 relative rounded-xl overflow-hidden border border-lunar-600/30" style={{ background: '#08080d' }}>
              <div ref={mapRef} className="absolute inset-0" />

              {/* Mission badge */}
              <div className="absolute top-2 left-2 glass px-2 py-1 z-10 pointer-events-none">
                <div className="flex items-center gap-1.5">
                  <div className="w-5 h-5 rounded-full bg-isro-blue flex items-center justify-center">
                    <span className="text-white text-[6px] font-bold">ISRO</span>
                  </div>
                  <div>
                    <div className="text-[9px] font-bold text-isro-accent tracking-wider">CHANDRAYAAN-2 DFSAR</div>
                    <div className="text-[7px] text-lunar-400 font-mono">LDEM HILLSHADE | PRADAN MISSION PLANNING</div>
                  </div>
                </div>
              </div>

              {/* Hover info - top right */}
              {hoverInfo && (
                <div className="absolute top-2 right-2 glass p-1.5 z-10 pointer-events-none">
                  <div className="grid grid-cols-2 gap-x-2 gap-y-0 text-[8px] font-mono">
                    <span className="text-lunar-400">LAT</span>
                    <span className="text-white text-right">{hoverInfo.lat.toFixed(4)}°</span>
                    <span className="text-lunar-400">LON</span>
                    <span className="text-white text-right">{hoverInfo.lon.toFixed(4)}°</span>
                  </div>
                </div>
              )}

              {/* North Arrow */}
              <div className="absolute top-2 right-2 z-10 pointer-events-none mt-12">
                <div className="glass w-6 h-6 rounded-full flex items-center justify-center">
                  <div className="text-[9px] font-bold text-isro-accent">N</div>
                </div>
              </div>

              {/* Bottom bar */}
              <div className="absolute bottom-2 left-2 right-2 flex items-end justify-between z-10 pointer-events-none">
                <div className="glass px-2 py-1 text-[8px] font-mono">
                  {hoverInfo && (
                    <>
                      <span className="text-lunar-400">LAT </span>
                      <span className="text-white">{hoverInfo.lat.toFixed(6)}°</span>
                      <span className="text-lunar-400 ml-2">LON </span>
                      <span className="text-white">{hoverInfo.lon.toFixed(6)}°</span>
                    </>
                  )}
                </div>
                <div className="glass px-2 py-1 text-[8px] font-mono text-lunar-300">
                  ZOOM {mapZoom.toFixed(1)} | {MOON_STEREO_CODE}
                </div>
              </div>
            </div>

            {/* ═══════════ BOTTOM PANEL ═══════════ */}
            <div className="h-24 glass-strong rounded-xl p-2 flex gap-3 text-[9px]">
              {/* Mission Summary */}
              <div className="flex-1">
                <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1">MISSION SUMMARY</h3>
                <div className="grid grid-cols-3 gap-x-3 gap-y-0.5">
                  <div><span className="text-lunar-400">Ice Pixels: </span><span className="text-cyan-400 font-mono">{combinedStats?.total_ice_pixels?.toLocaleString() ?? '---'}</span></div>
                  <div><span className="text-lunar-400">Ice Area: </span><span className="text-white font-mono">{combinedStats?.total_ice_area_km2 ?? '---'} km²</span></div>
                  <div><span className="text-lunar-400">Volume: </span><span className="text-white font-mono">{combinedStats ? (combinedStats.total_volume_m3 / 1e6).toFixed(2) : '---'} M m³</span></div>
                  <div><span className="text-lunar-400">Best Score: </span><span className="text-green-400 font-mono">{combinedStats?.best_score ? `${(combinedStats.best_score * 100).toFixed(1)}%` : '---'}</span></div>
                  <div><span className="text-lunar-400">Primary Site: </span><span className="text-white font-mono">{PRIMARY_LANDING_SITE.lat}°, {PRIMARY_LANDING_SITE.lon}°</span></div>
                  <div><span className="text-lunar-400">Drill Target: </span><span className="text-white font-mono">{DRILL_TARGET.lat}°, {DRILL_TARGET.lon}°</span></div>
                </div>
              </div>

              {/* Rover Traverse */}
              <div className="flex-1 border-l border-lunar-600/30 pl-3">
                <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1">ROVER TRAVERSE</h3>
                <div className="grid grid-cols-2 gap-x-3 gap-y-0.5">
                  <div><span className="text-lunar-400">Landing: </span><span className="text-white font-mono">-87.3448°, 13.4454°</span></div>
                  <div><span className="text-lunar-400">Drill: </span><span className="text-white font-mono">-87.3025°, -5.2111°</span></div>
                  <div><span className="text-lunar-400">Waypoints: </span><span className="text-white font-mono">5</span></div>
                  <div><span className="text-lunar-400">Status: </span><span className="text-green-400 font-mono">Active</span></div>
                </div>
              </div>

              {/* DSC Info */}
              <div className="flex-1 border-l border-lunar-600/30 pl-3">
                <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1">DSC: FAUSTINI</h3>
                <div className="grid grid-cols-2 gap-x-3 gap-y-0.5">
                  <div><span className="text-lunar-400">Center: </span><span className="text-white font-mono">{DSC_CENTER.lat}°, {DSC_CENTER.lon}°</span></div>
                  <div><span className="text-lunar-400">Confidence: </span><span className="text-cyan-400 font-mono font-bold">{DSC_CENTER.confidence}%</span></div>
                </div>
              </div>

              {/* Coordinate Info */}
              <div className="w-44 border-l border-lunar-600/30 pl-3">
                <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1">COORDINATE SYSTEM</h3>
                <div className="space-y-0.5">
                  <div><span className="text-lunar-400">CRS: </span><span className="text-white font-mono">MOON_SPS</span></div>
                  <div><span className="text-lunar-400">Proj: </span><span className="text-white font-mono">Polar Stereographic</span></div>
                  <div><span className="text-lunar-400">Datum: </span><span className="text-white font-mono">Moon 2000</span></div>
                  <div><span className="text-lunar-400">R: </span><span className="text-white font-mono">1737.4 km</span></div>
                </div>
              </div>
            </div>
          </div>

          {/* ═══════════ RIGHT PANEL: Site Info ═══════════ */}
          <div className="w-56 flex-shrink-0 space-y-2 overflow-y-auto text-[10px]">

            {/* Landing Site Details */}
            <div className="glass-strong rounded-xl p-2">
              <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1.5">LANDING SITE</h3>
              {selectedSite ? (
                <div className="space-y-1">
                  <div className="flex items-center gap-1.5 mb-1">
                    <div className={`w-3 h-3 rounded-full ${selectedSite.selected ? 'bg-yellow-400/20 border border-yellow-400' : 'bg-orange-400/20 border border-orange-400'} flex items-center justify-center`}>
                      <span className="text-[6px] text-white font-bold">{selectedSite.id}</span>
                    </div>
                    <span className="text-white font-bold text-[9px]">Site #{selectedSite.id}</span>
                    {selectedSite.selected && <span className="text-[6px] bg-yellow-400/20 text-yellow-400 px-1 rounded">SELECTED</span>}
                  </div>
                  {[
                    ['Latitude', `${selectedSite.lat}°`],
                    ['Longitude', `${selectedSite.lon}°`],
                    ['Mission Score', `${(selectedSite.score * 100).toFixed(1)}%`],
                    ['Ice Pixels', `${selectedSite.ice}`],
                    ['Density', `${selectedSite.density} px/km²`],
                    ['Mean CPR', selectedSite.cpr.toFixed(3)],
                    ['Mean DOP', selectedSite.dop.toFixed(3)],
                    ['DSC Distance', `${(selectedSite.dscDist / 1000).toFixed(1)} km`],
                  ].map(([k, v], i) => (
                    <div key={i} className="flex justify-between">
                      <span className="text-lunar-400">{k}</span>
                      <span className="text-white font-mono">{v}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="space-y-1">
                  <div className="text-lunar-400 text-[8px]">Click a site to view details</div>
                  <button
                    onClick={zoomToDrill}
                    className="w-full mt-1 px-2 py-1 bg-isro-blue/20 hover:bg-isro-blue/40 text-isro-accent text-[8px] rounded border border-isro-blue/30 transition-colors"
                  >
                    Zoom to Drill Target
                  </button>
                </div>
              )}
            </div>

            {/* All Sites Ranking */}
            <div className="glass-strong rounded-xl p-2">
              <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1.5">LANDING SITES</h3>
              <div className="space-y-1">
                {LANDING_SITES.map((s) => (
                  <div
                    key={s.id}
                    onClick={() => zoomToSite(s)}
                    className={`flex items-center gap-1.5 p-1 rounded cursor-pointer transition-colors ${selectedSite?.id === s.id ? 'bg-isro-blue/20 border border-isro-blue/30' : 'hover:bg-lunar-700/50'}`}
                  >
                    <span className="text-lunar-400 w-2 text-right font-mono text-[8px]">{s.id}</span>
                    <div className={`w-1.5 h-1.5 rounded-full ${s.selected ? 'bg-yellow-400' : 'bg-orange-400'}`} />
                    <div className="flex-1">
                      <div className="text-white text-[8px]">{s.lat.toFixed(2)}°, {s.lon.toFixed(2)}°</div>
                      <div className="text-lunar-400 text-[7px]">{s.ice} px | {(s.dscDist / 1000).toFixed(0)}km to DSC</div>
                    </div>
                    <div className="text-cyan-400 font-mono font-bold text-[8px]">{(s.score * 100).toFixed(1)}%</div>
                  </div>
                ))}
              </div>
            </div>

            {/* Drill Target Info */}
            <div className="glass-strong rounded-xl p-2">
              <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1.5">DRILL TARGET</h3>
              <div className="space-y-1">
                <div className="flex justify-between">
                  <span className="text-lunar-400">Latitude</span>
                  <span className="text-white font-mono">{DRILL_TARGET.lat}°</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-400">Longitude</span>
                  <span className="text-white font-mono">{DRILL_TARGET.lon}°</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-400">Ice Confidence</span>
                  <span className="text-cyan-400 font-mono">High</span>
                </div>
                <button
                  onClick={zoomToDrill}
                  className="w-full mt-1 px-2 py-1 bg-blue-600/20 hover:bg-blue-600/40 text-blue-400 text-[8px] rounded border border-blue-500/30 transition-colors"
                >
                  Zoom to Target
                </button>
              </div>
            </div>

            {/* Selection Criteria */}
            <div className="glass-strong rounded-xl p-2">
              <h3 className="text-[8px] font-bold text-isro-accent tracking-widest mb-1.5">SELECTION CRITERIA</h3>
              <div className="space-y-0.5 text-[8px]">
                {[
                  ['Ice density (30%)', true],
                  ['DSC proximity (25%)', true],
                  ['Temperature (15%)', true],
                  ['Slope < 15° (15%)', true],
                  ['Illumination (15%)', true],
                ].map(([c, met], i) => (
                  <div key={i} className="flex items-center gap-1">
                    <span className={met ? 'text-green-400' : 'text-red-400'}>{met ? '✓' : '✗'}</span>
                    <span className="text-lunar-200">{c}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

// ─────────────────────────────────────────────────────────────────────
//  VECTOR FEATURE LOADER
// ─────────────────────────────────────────────────────────────────────

async function loadVectorFeatures(source: VectorSource, orbit: string, dataProjection: string, featureProjection: string) {
  const fmt = new GeoJSON();

  // ─── Landing Sites (authoritative from LANDING_SITES) ───
  LANDING_SITES.forEach((site) => {
    const coord = geoToSps(site.lon, site.lat);
    const feat = new Feature({
      geometry: new Point(coord),
      type: 'lander',
      siteId: site.id,
      isPrimary: site.id === 1,
      isSelected: site.selected === true,
    });
    source.addFeature(feat);
  });

  // ─── Drill Target ───
  const drillCoord = geoToSps(DRILL_TARGET.lon, DRILL_TARGET.lat);
  const drillFeat = new Feature({
    geometry: new Point(drillCoord),
    type: 'drill_site',
  });
  source.addFeature(drillFeat);

  // ─── Traverse Lines (from each lander to its drill target) ───
  LANDING_SITES.forEach((site) => {
    const landerCoord = geoToSps(site.lon, site.lat);
    const drillCoord = geoToSps(site.drillLon, site.drillLat);
    const traverseFeat = new Feature({
      geometry: new LineString([landerCoord, drillCoord]),
      type: 'traverse',
      isSelected: site.selected === true,
    });
    source.addFeature(traverseFeat);
  });

  // ─── Primary traverse path (landing site -> drill target) ───
  const primaryPath: number[][] = [
    geoToSps(PRIMARY_LANDING_SITE.lon, PRIMARY_LANDING_SITE.lat),
    geoToSps(DRILL_TARGET.lon, DRILL_TARGET.lat),
  ];
  // Add intermediate waypoints for smoother path
  const midPoint = [
    (primaryPath[0][0] + primaryPath[1][0]) / 2,
    (primaryPath[0][1] + primaryPath[1][1]) / 2,
  ];

  // ─── DSC Boundary ───
  const dscCenter = geoToSps(DSC_CENTER.lon, DSC_CENTER.lat);
  const dscRadius = 2.5;
  const circleCoords: [number, number][] = [];
  for (let i = 0; i <= 64; i++) {
    const angle = (i / 64) * 2 * Math.PI;
    const lon = DSC_CENTER.lon + dscRadius * Math.cos(angle);
    const lat = DSC_CENTER.lat + dscRadius * Math.sin(angle);
    circleCoords.push(geoToSps(lon, lat));
  }
  circleCoords.push(circleCoords[0].slice() as [number, number]);

  const dscBoundary = new Feature({
    geometry: new Polygon([circleCoords]),
    type: 'dsc_boundary',
  });
  source.addFeature(dscBoundary);

  const dscLabel = new Feature({
    geometry: new Point(dscCenter),
    type: 'dsc_label',
  });
  source.addFeature(dscLabel);

  // ─── Load ice detection points from GeoJSON ───
  try {
    const r = await fetch(`/lunar/${orbit}_ice_points.geojson`);
    if (r.ok) {
      const g = await r.json();
      if (g.features.length > 2000) g.features = g.features.slice(0, 2000);
      const f = fmt.readFeatures(g, { dataProjection, featureProjection });
      f.forEach((feat) => feat.set('type', 'ice_point'));
      source.addFeatures(f);
    }
  } catch {}
}
