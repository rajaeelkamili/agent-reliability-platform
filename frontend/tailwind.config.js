/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Overpass Variable", "Overpass", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["Overpass Mono Variable", "Overpass Mono", "ui-monospace", "monospace"],
      },
      fontSize: { xs: ["13px", "18px"] },
      // Flat signage: square plates and boards. Only stations and dots are round.
      borderRadius: {
        DEFAULT: "2px",
        md: "2px",
        lg: "2px",
        xl: "2px",
        "2xl": "0",
        "3xl": "0",
      },
      colors: {
        ink: {
          950: "#0c1527",
          900: "#14213b",
          800: "#1f2e4d",
          700: "#2c3c5e",
          600: "#3c4c6c",
          500: "#46536a",
          400: "#56637a",
          300: "#8591a5",
          200: "#b9c2ce",
          100: "#dde3e8",
          50: "#f0f3f5",
        },
        accent: {
          50: "#e8f2fa",
          100: "#d0e4f4",
          200: "#a9cdea",
          300: "#74aedb",
          400: "#3a8cc6",
          500: "#1579bd",
          600: "#0a6fb4",
          700: "#085a94",
          800: "#074872",
          900: "#063655",
        },
        signal: { DEFAULT: "#f2b705", dark: "#d9a200" },
        surface: {
          DEFAULT: "#ffffff",
          subtle: "#eef3f1",
          muted: "#e0e7e5",
        },
        line: "#cdd6d8",
        success: {
          50: "#e7f4ec",
          100: "#c6e5d3",
          300: "#8fcdaa",
          500: "#2a8656",
          600: "#23744a",
          700: "#1b5c3a",
        },
        warning: {
          50: "#fff6dc",
          100: "#fbe6a8",
          400: "#f2b705",
          500: "#c98a00",
          600: "#976800",
          700: "#7c5600",
        },
        danger: {
          50: "#fdeef0",
          100: "#f9d3d8",
          500: "#d9293f",
          600: "#c8102e",
          700: "#a80d26",
        },
      },
      boxShadow: {
        lift: "0 8px 24px rgba(12,21,39,.22)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "slide-in": {
          from: { transform: "translateX(100%)" },
          to: { transform: "translateX(0)" },
        },
        "pulse-soft": {
          "0%,100%": { opacity: "1" },
          "50%": { opacity: ".45" },
        },
      },
      animation: {
        "fade-up": "fade-up .35s ease-out both",
        "slide-in": "slide-in .3s cubic-bezier(.22,1,.36,1) both",
        "pulse-soft": "pulse-soft 2s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
