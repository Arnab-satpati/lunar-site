'use client';

import { useState } from 'react';
import { motion } from 'framer-motion';

const PIPELINE_STEPS = [
  {
    id: 1,
    title: 'Chandrayaan-2 DFSAR',
    subtitle: 'PRADAN Portal',
    description: 'Dual Frequency SAR raw data (HH, HV, VH, VV) + SLI complex',
    icon: '🛰️',
    color: '#0066cc',
    details: [
      'SRI calibrated intensities',
      'SLI complex S-matrix',
      'Incidence angle',
      'Data quality mask',
      'Geometry CSVs',
    ],
  },
  {
    id: 2,
    title: 'Calibration',
    subtitle: 'Radiometric',
    description: 'Apply radiometric calibration and data quality masking',
    icon: '⚙️',
    color: '#0088cc',
    details: [
      'Apply SRI calibration',
      'Mask invalid pixels',
      'Incidence angle normalization',
    ],
  },
  {
    id: 3,
    title: 'Polarimetric Processing',
    subtitle: 'Stokes Parameters',
    description: 'Compute Stokes parameters S1-S4 from SLI complex data',
    icon: '🔬',
    color: '#00aacc',
    details: [
      'S1 = |HH|² + |VV|²',
      'S2 = |HH|² - |VV|²',
      'S3 = 2·Re(HH·VV*)',
      'S4 = 2·Im(HH·VV*)',
      '5×5 multi-looking',
    ],
  },
  {
    id: 4,
    title: 'CPR Calculation',
    subtitle: 'Circular Polarization Ratio',
    description: 'Compute CPR from Stokes parameters for ice detection',
    icon: '📊',
    color: '#00ccaa',
    details: [
      'CPR = (S1 - S2) / (S1 + S2)',
      'Threshold: CPR > 1.0',
      'Clamped to 2.0 max',
      'Identifies volume scattering',
    ],
  },
  {
    id: 5,
    title: 'DOP Calculation',
    subtitle: 'Degree of Polarization',
    description: 'Compute DOP to identify depolarization from subsurface layers',
    icon: '📈',
    color: '#00cc88',
    details: [
      'DOP = √(S2² + S3² + S4²) / S1',
      'Threshold: DOP < 0.13',
      'Low DOP = depolarization',
      'Consistent with ice layer',
    ],
  },
  {
    id: 6,
    title: 'Terrain Analysis',
    subtitle: 'DEM & Slope',
    description: 'Extract slope, roughness, and surface characteristics',
    icon: '🏔️',
    color: '#44cc44',
    details: [
      'LOLA DEM loading',
      'Slope computation',
      'Surface roughness',
      'Candidate filtering (slope < 15°)',
    ],
  },
  {
    id: 7,
    title: 'Hazard Mapping',
    subtitle: 'Safety Assessment',
    description: 'Identify hazardous terrain for landing and traverse',
    icon: '⚠️',
    color: '#ccaa00',
    details: [
      'Slope hazard map',
      'Boulder detection',
      'Illumination map',
      'Combined hazard score',
    ],
  },
  {
    id: 8,
    title: 'MCDA',
    subtitle: 'Multi-Criteria Decision Analysis',
    description: 'Weighted scoring: ice 30%, DSC 25%, temp 15%, slope 15%, illum 15%',
    icon: '🎯',
    color: '#cc6600',
    details: [
      'Ice density weight: 30%',
      'DSC proximity weight: 25%',
      'Temperature weight: 15%',
      'Slope weight: 15%',
      'Illumination weight: 15%',
    ],
  },
  {
    id: 9,
    title: 'Landing Site Selection',
    subtitle: 'Optimization',
    description: 'Rank candidate sites by combined safety and science score',
    icon: '🛬',
    color: '#cc4400',
    details: [
      'Top-5 hotspot clustering',
      'Multi-criteria scoring',
      'DSC proximity ranking',
      'Lander-drill site pairing',
    ],
  },
  {
    id: 10,
    title: 'Rover Path Planning',
    subtitle: 'A* Algorithm',
    description: 'Optimal traverse from lander to DSC with hazard avoidance',
    icon: '🚗',
    color: '#cc0044',
    details: [
      'A* pathfinding',
      'Slope + illumination cost',
      'Hazard avoidance',
      'Waypoint generation',
    ],
  },
  {
    id: 11,
    title: 'Ice Volume Estimation',
    subtitle: 'Quantification',
    description: 'Estimate ice volume in DSC using area × depth × fraction',
    icon: '🧊',
    color: '#cc0088',
    details: [
      'Area from pixel count',
      'Assumed depth: 5m',
      'Ice fraction: 5%',
      'DSC-specific estimate',
    ],
  },
];

export default function PipelineViz() {
  const [expandedStep, setExpandedStep] = useState<number | null>(null);

  return (
    <section className="py-20 px-6">
      <div className="max-w-6xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl font-bold text-white mb-2">Processing Pipeline</h2>
          <p className="text-lunar-300 text-sm max-w-2xl mx-auto">
            End-to-end workflow from raw radar data to landing site recommendations
          </p>
        </div>

        <div className="relative">
          {/* Vertical line */}
          <div className="absolute left-8 top-0 bottom-0 w-px bg-gradient-to-b from-isro-blue/50 via-isro-accent/30 to-transparent" />

          <div className="space-y-4">
            {PIPELINE_STEPS.map((step, i) => (
              <motion.div
                key={step.id}
                initial={{ opacity: 0, x: -20 }}
                whileInView={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.3, delay: i * 0.05 }}
                viewport={{ once: true }}
              >
                <button
                  onClick={() => setExpandedStep(expandedStep === step.id ? null : step.id)}
                  className="w-full text-left pipeline-node glass-strong p-5 rounded-xl flex items-start gap-4 hover:border-lunar-500/40 transition-all"
                >
                  {/* Node dot */}
                  <div className="relative flex-shrink-0">
                    <div
                      className="w-10 h-10 rounded-full flex items-center justify-center text-lg"
                      style={{ backgroundColor: `${step.color}20`, border: `2px solid ${step.color}40` }}
                    >
                      {step.icon}
                    </div>
                    {expandedStep === step.id && (
                      <div
                        className="absolute -inset-1 rounded-full animate-ping opacity-20"
                        style={{ backgroundColor: step.color }}
                      />
                    )}
                  </div>

                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-[10px] font-mono text-lunar-400">STEP {step.id}</span>
                      <span className="text-xs font-semibold text-white">{step.title}</span>
                    </div>
                    <div className="text-[11px] text-lunar-300 mt-0.5">{step.subtitle}</div>
                    <div className="text-xs text-lunar-400 mt-1">{step.description}</div>
                  </div>

                  <span className={`text-lunar-400 text-xs transition-transform ${expandedStep === step.id ? 'rotate-180' : ''}`}>
                    ▼
                  </span>
                </button>

                {/* Expanded details */}
                {expandedStep === step.id && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: 'auto', opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    className="ml-14 mt-2 glass p-4 rounded-lg"
                  >
                    <ul className="space-y-1.5">
                      {step.details.map((detail, j) => (
                        <li key={j} className="flex items-center gap-2 text-xs">
                          <div className="w-1 h-1 rounded-full" style={{ backgroundColor: step.color }} />
                          <span className="text-lunar-200 font-mono">{detail}</span>
                        </li>
                      ))}
                    </ul>
                  </motion.div>
                )}

                {/* Arrow to next */}
                {i < PIPELINE_STEPS.length - 1 && (
                  <div className="ml-8 py-1 text-center">
                    <span className="text-lunar-500 text-xs">↓</span>
                  </div>
                )}
              </motion.div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
