import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F7F6F2",
        surface: "#FFFFFF",
        subtle: "#EFECE5",
        hairline: "#DDD8CE",
        ink: {
          primary: "#1C2127",
          muted: "#57606A",
        },
        accent: {
          primary: "#24476B",
          hover: "#1B3754",
          wash: "#EDF2F7",
        },
        outcome: {
          winInk: "#1F5E3B",
          winBg: "#EBF5EE",
          lossInk: "#8E2B2B",
          lossBg: "#FAECEC",
          drawInk: "#5C5447",
          drawBg: "#F1EFEA",
          warnInk: "#8A5311",
          warnBg: "#FDF4E3",
          warnBorder: "#E5C996",
        },
      },
      fontFamily: {
        serif: ['"Newsreader"', "Georgia", '"Times New Roman"', "serif"],
        sans: [
          '"IBM Plex Sans"',
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          '"Segoe UI"',
          "sans-serif",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
