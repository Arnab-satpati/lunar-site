'use client';

import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { fetchReport, fetchHotspots, fetchCandidates } from '@/lib/api';

interface LandingSitePlannerProps {
  selectedOrbit: string;
}

export default function LandingSitePlanner({ selectedOrbit }: LandingSitePlannerProps) {
  const [report, setReport] = useState<any>(null);
  const [hotspots, setHotspots] = useState<any[]>([]);
  const [candidates, setCandidates] = useState<any[]>([]);
  const [selectedSite, setSelectedSite] = useState<any>(null);

  useEffect(() => {
    if (!selectedOrbit) return;
    fetchReport(selectedOrbit).then(setReport).catch(() => {});
    fetchHotspots(selectedOrbit).then(setHotspots).catch(() => {});
    fetchCandidates(selectedOrbit, 30).then(setCandidates).catch(() => {});
  }, [selectedOrbit]);

  const scoredSites = report?.scored_sites || [];

  return (
    <section className="py-20 px-6">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl font-bold text-white mb-2">Landing Site Planner</h2>
          <p className="text-lunar-300 text-sm max-w-2xl mx-auto">
            Multi-criteria optimization: ice density (30%), DSC proximity (25%), temperature (15%), slope (15%), illumination (15%)
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Scored sites table */}
          <div className="lg:col-span-2 glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Ranked Landing Sites</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-lunar-600/30">
                    <th className="text-left py-2 px-3 text-lunar-400 font-medium">Rank</th>
                    <th className="text-left py-2 px-3 text-lunar-400 font-medium">Site ID</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Score</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Lat</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Lon</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Traverse</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">DSC Dist</th>
                  </tr>
                </thead>
                <tbody>
                  {scoredSites.map((site: any, i: number) => (
                    <tr
                      key={i}
                      onClick={() => setSelectedSite(site)}
                      className={`cursor-pointer border-b border-lunar-600/10 transition-colors ${
                        selectedSite?.rank === site.rank
                          ? 'bg-isro-blue/10 text-white'
                          : 'hover:bg-lunar-700/30 text-lunar-200'
                      }`}
                    >
                      <td className="py-2.5 px-3 font-mono">
                        <span className={`inline-flex items-center justify-center w-6 h-6 rounded-full text-[10px] font-bold ${
                          site.rank === 1 ? 'bg-yellow-500/20 text-yellow-400' :
                          site.rank === 2 ? 'bg-gray-400/20 text-gray-300' :
                          site.rank === 3 ? 'bg-orange-500/20 text-orange-400' :
                          'bg-lunar-600/30 text-lunar-300'
                        }`}>
                          {site.rank}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-mono">{site.site_id}</td>
                      <td className="py-2.5 px-3 text-right font-mono text-isro-accent">
                        {(site.score * 100).toFixed(1)}%
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono">{site.lander_lat?.toFixed(4)}°</td>
                      <td className="py-2.5 px-3 text-right font-mono">{site.lander_lon?.toFixed(4)}°</td>
                      <td className="py-2.5 px-3 text-right font-mono">{site.traverse_m?.toLocaleString()} m</td>
                      <td className="py-2.5 px-3 text-right font-mono">{site.dsc_distance?.toLocaleString()} m</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Site detail panel */}
          <div className="glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Site Details</h3>
            {selectedSite ? (
              <div className="space-y-3">
                <div className="p-4 rounded-lg bg-isro-blue/10 border border-isro-blue/20">
                  <div className="text-2xl font-bold text-isro-accent font-mono">
                    {(selectedSite.score * 100).toFixed(1)}%
                  </div>
                  <div className="text-xs text-lunar-400 mt-1">Combined Safety Score</div>
                </div>

                {[
                  ['Coordinates', `${selectedSite.lander_lat?.toFixed(4)}°, ${selectedSite.lander_lon?.toFixed(4)}°`],
                  ['Ice Density', `${selectedSite.ice_density} pixels/km²`],
                  ['Proximity Score', `${(selectedSite.proximity_score * 100).toFixed(1)}%`],
                  ['DSC Distance', `${selectedSite.dsc_distance?.toLocaleString()} m`],
                  ['Traverse to DSC', `${selectedSite.traverse_m?.toLocaleString()} m`],
                  ['Drill Target', `${selectedSite.drill_lat?.toFixed(4)}°, ${selectedSite.drill_lon?.toFixed(4)}°`],
                ].map(([label, value]) => (
                  <div key={label} className="flex justify-between py-1.5 border-b border-lunar-600/15">
                    <span className="text-xs text-lunar-400">{label}</span>
                    <span className="text-xs font-mono text-white">{value}</span>
                  </div>
                ))}

                <div className="mt-4 p-3 rounded-lg bg-lunar-800/50">
                  <h4 className="text-[10px] text-lunar-400 font-semibold mb-2">SCORING WEIGHTS</h4>
                  <div className="space-y-1.5">
                    {([
                      ['Ice Density', 30, '#00aaff'],
                      ['DSC Proximity', 25, '#ff6600'],
                      ['Temperature', 15, '#ff0066'],
                      ['Slope', 15, '#ffcc00'],
                      ['Illumination', 15, '#00ff88'],
                    ] as [string, number, string][]).map(([label, weight, color]) => (
                      <div key={label} className="flex items-center gap-2">
                        <div className="w-16 text-[10px] text-lunar-300">{label}</div>
                        <div className="flex-1 h-1.5 bg-lunar-700 rounded-full overflow-hidden">
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${weight * 3}%`, backgroundColor: color }}
                          />
                        </div>
                        <span className="text-[10px] text-lunar-400 w-6 text-right">{weight}%</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-center py-12 text-lunar-400 text-sm">
                Click a landing site row to view details
              </div>
            )}
          </div>
        </div>

        {/* Hotspot clusters */}
        {hotspots.length > 0 && (
          <div className="mt-8 glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Ice Hotspot Clusters</h3>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
              {hotspots.map((hs: any, i: number) => (
                <div key={i} className="p-4 rounded-lg bg-lunar-800/50 border border-lunar-600/20">
                  <div className="flex items-center gap-2 mb-2">
                    <div className={`w-3 h-3 rounded-full ${i === 0 ? 'bg-yellow-400' : 'bg-lunar-400'}`} />
                    <span className="text-xs font-semibold text-white">Site {hs.site_id}</span>
                  </div>
                  <div className="text-2xl font-bold text-isro-accent font-mono">{hs.ice_pixels}</div>
                  <div className="text-[10px] text-lunar-400 mb-2">ice pixels</div>
                  <div className="space-y-1 text-[10px]">
                    <div className="flex justify-between">
                      <span className="text-lunar-400">Density</span>
                      <span className="text-white">{hs.density_per_km2}/km²</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-lunar-400">Mean CPR</span>
                      <span className="text-white">{hs.mean_cpr?.toFixed(3)}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-lunar-400">Mean DOP</span>
                      <span className="text-white">{hs.mean_dop?.toFixed(3)}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-lunar-400">Lat</span>
                      <span className="text-white">{hs.center_latitude?.toFixed(2)}°</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-lunar-400">Lon</span>
                      <span className="text-white">{hs.center_longitude?.toFixed(2)}°</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
