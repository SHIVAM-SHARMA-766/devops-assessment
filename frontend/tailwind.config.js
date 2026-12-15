/** @type {import('tailwindcss').Config} */
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  // Light only, on purpose (see src/index.css). No dark: variants exist, so no
  // darkMode selector is declared — the two used to disagree and imply a dark
  // theme that was never built.
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Named for the job, not the hue. See src/index.css.
        app: token("bg-app"),
        surface: token("bg-surface"),
        raised: token("bg-raised"),
        sunken: token("bg-sunken"),
        hover: token("bg-hover"),
        line: token("border"),
        "line-strong": token("border-strong"),
        ink: token("text"),
        "ink-muted": token("text-muted"),
        "ink-faint": token("text-faint"),
        "ink-inverse": token("text-inverse"),
        accent: { DEFAULT: token("accent"), hover: token("accent-hover"),
                  soft: token("accent-soft"), text: token("accent-text") },
        ok: { DEFAULT: token("ok"), soft: token("ok-soft") },
        warn: { DEFAULT: token("warn"), soft: token("warn-soft") },
        danger: { DEFAULT: token("danger"), soft: token("danger-soft") },
        info: { DEFAULT: token("info"), soft: token("info-soft") },
        // Kept so existing brand-* classes still resolve during the migration.
        brand: { 50: token("accent-soft"), 100: token("accent-soft"),
                 200: token("ring"), 300: token("accent-hover"),
                 400: token("accent"), 500: token("accent"),
                 600: token("accent"), 700: token("accent-text"),
                 800: token("accent-text"), 900: token("accent-text") },
      },
      fontFamily: {
        sans: ["Inter var", "Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }],
      },
      boxShadow: {
        card: "var(--shadow-card)",
        pop: "var(--shadow-pop)",
      },
      keyframes: {
        in: { from: { opacity: "0", transform: "translateY(4px)" },
              to: { opacity: "1", transform: "none" } },
        pop: { from: { opacity: "0", transform: "scale(.97)" },
               to: { opacity: "1", transform: "none" } },
      },
      animation: {
        in: "in .16s ease-out",
        pop: "pop .14s ease-out",
      },
    },
  },
  plugins: [],
};
