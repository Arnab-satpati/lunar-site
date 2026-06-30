'use client';

import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { fetchSummary, fetchReport, fetchCombinedStats, fetchAllResults } from '@/lib/api';

interface ScientificDashboardProps {
  selectedOrbit: string;
  stats: any;
}

export default function ScientificDashboard({ selectedOrbit, stats }: ScientificDashboardProps) {
  const [summary, setSummary] = useState<any>(null);
  const [report, setReport] = useState<any>(null);
  const [allResults, setAllResults] = useState<any[]>([]);

  useEffect(() => {
    if (!selectedOrbit) return;
    fetchSummary(selectedOrbit).then(setSummary).catch(() => {});
    fetchReport(selectedOrbit).then(setReport).catch(() => {});
    fetchAllResults().then(setAllResults).catch(() => {});
  }, [selectedOrbit]);

  const icePixels = summary ? parseInt(summary.ice_pixels || '0') : 0;
  const iceArea = summary ? parseFloat(summary.ice_area_km2 || '0') : 0;
  const volume = summary ? parseFloat(summary.estimated_volume_m3 || '0') : 0;
  const bestScore = summary ? parseFloat(summary.best_site_score || '0') : 0;
  const pixelSize = summary ? parseFloat(summary.pixel_size_m || '25') : 25;
  const cprThreshold = summary ? parseFloat(summary.cpr_threshold || '1.0') : 1.0;
  const dopThreshold = summary ? parseFloat(summary.dop_threshold || '0.13') : 0.13;

  const metricCards = [
    {
      label: 'Ice Volume Estimate',
      value: volume > 1e6 ? `${(volume / 1e6).toFixed(2)} M m³` : `${volume.toLocaleString()} m³`,
      icon: '🧊',
      color: '#00aaff',
      description: 'Based on 5m depth, 5% ice fraction',
    },
    {
      label: 'Candidate Ice Pixels',
      value: icePixels.toLocaleString(),
      icon: '📡',
      color: '#00ff88',
      description: `of ${(25279354).toLocaleString()} total pixels`,
    },
    {
      label: 'Ice Area',
      value: `${iceArea.toFixed(2)} km²`,
      icon: '📐',
      color: '#ff6600',
      description: `${pixelSize}m pixel resolution`,
    },
    {
      label: 'Best Landing Score',
      value: `${(bestScore * 100).toFixed(1)}%`,
      icon: '🎯',
      color: '#ffcc00',
      description: 'Multi-criteria weighted score',
    },
    {
      label: 'CPR Threshold',
      value: `> ${cprThreshold}`,
      icon: '📊',
      color: '#ff0066',
      description: 'Circular Polarization Ratio',
    },
    {
      label: 'DOP Threshold',
      value: `< ${dopThreshold}`,
      icon: '📈',
      color: '#cc66ff',
      description: 'Degree of Polarization',
    },
    {
      label: 'Traverse Distance',
      value: summary?.traverse_distance ? `${(parseFloat(summary.traverse_distance) / 1000).toFixed(1)} km` : '---',
      icon: '🚗',
      color: '#00cc88',
      description: 'Lander to drill site',
    },
    {
      label: 'Processing Mode',
      value: summary?.mode === 'full_pol_intensity_proxy' ? 'Proxy' : 'True Stokes',
      icon: '⚙️',
      color: '#8888cc',
      description: summary?.mode || '---',
    },
  ];

  return (
    <section className="py-20 px-6">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl font-bold text-white mb-2">Scientific Analysis Dashboard</h2>
          <p className="text-lunar-300 text-sm max-w-2xl mx-auto">
            Automated metrics from processing pipeline outputs
          </p>
        </div>

        {/* Metric cards grid */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-12">
          {metricCards.map((card, i) => (
            <motion.div
              key={card.label}
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.4, delay: i * 0.05 }}
              viewport={{ once: true }}
              className="metric-card glass-strong p-5 rounded-xl"
            >
              <div className="flex items-center gap-2 mb-3">
                <span className="text-lg">{card.icon}</span>
                <span className="text-[10px] text-lunar-400 font-semibold uppercase tracking-wider">
                  {card.label}
                </span>
              </div>
              <div className="text-2xl font-bold font-mono mb-1" style={{ color: card.color }}>
                {card.value}
              </div>
              <div className="text-[10px] text-lunar-400">{card.description}</div>
            </motion.div>
          ))}
        </div>

        {/* Orbit comparison */}
        {allResults.length > 1 && (
          <div className="glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Orbit Comparison</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-lunar-600/30">
                    <th className="text-left py-2 px-3 text-lunar-400 font-medium">Orbit</th>
                    <th className="text-left py-2 px-3 text-lunar-400 font-medium">Mode</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Ice Pixels</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Area (km²)</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Volume (m³)</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Best Score</th>
                    <th className="text-right py-2 px-3 text-lunar-400 font-medium">Traverse (m)</th>
                  </tr>
                </thead>
                <tbody>
                  {allResults.map((r, i) => (
                    <tr
                      key={i}
                      className={`border-b border-lunar-600/10 ${
                        r.orbit === selectedOrbit ? 'bg-isro-blue/10' : ''
                      }`}
                    >
                      <td className="py-2.5 px-3 text-white font-mono">
                        {r.orbit?.replace('orbit_', '').replace('_', ' ')}
                      </td>
                      <td className="py-2.5 px-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                          r.mode === 'true' ? 'bg-isro-blue/20 text-isro-accent' : 'bg-lunar-600/30 text-lunar-300'
                        }`}>
                          {r.mode === 'true' ? 'TRUE STOKES' : 'PROXY'}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-white">
                        {parseInt(r.ice_pixels || '0').toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-white">
                        {parseFloat(r.ice_area_km2 || '0').toFixed(2)}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-white">
                        {parseInt(r.estimated_volume_m3 || '0').toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-isro-accent">
                        {r.best_site_score ? `${(parseFloat(r.best_site_score) * 100).toFixed(1)}%` : '---'}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-white">
                        {r.traverse_distance_m ? parseFloat(r.traverse_distance_m).toLocaleString() : '---'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Scene coverage info */}
        {report?.scene_bounds && (
          <div className="mt-8 glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Scene Coverage</h3>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              {[
                ['North', `${report.scene_bounds.north}°`],
                ['South', `${report.scene_bounds.south}°`],
                ['West', `${report.scene_bounds.west}°`],
                ['East', `${report.scene_bounds.east}°`],
              ].map(([label, value]) => (
                <div key={label} className="p-3 rounded-lg bg-lunar-800/50 text-center">
                  <div className="text-xs text-lunar-400 mb-1">{label}</div>
                  <div className="text-sm font-mono text-white">{value}</div>
                </div>
              ))}
            </div>
            <div className="mt-4 grid grid-cols-3 gap-4 text-center">
              <div className="p-3 rounded-lg bg-lunar-800/50">
                <div className="text-xs text-lunar-400 mb-1">Raster Size</div>
                <div className="text-sm font-mono text-white">3998 × 6323</div>
              </div>
              <div className="p-3 rounded-lg bg-lunar-800/50">
                <div className="text-xs text-lunar-400 mb-1">Total Pixels</div>
                <div className="text-sm font-mono text-white">25.28M</div>
              </div>
              <div className="p-3 rounded-lg bg-lunar-800/50">
                <div className="text-xs text-lunar-400 mb-1">Pixel Size</div>
                <div className="text-sm font-mono text-white">25m × 25m</div>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
