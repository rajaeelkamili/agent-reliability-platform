/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        ink: {
          950: "#070a12",
          900: "#0c111c",
          800: "#121a2a",
          700: "#1b2538",
          600: "#28344c",
          500: "#3d4b66",
          400: "#5d6b85",
          300: "#8b97ad",
          200: "#bcc5d6",
          100: "#e3e8f1",
          50: "#f4f6fa",
        },
        accent: {
          50: "#eef0ff",
          100: "#e1e4ff",
          200: "#c8cdff",
          300: "#a6a9ff",
          400: "#8580ff",
          500: "#6c5cf7",
          600: "#5a45e8",
          700: "#4b35c9",
          800: "#3e2da3",
          900: "#352a80",
        },
        surface: {
          DEFAULT: "#ffffff",
          subtle: "#f6f7fb",
          muted: "#eef0f6",
        },
        line: "#e4e7ef",
        success: {
          50: "#ecfdf5",
          100: "#d1fae5",
          300: "#6ee7b7",
          500: "#10b981",
          600: "#059669",
          700: "#047857",
        },
        warning: {
          50: "#fffbeb",
          100: "#fef3c7",
          400: "#fbbf24",
          500: "#f59e0b",
          600: "#d97706",
          700: "#b45309",
        },
        danger: {
          50: "#fff1f2",
          100: "#ffe4e6",
          500: "#f43f5e",
          600: "#e11d48",
          700: "#be123c",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(16,24,40,.04), 0 12px 28px -18px rgba(16,24,40,.25)",
        lift: "0 24px 48px -24px rgba(12,17,28,.35)",
        glow: "0 0 0 1px rgba(108,92,247,.15), 0 16px 40px -16px rgba(108,92,247,.5)",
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
