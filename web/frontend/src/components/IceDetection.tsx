'use client';

import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { fetchReport, fetchIceLocations, getOrbitFileUrl } from '@/lib/api';

interface IceDetectionProps {
  selectedOrbit: string;
}

export default function IceDetection({ selectedOrbit }: IceDetectionProps) {
  const [report, setReport] = useState<any>(null);
  const [iceLocations, setIceLocations] = useState<any[]>([]);
  const [thresholds, setThresholds] = useState({ cpr: 1.0, dop: 0.13 });

  useEffect(() => {
    if (!selectedOrbit) return;
    fetchReport(selectedOrbit).then(setReport).catch(() => {});
    fetchIceLocations(selectedOrbit, 200).then(setIceLocations).catch(() => {});
  }, [selectedOrbit]);

  const icePixels = report?.ice_pixels ? parseInt(report.ice_pixels[0]?.replace(/,/g, '') || '0') : 0;
  const totalPixels = report?.total_pixels ? parseInt(report.total_pixels?.replace(/,/g, '') || '0') : 0;

  return (
    <section className="py-20 px-6">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl font-bold text-white mb-2">Ice Detection Analysis</h2>
          <p className="text-lunar-300 text-sm max-w-2xl mx-auto">
            CPR &gt; 1.0 combined with DOP &lt; 0.13 indicates volume scattering from subsurface ice
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          {/* Detection visualization */}
          <div className="glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Radar Detection Criteria</h3>
            
            {/* Threshold controls */}
            <div className="grid grid-cols-2 gap-4 mb-6">
              <div>
                <label className="text-xs text-lunar-400 block mb-1">CPR Threshold</label>
                <div className="flex items-center gap-2">
                  <input
                    type="range"
                    min="0.5"
                    max="2.0"
                    step="0.05"
                    value={thresholds.cpr}
                    onChange={(e) => setThresholds((p) => ({ ...p, cpr: parseFloat(e.target.value) }))}
                    className="flex-1 accent-isro-blue"
                  />
                  <span className="text-sm font-mono text-isro-accent w-12 text-right">
                    &gt; {thresholds.cpr.toFixed(2)}
                  </span>
                </div>
              </div>
              <div>
                <label className="text-xs text-lunar-400 block mb-1">DOP Threshold</label>
                <div className="flex items-center gap-2">
                  <input
                    type="range"
                    min="0.05"
                    max="0.30"
                    step="0.01"
                    value={thresholds.dop}
                    onChange={(e) => setThresholds((p) => ({ ...p, dop: parseFloat(e.target.value) }))}
                    className="flex-1 accent-isro-blue"
                  />
                  <span className="text-sm font-mono text-isro-accent w-12 text-right">
                    &lt; {thresholds.dop.toFixed(2)}
                  </span>
                </div>
              </div>
            </div>

            {/* Detection map image */}
            {selectedOrbit && (
              <div className="relative rounded-lg overflow-hidden border border-lunar-600/30">
                <img
                  src={getOrbitFileUrl(selectedOrbit, '03_ice_probability_classes.png')}
                  alt="Ice Probability Classes"
                  className="w-full h-auto"
                  loading="lazy"
                />
                <div className="absolute bottom-2 right-2 glass px-2 py-1 text-[10px] font-mono text-lunar-200">
                  {icePixels.toLocaleString()} ice pixels / {(totalPixels / 1e6).toFixed(1)}M total
                </div>
              </div>
            )}
          </div>

          {/* Detection details */}
          <div className="glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Detection Results</h3>

            {/* Legend */}
            <div className="mb-6 p-4 rounded-lg bg-lunar-800/50">
              <h4 className="text-xs text-lunar-400 mb-3 font-semibold">CLASSIFICATION LEGEND</h4>
              <div className="grid grid-cols-2 gap-2">
                <div className="flex items-center gap-2">
                  <div className="w-4 h-4 rounded" style={{ backgroundColor: '#00aaff' }} />
                  <span className="text-xs text-lunar-100">High Probability Ice</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-4 h-4 rounded" style={{ backgroundColor: '#ffcc00' }} />
                  <span className="text-xs text-lunar-100">Moderate Probability</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-4 h-4 rounded" style={{ backgroundColor: '#ff4444' }} />
                  <span className="text-xs text-lunar-100">Unsafe / High Slope</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-4 h-4 rounded" style={{ backgroundColor: '#444444' }} />
                  <span className="text-xs text-lunar-100">Unknown / No Data</span>
                </div>
              </div>
            </div>

            {/* Key metrics */}
            <div className="space-y-3">
              {[
                ['Ice Candidates', icePixels.toLocaleString(), 'text-ice-high'],
                ['Detection Method', report?.detection_method || '---', 'text-white'],
                ['CPR Threshold', `> ${thresholds.cpr}`, 'text-isro-accent'],
                ['DOP Threshold', `< ${thresholds.dop}`, 'text-isro-accent'],
                ['Mean CPR (candidates)', report?.mean_cpr_candidates?.[0] || '---', 'text-white'],
                ['Mean DOP (candidates)', report?.mean_dop_candidates?.[0] || '---', 'text-white'],
                ['Estimated Area', report?.ice_area_km2 ? `${report.ice_area_km2[0]} km²` : '---', 'text-white'],
              ].map(([label, value, cls]) => (
                <div key={label} className="flex justify-between items-center py-2 border-b border-lunar-600/20">
                  <span className="text-xs text-lunar-400">{label}</span>
                  <span className={`text-sm font-mono ${cls}`}>{value}</span>
                </div>
              ))}
            </div>

            {/* Ice scatter plot */}
            {iceLocations.length > 0 && (
              <div className="mt-6">
                <h4 className="text-xs text-lunar-400 mb-2 font-semibold">CPR vs DOP DISTRIBUTION</h4>
                <div className="relative h-48 bg-lunar-800/50 rounded-lg overflow-hidden">
                  <svg viewBox="0 0 300 200" className="w-full h-full">
                    {/* Axes */}
                    <line x1="40" y1="180" x2="290" y2="180" stroke="#3a3a5c" strokeWidth="1" />
                    <line x1="40" y1="10" x2="40" y2="180" stroke="#3a3a5c" strokeWidth="1" />
                    <text x="165" y="198" fill="#8888aa" fontSize="8" textAnchor="middle">CPR</text>
                    <text x="10" y="95" fill="#8888aa" fontSize="8" textAnchor="middle" transform="rotate(-90, 10, 95)">DOP</text>
                    
                    {/* Threshold lines */}
                    <line x1={40 + (thresholds.cpr / 2) * 250} y1="10" x2={40 + (thresholds.cpr / 2) * 250} y2="180" stroke="#00aaff" strokeWidth="1" strokeDasharray="4,4" opacity="0.5" />
                    <line x1="40" y1={180 - (thresholds.dop / 0.3) * 170} x2="290" y2={180 - (thresholds.dop / 0.3) * 170} stroke="#00aaff" strokeWidth="1" strokeDasharray="4,4" opacity="0.5" />
                    
                    {/* Points */}
                    {iceLocations.slice(0, 200).map((loc, i) => {
                      const x = 40 + (Math.min(loc.cpr, 2) / 2) * 250;
                      const y = 180 - (Math.min(loc.dop, 0.3) / 0.3) * 170;
                      const isIce = loc.cpr > thresholds.cpr && loc.dop < thresholds.dop;
                      return (
                        <circle
                          key={i}
                          cx={x}
                          cy={y}
                          r={2}
                          fill={isIce ? '#00aaff' : '#ff6644'}
                          opacity={0.6}
                        />
                      );
                    })}
                  </svg>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
