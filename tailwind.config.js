module.exports = {
  darkMode: 'class',
  corePlugins: {
    preflight: false,
  },
  content: [
    './trees/templates/**/*.html',
    './trees/static/trees/**/*.js',
    './grove/templates/**/*.html',
    './grove_*/templates/**/*.html',
  ],
  theme: {
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      white: 'rgb(var(--color-white-rgb) / <alpha-value>)',
      black: 'rgb(var(--color-black-rgb) / <alpha-value>)',
      forest: {
        50: 'rgb(var(--color-accent-soft-rgb) / <alpha-value>)',
        500: 'rgb(var(--palette-accent-rgb) / <alpha-value>)',
        700: 'rgb(var(--palette-accent-rgb) / <alpha-value>)',
        900: 'rgb(var(--palette-accent-rgb) / <alpha-value>)',
      },
      earth: {
        50: 'rgb(var(--color-surface-warm-rgb) / <alpha-value>)',
        500: 'rgb(var(--color-muted-rgb) / <alpha-value>)',
        900: 'rgb(var(--color-text-rgb) / <alpha-value>)',
      },
      ink: {
        50: 'rgb(var(--color-surface-muted-rgb) / <alpha-value>)',
        900: 'rgb(var(--color-text-rgb) / <alpha-value>)',
      },
    },
    extend: {
      fontFamily: {
        sans: ['system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
        display: ['system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
      },
      keyframes: {
        scaleIn: { from: { transform: 'scale(.96)', opacity: '0' }, to: { transform: 'scale(1)', opacity: '1' } },
        slideUp: { from: { transform: 'translateY(8px)', opacity: '0' }, to: { transform: 'translateY(0)', opacity: '1' } },
        pulseRing: { '0%': { boxShadow: '0 0 0 0 currentColor' }, '100%': { boxShadow: '0 0 0 8px transparent' } },
        navSlideIn: { from: { transform: 'translateX(1rem)', opacity: '0' }, to: { transform: 'translateX(0)', opacity: '1' } },
        iconRotate: { from: { transform: 'rotate(0) scale(1)' }, to: { transform: 'rotate(180deg) scale(.88)' } },
      },
      animation: {
        'scale-in': 'scaleIn 0.2s ease-out',
        'slide-up': 'slideUp 0.3s ease-out',
        'pulse-ring': 'pulseRing 0.6s ease-out',
        'nav-slide-in': 'navSlideIn 0.25s ease-out',
        'icon-rotate': 'iconRotate 0.3s ease-out',
      },
    },
  },
  plugins: [],
};
