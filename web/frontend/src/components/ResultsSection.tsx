'use client';

import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { fetchReport, fetchSummary, fetchCombinedStats } from '@/lib/api';

interface ResultsSectionProps {
  selectedOrbit: string;
  stats: any;
}

export default function ResultsSection({ selectedOrbit, stats }: ResultsSectionProps) {
  const [report, setReport] = useState<any>(null);
  const [summary, setSummary] = useState<any>(null);
  const [allStats, setAllStats] = useState<any>(null);

  useEffect(() => {
    if (!selectedOrbit) return;
    fetchReport(selectedOrbit).then(setReport).catch(() => {});
    fetchSummary(selectedOrbit).then(setSummary).catch(() => {});
    fetchCombinedStats().then(setAllStats).catch(() => {});
  }, [selectedOrbit]);

  return (
    <section className="py-20 px-6">
      <div className="max-w-5xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl font-bold text-white mb-2">Mission Results</h2>
          <p className="text-lunar-300 text-sm max-w-2xl mx-auto">
            Summary of detection, landing site, and traverse analysis
          </p>
        </div>

        {/* Executive summary card */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          className="glass-strong p-8 rounded-2xl mb-8"
        >
          <div className="flex items-center gap-3 mb-6">
            <div className="w-10 h-10 rounded-full bg-isro-blue/20 flex items-center justify-center">
              <span className="text-isro-accent text-lg">📋</span>
            </div>
            <div>
              <h3 className="text-xl font-bold text-white">Executive Summary</h3>
              <p className="text-xs text-lunar-400">Chandrayaan-2 DFSAR Ice Detection Analysis</p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
            <div className="space-y-4">
              <h4 className="text-sm font-semibold text-isro-accent">Selected Landing Site</h4>
              {report?.scored_sites?.[0] && (
                <div className="p-4 rounded-lg bg-lunar-800/50 space-y-2">
                  <div className="flex justify-between">
                    <span className="text-xs text-lunar-400">Coordinates</span>
                    <span className="text-xs font-mono text-white">
                      {report.scored_sites[0].lander_lat?.toFixed(4)}°, {report.scored_sites[0].lander_lon?.toFixed(4)}°
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-xs text-lunar-400">Safety Score</span>
                    <span className="text-xs font-mono text-isro-accent">
                      {report.scored_sites[0].score ? `${(report.scored_sites[0].score * 100).toFixed(1)}%` : '---'}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-xs text-lunar-400">DSC Distance</span>
                    <span className="text-xs font-mono text-white">
                      {report.scored_sites[0].dsc_distance?.toLocaleString()} m
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-xs text-lunar-400">Traverse to DSC</span>
                    <span className="text-xs font-mono text-white">
                      {report.scored_sites[0].traverse_m?.toLocaleString()} m
                    </span>
                  </div>
                </div>
              )}
            </div>

            <div className="space-y-4">
              <h4 className="text-sm font-semibold text-isro-accent">Rover Traverse</h4>
              <div className="p-4 rounded-lg bg-lunar-800/50 space-y-2">
                {[
                  ['One-Way Distance', report?.traverse_distance?.[0] ? `${parseInt(report.traverse_distance[0].replace(/,/g, '')).toLocaleString()} m` : '---'],
                  ['Round-Trip', report?.round_trip?.[0] ? `${parseInt(report.round_trip[0].replace(/,/g, '')).toLocaleString()} m` : '---'],
                  ['Waypoints', report?.waypoints?.[0] || '---'],
                  ['Drill Depth', '5.0 m'],
                ].map(([label, value]) => (
                  <div key={label} className="flex justify-between">
                    <span className="text-xs text-lunar-400">{label}</span>
                    <span className="text-xs font-mono text-white">{value}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </motion.div>

        {/* Ice volume and detection */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-8 mb-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="glass-strong p-6 rounded-2xl"
          >
            <h3 className="text-lg font-semibold text-white mb-4">Ice Volume Estimate</h3>
            <div className="text-center py-6">
              <div className="text-5xl font-bold font-mono text-ice-high mb-2">
                {allStats?.total_volume_m3
                  ? `${(allStats.total_volume_m3 / 1e6).toFixed(2)}`
                  : summary?.estimated_volume_m3
                  ? `${(parseFloat(summary.estimated_volume_m3) / 1e6).toFixed(2)}`
                  : '---'}
              </div>
              <div className="text-sm text-lunar-300">Million cubic meters</div>
            </div>
            <div className="space-y-2 text-xs">
              <div className="flex justify-between py-1 border-b border-lunar-600/15">
                <span className="text-lunar-400">Total ice area</span>
                <span className="text-white font-mono">{allStats?.total_area_km2 || summary?.ice_area_km2 || '---'} km²</span>
              </div>
              <div className="flex justify-between py-1 border-b border-lunar-600/15">
                <span className="text-lunar-400">Assumed depth</span>
                <span className="text-white font-mono">5.0 m</span>
              </div>
              <div className="flex justify-between py-1 border-b border-lunar-600/15">
                <span className="text-lunar-400">Ice fraction</span>
                <span className="text-white font-mono">5%</span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-lunar-400">Total candidate pixels</span>
                <span className="text-white font-mono">{allStats?.total_ice_pixels?.toLocaleString() || '---'}</span>
              </div>
            </div>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="glass-strong p-6 rounded-2xl"
          >
            <h3 className="text-lg font-semibold text-white mb-4">Scientific Summary</h3>
            <div className="space-y-4 text-sm text-lunar-200 leading-relaxed">
              <p>
                Analysis of Chandrayaan-2 DFSAR data covering the lunar south pole region
                identified <span className="text-isro-accent font-semibold">
                  {allStats?.total_ice_pixels?.toLocaleString() || '---'} candidate ice pixels</span> across
                <span className="text-isro-accent font-semibold"> {allStats?.total_area_km2 || '---'} km²</span> using
                CPR &gt; 1.0 and DOP &lt; 0.13 thresholds.
              </p>
              <p>
                The combination of high circular polarization ratio (CPR) and low degree of
                polarization (DOP) indicates volume scattering from a subsurface dielectric
                layer, consistent with water ice deposits in permanently shadowed regions.
              </p>
              <p>
                Diviner thermal data confirms cold-trap conditions (T &lt; 110K) at
                ice detection locations, providing independent thermal validation of radar
                detections.
              </p>
              <p>
                Multi-criteria optimization identified optimal landing sites near known
                Doubly Shadowed Craters, enabling rover traverse planning for subsurface
                sampling.
              </p>
            </div>
          </motion.div>
        </div>

        {/* Processing statistics */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          className="glass-strong p-6 rounded-2xl"
        >
          <h3 className="text-lg font-semibold text-white mb-4">Processing Statistics</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {[
              ['Raster Size', '3998 × 6323 pixels'],
              ['Total Pixels', '25,279,354'],
              ['Pixel Resolution', '25m × 25m'],
              ['Pixel Area', '625 m²'],
              ['CPR Range', report?.cpr_range || '0 - 2.0'],
              ['DOP Range', report?.dop_range || '0 - 1.0'],
              ['Scene Lat', '-83.49° to -87.84°'],
              ['Scene Lon', '-32.79° to +65.87°'],
            ].map(([label, value]) => (
              <div key={label} className="p-3 rounded-lg bg-lunar-800/50 text-center">
                <div className="text-[10px] text-lunar-400 mb-1">{label}</div>
                <div className="text-xs font-mono text-white">{value}</div>
              </div>
            ))}
          </div>
        </motion.div>

        {/* Technologies */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          className="mt-8 glass-strong p-6 rounded-2xl"
        >
          <h3 className="text-lg font-semibold text-white mb-4">Technologies</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {[
              { category: 'Data Source', items: ['Chandrayaan-2 DFSAR', 'PRADAN Portal'] },
              { category: 'Processing', items: ['Python 3.10+', 'NumPy', 'Rasterio', 'SciPy'] },
              { category: 'Analysis', items: ['Stokes Parameters', 'A* Pathfinding', 'MCDA'] },
              { category: 'Visualization', items: ['Next.js', 'OpenLayers', 'Framer Motion', 'Tailwind'] },
            ].map((tech) => (
              <div key={tech.category} className="p-4 rounded-lg bg-lunar-800/50">
                <div className="text-xs font-semibold text-isro-accent mb-2">{tech.category}</div>
                <div className="space-y-1">
                  {tech.items.map((item) => (
                    <div key={item} className="text-[11px] text-lunar-300">{item}</div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </motion.div>
      </div>
    </section>
  );
}
