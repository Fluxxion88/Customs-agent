/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        dr: {
          'bg-primary': '#0B1120',
          'bg-secondary': '#111B2E',
          'bg-tertiary': '#162033',
          'bg-elevated': '#1A2740',
          'border': '#1A2740',
          'border-light': '#243044',
          'text-primary': '#E2E8F0',
          'text-secondary': '#94A3B8',
          'text-muted': '#64748B',
          'accent-green': '#10B981',
          'accent-yellow': '#F59E0B',
          'accent-red': '#EF4444',
          'accent-blue': '#3B82F6',
          'accent-cyan': '#06B6D4',
          'btn-primary-bg': '#1A2740',
          'btn-primary-hover': '#243044',
          'btn-green-bg': '#065F46',
          'btn-green-text': '#10B981',
        }
      },
      borderRadius: {
        'card': '12px',
        'btn': '8px',
      },
      fontSize: {
        'xs': '11px',
        'sm': '12px',
        'base': '13px',
        'md': '14px',
      }
    },
  },
  plugins: [],
}
