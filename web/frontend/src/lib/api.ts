const API_BASE = process.env.NEXT_PUBLIC_API_URL
  ? `${process.env.NEXT_PUBLIC_API_URL}/api`
  : '/api';

export async function fetchManifest() {
  const res = await fetch(`${API_BASE}/manifest`);
  return res.json();
}

export async function fetchOrbits() {
  const res = await fetch(`${API_BASE}/orbits`);
  return res.json();
}

export async function fetchSummary(orbit: string) {
  const res = await fetch(`${API_BASE}/orbit/${orbit}/summary`);
  if (!res.ok) throw new Error(`Summary not found for ${orbit}`);
  return res.json();
}

export async function fetchReport(orbit: string) {
  const res = await fetch(`${API_BASE}/orbit/${orbit}/report`);
  if (!res.ok) throw new Error(`Report not found for ${orbit}`);
  return res.json();
}

export async function fetchHotspots(orbit: string) {
  const res = await fetch(`${API_BASE}/orbit/${orbit}/hotspots`);
  if (!res.ok) return [];
  return res.json();
}

export async function fetchCandidates(orbit: string, limit = 50) {
  const res = await fetch(`${API_BASE}/orbit/${orbit}/candidates?limit=${limit}`);
  if (!res.ok) return [];
  return res.json();
}

export async function fetchIceLocations(orbit: string, limit = 500) {
  const res = await fetch(`${API_BASE}/orbit/${orbit}/ice_locations?limit=${limit}`);
  if (!res.ok) return [];
  return res.json();
}

export async function fetchIceStats(orbit: string) {
  const res = await fetch(`${API_BASE}/orbit/${orbit}/ice_locations/stats`);
  if (!res.ok) return null;
  return res.json();
}

export async function fetchCombinedStats() {
  const res = await fetch(`${API_BASE}/stats/combined`);
  return res.json();
}

export async function fetchDiagnostics(orbit: string) {
  const res = await fetch(`${API_BASE}/orbit/${orbit}/diagnostics`);
  if (!res.ok) throw new Error(`Diagnostics not found for ${orbit}`);
  return res.json();
}

export async function fetchAllResults() {
  const res = await fetch(`${API_BASE}/all_results`);
  return res.json();
}

export function getOrbitFileUrl(orbit: string, filename: string) {
  return `${API_BASE}/orbit/${orbit}/files/${filename}`;
}

export function getRasterInfo(orbit: string, name: string) {
  return fetch(`${API_BASE}/orbit/${orbit}/raster/${name}/info`).then(r => r.json());
}

// ─────────────────────────────────────────────────────────────────────
//  DEM & MISSION ENDPOINTS
// ─────────────────────────────────────────────────────────────────────

export async function fetchDemInfo() {
  const res = await fetch(`${API_BASE}/dem/info`);
  if (!res.ok) throw new Error('DEM info not available');
  return res.json();
}

export async function fetchMissionBounds() {
  const res = await fetch(`${API_BASE}/mission/bounds`);
  if (!res.ok) throw new Error('Mission bounds not available');
  return res.json();
}

export async function fetchMissionReport() {
  const res = await fetch(`${API_BASE}/mission/report`);
  if (!res.ok) throw new Error('Mission report not available');
  return res.json();
}

export function getHillshadeUrl() {
  return `${API_BASE}/dem/hillshade`;
}

export function getDemUrl() {
  return `${API_BASE}/dem/dem`;
}

export function getSlopeUrl() {
  return `${API_BASE}/dem/slope`;
}

export async function getDemPixelValue(x: number, y: number) {
  const res = await fetch(`${API_BASE}/dem/pixel?x=${x}&y=${y}`);
  if (!res.ok) return null;
  return res.json();
}

export async function getRasterPixelValue(orbit: string, raster: string, x: number, y: number) {
  const res = await fetch(`${API_BASE}/raster/pixel?orbit=${orbit}&raster=${raster}&x=${x}&y=${y}`);
  if (!res.ok) return null;
  return res.json();
}
