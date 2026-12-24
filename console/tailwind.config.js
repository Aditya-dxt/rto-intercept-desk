/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#F6F3EC",
        ledger: "#EFECE4",
        ink: "#1A1916",
        muted: "#5E5A52",
        rule: "#D8D2C5",
        signal: "#C84B11",
        "signal-soft": "#FDECE3",
        rescue: "#2E6F40",
        "rescue-soft": "#E6F2E9",
        brick: "#A62B2B",
        "brick-soft": "#FCEAEA"
      },
      fontFamily: {
        display: ['"Fraunces"', '"Instrument Sans"', "Georgia", "serif"],
        sans: ['"Instrument Sans"', '"Noto Sans Devanagari"', '"Noto Sans Tamil"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"]
      }
    }
  },
  plugins: []
};
