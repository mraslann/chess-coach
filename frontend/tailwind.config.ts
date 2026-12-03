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
        canvas: "#121110",
        chrome: "#161513",
        rail: "#151412",
        stage: "#121110",
        surface: "#1A1916",
        popover: "#1B1A17",
        active: "#22201C",
        control: "#211F1B",
        hairline: "#272420",
        divider: "#201E1A",
        brass: {
          DEFAULT: "#C89B54",
          hover: "#D5AA64",
        },
        ink: {
          primary: "#EFECE6",
          secondary: "#9A948A",
          muted: "#8E887E",
          subtle: "#68635B",
        },
        outcome: {
          win: "#68A27E",
          winBar: "#5D9674",
          loss: "#CA6C6C",
          lossBar: "#BA5D5D",
          draw: "#8E887E",
          drawBar: "#68635B",
        },
      },
      fontFamily: {
        sans: PROPORTIONAL_SANS,
      },
    },
  },
  plugins: [],
};

export default config;
