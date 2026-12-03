import type { Config } from "tailwindcss";

const PROPORTIONAL_SANS = [
  '"Figtree"',
  "system-ui",
  "-apple-system",
  "BlinkMacSystemFont",
  '"Segoe UI"',
  "sans-serif",
];

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#141311",
        stage: "#181714",
        surface: "#1F1E1A",
        active: "#22201C",
        control: "#25231F",
        hairline: "#2C2924",
        brass: {
          DEFAULT: "#C49A5C",
          hover: "#D0A86C",
        },
        ink: {
          primary: "#EAE6DF",
          secondary: "#B5AFA5",
          muted: "#918B81",
          subtle: "#6B655D",
        },
        outcome: {
          win: "#6BA583",
          winBar: "#5D9674",
          loss: "#C86A6A",
          lossBar: "#B85B5B",
          draw: "#918B81",
          drawBar: "#6B655D",
        },
      },
      fontFamily: {
        sans: PROPORTIONAL_SANS,
        mono: PROPORTIONAL_SANS,
      },
    },
  },
  plugins: [],
};

export default config;
