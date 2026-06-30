'use client';

import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';

interface HeroSectionProps {
  stats: any;
  onExplore: () => void;
}

export default function HeroSection({ stats, onExplore }: HeroSectionProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [mousePos, setMousePos] = useState({ x: 0, y: 0 });

  useEffect(() => {
    const cvs = canvasRef.current!;
    const ctx = cvs.getContext('2d')!;

    cvs.width = window.innerWidth;
    cvs.height = window.innerHeight;

    const stars: { x: number; y: number; r: number; a: number; speed: number }[] = [];
    for (let i = 0; i < 300; i++) {
      stars.push({
        x: Math.random() * cvs.width,
        y: Math.random() * cvs.height,
        r: Math.random() * 1.5 + 0.3,
        a: Math.random() * 0.8 + 0.2,
        speed: Math.random() * 0.3 + 0.05,
      });
    }

    let frame = 0;
    let animId: number;

    function draw() {
      ctx.fillStyle = '#0a0a0f';
      ctx.fillRect(0, 0, cvs.width, cvs.height);

      stars.forEach((s) => {
        const flicker = Math.sin(frame * s.speed * 0.02) * 0.3 + 0.7;
        ctx.beginPath();
        ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(180, 190, 220, ${s.a * flicker})`;
        ctx.fill();
      });

      const cx = cvs.width * 0.5;
      const cy = cvs.height * 0.45;
      const moonR = Math.min(cvs.width, cvs.height) * 0.18;

      const glow = ctx.createRadialGradient(cx, cy, moonR * 0.8, cx, cy, moonR * 2);
      glow.addColorStop(0, 'rgba(0, 102, 204, 0.08)');
      glow.addColorStop(0.5, 'rgba(0, 102, 204, 0.03)');
      glow.addColorStop(1, 'transparent');
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, cvs.width, cvs.height);

      const moonGrad = ctx.createRadialGradient(cx - moonR * 0.3, cy - moonR * 0.3, 0, cx, cy, moonR);
      moonGrad.addColorStop(0, '#3a3a4a');
      moonGrad.addColorStop(0.5, '#2a2a38');
      moonGrad.addColorStop(1, '#1a1a28');
      ctx.beginPath();
      ctx.arc(cx, cy, moonR, 0, Math.PI * 2);
      ctx.fillStyle = moonGrad;
      ctx.fill();

      const craters = [
        { x: -0.2, y: -0.15, r: 0.08 },
        { x: 0.15, y: 0.1, r: 0.06 },
        { x: -0.1, y: 0.2, r: 0.1 },
        { x: 0.25, y: -0.2, r: 0.05 },
        { x: -0.3, y: 0.05, r: 0.04 },
        { x: 0.05, y: -0.3, r: 0.07 },
        { x: 0.3, y: 0.25, r: 0.03 },
      ];
      craters.forEach((c) => {
        const craterGrad = ctx.createRadialGradient(
          cx + c.x * moonR, cy + c.y * moonR, 0,
          cx + c.x * moonR, cy + c.y * moonR, c.r * moonR
        );
        craterGrad.addColorStop(0, 'rgba(10, 10, 15, 0.6)');
        craterGrad.addColorStop(1, 'rgba(20, 20, 30, 0.3)');
        ctx.beginPath();
        ctx.arc(cx + c.x * moonR, cy + c.y * moonR, c.r * moonR, 0, Math.PI * 2);
        ctx.fillStyle = craterGrad;
        ctx.fill();
      });

      ctx.beginPath();
      ctx.arc(cx, cy + moonR * 0.85, moonR * 0.2, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(0, 170, 255, 0.15)';
      ctx.fill();
      ctx.strokeStyle = 'rgba(0, 170, 255, 0.4)';
      ctx.lineWidth = 1;
      ctx.stroke();

      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-0.3);
      ctx.beginPath();
      ctx.ellipse(0, 0, moonR * 1.3, moonR * 0.4, 0, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(0, 102, 204, 0.25)';
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 8]);
      ctx.stroke();
      ctx.setLineDash([]);

      const angle = (frame * 0.008) % (Math.PI * 2);
      const satX = Math.cos(angle) * moonR * 1.3;
      const satY = Math.sin(angle) * moonR * 0.4;
      ctx.beginPath();
      ctx.arc(satX, satY, 3, 0, Math.PI * 2);
      ctx.fillStyle = '#00aaff';
      ctx.fill();
      ctx.beginPath();
      ctx.arc(satX, satY, 8, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(0, 170, 255, 0.5)';
      ctx.lineWidth = 1;
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(satX, satY);
      const beamAngle = Math.atan2(cy + moonR * 0.6 - satY, cx - satX);
      ctx.lineTo(
        satX + Math.cos(beamAngle - 0.15) * moonR * 0.8,
        satY + Math.sin(beamAngle - 0.15) * moonR * 0.8
      );
      ctx.moveTo(satX, satY);
      ctx.lineTo(
        satX + Math.cos(beamAngle + 0.15) * moonR * 0.8,
        satY + Math.sin(beamAngle + 0.15) * moonR * 0.8
      );
      ctx.strokeStyle = 'rgba(0, 170, 255, 0.15)';
      ctx.lineWidth = 1;
      ctx.stroke();

      ctx.restore();

      const scanY = (frame * 2) % cvs.height;
      ctx.beginPath();
      ctx.moveTo(0, scanY);
      ctx.lineTo(cvs.width, scanY);
      ctx.strokeStyle = 'rgba(0, 102, 204, 0.06)';
      ctx.lineWidth = 1;
      ctx.stroke();

      frame++;
      animId = requestAnimationFrame(draw);
    }

    draw();
    const onResize = () => { cvs.width = window.innerWidth; cvs.height = window.innerHeight; };
    window.addEventListener('resize', onResize);
    return () => { cancelAnimationFrame(animId); window.removeEventListener('resize', onResize); };
  }, []);

  return (
    <section className="relative min-h-screen flex items-center justify-center overflow-hidden">
      <canvas ref={canvasRef} className="absolute inset-0" />
      <div className="relative z-10 text-center px-6 max-w-5xl mx-auto">
        <motion.div initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.8, delay: 0.2 }}>
          <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full glass mb-8">
            <div className="w-2 h-2 rounded-full bg-isro-accent animate-pulse" />
            <span className="text-xs text-isro-accent font-medium tracking-wider">ISRO BHARATIYA ANTARIKSH HACKATHON 2026</span>
          </div>
        </motion.div>

        <motion.h1
          initial={{ opacity: 0, y: 30 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.4 }}
          className="text-4xl md:text-6xl lg:text-7xl font-bold text-white leading-tight mb-6"
        >
          Detection of <span className="gradient-text">Subsurface Ice</span>
          <br />
          in Lunar South Polar Regions
        </motion.h1>

        <motion.p
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.6 }}
          className="text-lg text-lunar-200 max-w-3xl mx-auto mb-8 leading-relaxed"
        >
          Using Chandrayaan-2 DFSAR Radar and Imagery Data for Landing Site and Rover Traverse Planning
        </motion.p>

        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.8 }}
          className="flex flex-wrap justify-center gap-6 mb-12"
        >
          <div className="glass px-5 py-3 text-center">
            <div className="text-2xl font-bold text-white font-mono">{stats ? stats.total_ice_pixels.toLocaleString() : '---'}</div>
            <div className="text-xs text-lunar-300 mt-1">Ice Candidates</div>
          </div>
          <div className="glass px-5 py-3 text-center">
            <div className="text-2xl font-bold text-white font-mono">{stats ? `${stats.total_area_km2}` : '---'}</div>
            <div className="text-xs text-lunar-300 mt-1">Area (km²)</div>
          </div>
          <div className="glass px-5 py-3 text-center">
            <div className="text-2xl font-bold text-white font-mono">{stats ? `${(stats.total_volume_m3 / 1e6).toFixed(2)}` : '---'}</div>
            <div className="text-xs text-lunar-300 mt-1">Volume (M m³)</div>
          </div>
          <div className="glass px-5 py-3 text-center">
            <div className="text-2xl font-bold text-isro-accent font-mono">{stats ? `${(stats.best_score * 100).toFixed(1)}%` : '---'}</div>
            <div className="text-xs text-lunar-300 mt-1">Best Score</div>
          </div>
        </motion.div>

        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.8, delay: 1.0 }} className="flex flex-wrap justify-center gap-4">
          <button onClick={onExplore} className="px-8 py-3 bg-isro-blue hover:bg-isro-lightblue text-white font-semibold rounded-lg transition-all hover:shadow-lg hover:shadow-isro-blue/25">
            Explore Mission Data
          </button>
          <button onClick={() => document.getElementById('pipeline')?.scrollIntoView({ behavior: 'smooth' })} className="px-8 py-3 glass hover:bg-lunar-600/50 text-white font-semibold rounded-lg transition-all">
            View Pipeline
          </button>
        </motion.div>

        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 1, delay: 1.5 }} className="mt-16 flex items-center justify-center gap-2 text-lunar-400 text-xs">
          <span>Chandrayaan-2 DFSAR</span><span>|</span><span>PRADAN Portal Data</span><span>|</span><span>South Pole Analysis</span>
        </motion.div>
      </div>

      <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 2, duration: 1 }} className="absolute bottom-8 left-1/2 -translate-x-1/2">
        <div className="w-6 h-10 rounded-full border-2 border-lunar-400/30 flex justify-center pt-2">
          <motion.div animate={{ y: [0, 12, 0] }} transition={{ duration: 1.5, repeat: Infinity }} className="w-1 h-1 rounded-full bg-isro-accent" />
        </div>
      </motion.div>
    </section>
  );
}
