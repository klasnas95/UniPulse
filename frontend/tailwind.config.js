/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: {
          950: '#051318',
          900: '#071A20',
          800: '#0F2A33',
          700: '#1D3E49',
          500: '#4E636A',
          400: '#76898F',
        },
        paper: {
          50: '#F6F8F7',
          100: '#EDF1F0',
          200: '#DCE3E1',
        },
        signal: {
          50: '#EEF8F6',
          100: '#D7EFEA',
          500: '#0C8577',
          600: '#096B60',
          alert: '#C93B3B',
          warn: '#B4690E',
        },
      },
      fontFamily: {
        sans: ['"Golos Text"', 'system-ui', 'sans-serif'],
        display: ['"Onest"', '"Golos Text"', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
    },
  },
  plugins: [],
};
