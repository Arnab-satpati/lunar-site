'use client';

import { useEffect, useState, useRef } from 'react';
import { motion } from 'framer-motion';
import { fetchReport, getOrbitFileUrl } from '@/lib/api';

interface RoverTraverseProps {
  selectedOrbit: string;
}

export default function RoverTraverse({ selectedOrbit }: RoverTraverseProps) {
  const [report, setReport] = useState<any>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const [roverPos, setRoverPos] = useState({ x: 10, y: 50 });
  const animRef = useRef<number | null>(null);

  useEffect(() => {
    if (!selectedOrbit) return;
    fetchReport(selectedOrbit).then(setReport).catch(() => {});
  }, [selectedOrbit]);

  const traverseDistance = report?.traverse_distance ? parseInt(report.traverse_distance[0]?.replace(/,/g, '') || '0') : 0;
  const roundTrip = report?.round_trip ? parseInt(report.round_trip[0]?.replace(/,/g, '') || '0') : 0;
  const waypoints = report?.waypoints ? parseInt(report.waypoints[0] || '0') : 0;
  const estimatedTime = (traverseDistance / 200).toFixed(1); // ~200m/hr rover speed

  // Elevation profile data (simulated from traverse)
  const elevationProfile = Array.from({ length: 100 }, (_, i) => {
    const t = i / 100;
    const base = -5000 + t * 2000;
    const noise = Math.sin(t * 15) * 200 + Math.cos(t * 8) * 150;
    return base + noise;
  });

  useEffect(() => {
    if (!isPlaying) {
      if (animRef.current) cancelAnimationFrame(animRef.current);
      return;
    }

    let start: number | null = null;
    const duration = 5000;

    function animate(timestamp: number) {
      if (!start) start = timestamp;
      const elapsed = timestamp - start;
      const p = Math.min(elapsed / duration, 1);
      setProgress(p);

      // Update rover position along simulated path
      const pathX = 10 + p * 80;
      const pathY = 50 + Math.sin(p * Math.PI * 3) * 15;
      setRoverPos({ x: pathX, y: pathY });

      if (p < 1) {
        animRef.current = requestAnimationFrame(animate);
      } else {
        setIsPlaying(false);
      }
    }

    animRef.current = requestAnimationFrame(animate);
    return () => {
      if (animRef.current) cancelAnimationFrame(animRef.current);
    };
  }, [isPlaying]);

  return (
    <section className="py-20 px-6">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl font-bold text-white mb-2">Rover Traverse Planning</h2>
          <p className="text-lunar-300 text-sm max-w-2xl mx-auto">
            A* pathfinding with slope and illumination cost weighting
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Traverse map */}
          <div className="lg:col-span-2 glass-strong p-6 rounded-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-white">Traverse Route</h3>
              <button
                onClick={() => { setProgress(0); setIsPlaying(!isPlaying); }}
                className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                  isPlaying
                    ? 'bg-red-500/20 text-red-400 border border-red-500/30'
                    : 'bg-isro-blue/20 text-isro-accent border border-isro-blue/30 hover:bg-isro-blue/30'
                }`}
              >
                {isPlaying ? 'Stop' : progress > 0 ? 'Replay' : 'Play Simulation'}
              </button>
            </div>

            {selectedOrbit && (
              <div className="relative rounded-lg overflow-hidden border border-lunar-600/30">
                <img
                  src={getOrbitFileUrl(selectedOrbit, '06_rover_traverse_map.png')}
                  alt="Rover Traverse Map"
                  className="w-full h-auto"
                  loading="lazy"
                />
                
                {/* Animated rover dot */}
                {progress > 0 && (
                  <div
                    className="absolute w-3 h-3 rounded-full bg-green-400 border-2 border-white shadow-lg shadow-green-400/50"
                    style={{
                      left: `${roverPos.x}%`,
                      top: `${roverPos.y}%`,
                      transform: 'translate(-50%, -50%)',
                      transition: 'all 0.1s linear',
                    }}
                  />
                )}

                {/* Progress bar */}
                <div className="absolute bottom-0 left-0 right-0 h-1 bg-lunar-800/80">
                  <div
                    className="h-full bg-isro-accent transition-all duration-100"
                    style={{ width: `${progress * 100}%` }}
                  />
                </div>
              </div>
            )}

            {/* Elevation profile */}
            <div className="mt-4">
              <h4 className="text-xs text-lunar-400 mb-2 font-semibold">ELEVATION PROFILE</h4>
              <div className="h-32 bg-lunar-800/50 rounded-lg overflow-hidden relative">
                <svg viewBox="0 0 400 120" className="w-full h-full" preserveAspectRatio="none">
                  {/* Grid lines */}
                  {[0, 30, 60, 90].map((y) => (
                    <line key={y} x1="0" y1={y} x2="400" y2={y} stroke="#2a2a44" strokeWidth="0.5" />
                  ))}
                  
                  {/* Profile line */}
                  <polyline
                    points={elevationProfile.map((e, i) => {
                      const x = (i / 100) * 400;
                      const y = 120 - ((e + 5000) / 2500) * 120;
                      return `${x},${y}`;
                    }).join(' ')}
                    fill="none"
                    stroke="#00aaff"
                    strokeWidth="2"
                    opacity="0.8"
                  />
                  
                  {/* Fill under curve */}
                  <polygon
                    points={[
                      '0,120',
                      ...elevationProfile.map((e, i) => {
                        const x = (i / 100) * 400;
                        const y = 120 - ((e + 5000) / 2500) * 120;
                        return `${x},${y}`;
                      }),
                      '400,120',
                    ].join(' ')}
                    fill="url(#elevGrad)"
                    opacity="0.3"
                  />
                  
                  <defs>
                    <linearGradient id="elevGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#00aaff" />
                      <stop offset="100%" stopColor="transparent" />
                    </linearGradient>
                  </defs>
                  
                  {/* Rover position marker */}
                  {progress > 0 && (
                    <circle
                      cx={progress * 400}
                      cy={120 - ((elevationProfile[Math.floor(progress * 99)] + 5000) / 2500) * 120}
                      r="4"
                      fill="#00ff88"
                      stroke="white"
                      strokeWidth="2"
                    />
                  )}
                </svg>
                <div className="absolute bottom-1 left-2 text-[10px] text-lunar-400">
                  Start: Lander ({report?.lander_lat?.[0]?.toFixed(2)}°, {report?.lander_lon?.[0]?.toFixed(2)}°)
                </div>
                <div className="absolute bottom-1 right-2 text-[10px] text-lunar-400">
                  End: Drill Site ({report?.drill_lat?.[0]?.toFixed(2)}°, {report?.drill_lon?.[0]?.toFixed(2)}°)
                </div>
              </div>
            </div>
          </div>

          {/* Traverse stats */}
          <div className="glass-strong p-6 rounded-2xl">
            <h3 className="text-lg font-semibold text-white mb-4">Traverse Statistics</h3>
            
            <div className="space-y-3">
              {[
                ['Total Distance', traverseDistance ? `${(traverseDistance / 1000).toFixed(1)} km` : '---', '📏'],
                ['Round Trip', roundTrip ? `${(roundTrip / 1000).toFixed(1)} km` : '---', '🔄'],
                ['Est. Time', `${estimatedTime} hrs`, '⏱️'],
                ['Waypoints', waypoints.toLocaleString(), '📍'],
                ['Rover Speed', '~200 m/hr', '🚀'],
                ['Drill Depth', '5.0 m', '⛏️'],
              ].map(([label, value, icon]) => (
                <div key={label} className="flex items-center justify-between py-2 border-b border-lunar-600/15">
                  <span className="text-xs text-lunar-400">{label}</span>
                  <span className="text-sm font-mono text-white">{value}</span>
                </div>
              ))}
            </div>

            {/* Hazard avoidance info */}
            <div className="mt-6 p-3 rounded-lg bg-lunar-800/50">
              <h4 className="text-[10px] text-lunar-400 font-semibold mb-2">HAZARD AVOIDANCE</h4>
              <div className="space-y-2 text-[11px]">
                <div className="flex justify-between">
                  <span className="text-lunar-300">Slope limit</span>
                  <span className="text-white">&lt; 15°</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-300">Cost factors</span>
                  <span className="text-white">Slope + Illumination</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-300">Algorithm</span>
                  <span className="text-white">A* Search</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-300">Target</span>
                  <span className="text-isro-accent">DSC H1</span>
                </div>
              </div>
            </div>

            {/* Energy estimate */}
            <div className="mt-4 p-3 rounded-lg bg-lunar-800/50">
              <h4 className="text-[10px] text-lunar-400 font-semibold mb-2">ENERGY ESTIMATE</h4>
              <div className="space-y-2 text-[11px]">
                <div className="flex justify-between">
                  <span className="text-lunar-300">Power draw</span>
                  <span className="text-white">~150 W avg</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-300">Battery cap</span>
                  <span className="text-white">2.4 kWh</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-300">Solar visibility</span>
                  <span className="text-green-400">Intermittent</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-lunar-300">Charging</span>
                  <span className="text-white">~100 W peak</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
