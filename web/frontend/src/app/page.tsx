'use client';

import { useEffect, useState } from 'react';
import HeroSection from '@/components/HeroSection';
import { fetchManifest, fetchOrbits, fetchCombinedStats } from '@/lib/api';
import dynamic from 'next/dynamic';

const LunarMap = dynamic(() => import('@/components/LunarMap'), { ssr: false });

export default function Home() {
  const [orbits, setOrbits] = useState<any[]>([]);
  const [selectedOrbit, setSelectedOrbit] = useState<string>('');
  const [stats, setStats] = useState<any>(null);
  const [manifest, setManifest] = useState<any>(null);
  const [activeSection, setActiveSection] = useState('hero');

  useEffect(() => { loadData(); }, []);

  useEffect(() => {
    const handleScroll = () => {
      const sections = ['hero', 'map'];
      for (const id of sections) {
        const el = document.getElementById(id);
        if (el) {
          const rect = el.getBoundingClientRect();
          if (rect.top <= window.innerHeight / 2 && rect.bottom >= window.innerHeight / 2) {
            setActiveSection(id);
            break;
          }
        }
      }
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  async function loadData() {
    try {
      const [m, o, s] = await Promise.all([fetchManifest(), fetchOrbits(), fetchCombinedStats()]);
      setManifest(m);
      setOrbits(o);
      setStats(s);
      if (o.length > 0) setSelectedOrbit(o[o.length - 1].name);
    } catch (e) {
      console.error('Failed to load data:', e);
    }
  }

  const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' });

  return (
    <main className="min-h-screen bg-lunar-900">
      {/* Navigation */}
      <nav className="fixed top-0 left-0 right-0 z-50 glass-strong px-4 py-1.5">
        <div className="max-w-[1920px] mx-auto flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 rounded-full bg-isro-blue flex items-center justify-center">
              <span className="text-white text-[7px] font-bold">ISRO</span>
            </div>
            <div>
              <span className="text-[11px] font-semibold text-white tracking-wider">PRADAN</span>
              <span className="text-[8px] text-lunar-400 ml-1.5">Lunar Ice Detection & Mission Planning</span>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="hidden md:flex items-center gap-1">
              {[
                ['hero', 'Mission'],
                ['map', 'Map'],
              ].map(([id, label]) => (
                <button
                  key={id}
                  onClick={() => scrollTo(id)}
                  className={`px-2 py-0.5 text-[9px] rounded transition-all ${
                    activeSection === id
                      ? 'bg-isro-blue/20 text-isro-accent border border-isro-blue/30'
                      : 'text-lunar-200 hover:text-white hover:bg-lunar-600/50'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <select
              value={selectedOrbit}
              onChange={(e) => setSelectedOrbit(e.target.value)}
              className="bg-lunar-700 border border-lunar-500 text-[9px] text-white rounded px-1.5 py-0.5"
            >
              {orbits.map((o) => (
                <option key={o.name} value={o.name}>
                  {o.name.replace('orbit_', '').replace('_', ' ')} ({o.mode})
                </option>
              ))}
            </select>
          </div>
        </div>
      </nav>

      <div id="hero">
        <HeroSection stats={stats} onExplore={() => scrollTo('map')} />
      </div>
      <div id="map">
        <LunarMap selectedOrbit={selectedOrbit} manifest={manifest} />
      </div>

      <footer className="border-t border-lunar-600/30 py-4 px-4">
        <div className="max-w-7xl mx-auto text-center">
          <p className="text-lunar-300 text-[10px]">Chandrayaan-2 DFSAR Ice Detection Toolkit | ISRO Bharatiya Antariksh Hackathon 2026</p>
          <p className="text-lunar-400 text-[9px] mt-0.5">Detection and Characterization of Subsurface Ice in Lunar South Polar Regions</p>
        </div>
      </footer>
    </main>
  );
}
