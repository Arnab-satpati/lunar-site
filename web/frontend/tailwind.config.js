/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./src/**/*.{js,ts,jsx,tsx,mdx}'],
  theme: {
    extend: {
      colors: {
        lunar: {
          900: '#0a0a0f',
          800: '#12121a',
          700: '#1a1a28',
          600: '#222236',
          500: '#2a2a44',
          400: '#3a3a5c',
          300: '#5a5a80',
          200: '#8888aa',
          100: '#b0b0cc',
        },
        isro: {
          blue: '#0066cc',
          lightblue: '#3399ff',
          darkblue: '#003d7a',
          accent: '#00aaff',
        },
        ice: {
          high: '#00aaff',
          medium: '#ffcc00',
          low: '#ff4444',
          unknown: '#666666',
        },
      },
      fontFamily: {
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
        sans: ['Inter', 'system-ui', 'sans-serif'],
      },
      animation: {
        'scan': 'scan 3s ease-in-out infinite',
        'pulse-slow': 'pulse 4s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'glow': 'glow 2s ease-in-out infinite alternate',
      },
      keyframes: {
        scan: {
          '0%, 100%': { transform: 'translateY(-100%)' },
          '50%': { transform: 'translateY(100%)' },
        },
        glow: {
          '0%': { boxShadow: '0 0 5px rgba(0, 102, 204, 0.3)' },
          '100%': { boxShadow: '0 0 20px rgba(0, 102, 204, 0.6)' },
        },
      },
      backdropBlur: {
        xs: '2px',
      },
    },
  },
  plugins: [],
};
