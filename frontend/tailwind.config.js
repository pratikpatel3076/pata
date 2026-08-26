/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        pata: {
          bg: 'var(--pata-bg)',
          panel: 'var(--pata-panel)',
          panel2: 'var(--pata-panel2)',
          border: 'var(--pata-border)',
          accent: 'var(--pata-accent)',
          accent2: 'var(--pata-accent2)',
        },
      },
      fontFamily: {
        sans: ['IBM Plex Sans', 'Segoe UI', 'sans-serif'],
        mono: ['IBM Plex Mono', 'ui-monospace', 'monospace'],
      },
    },
  },
  plugins: [],
}
