/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: { brand: { 50:"#ecfdf5",100:"#d1fae5",600:"#059669",700:"#047857",800:"#065f46",900:"#022c22" } },
      boxShadow: { soft: "0 8px 30px rgba(2,44,34,0.08)" },
      animation: { fadein: "fadein .35s ease both", pulseMic: "pulseMic 1.1s ease-in-out infinite" },
      keyframes: {
        fadein: { from: { opacity: "0", transform: "translateY(4px)" }, to: { opacity: "1", transform: "none" } },
        pulseMic: { "0%,100%": { transform: "scale(1)" }, "50%": { transform: "scale(1.12)" } },
      },
    },
  },
  plugins: [],
};
