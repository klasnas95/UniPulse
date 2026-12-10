/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        petrol: {
          950: '#07171C',
          900: '#0B2229',
          800: '#11323C',
          700: '#184451',
        },
        mint: {
          50: '#F3F8F7',
          100: '#E5F2EF',
          200: '#CBE6E0',
          500: '#0F8B7D',
          600: '#0C6F64',
        },
        pulse: {
          alert: '#D9483B',
          warn: '#C97A16',
          ok: '#14845B',
        },
      },
      fontFamily: {
        sans: ['"Golos Text"', '"Inter"', 'system-ui', 'sans-serif'],
        display: ['"Onest"', '"Golos Text"', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
    },
  },
  plugins: [],
};
