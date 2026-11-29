import type { Config } from "tailwindcss";
const c = (v: string) => `rgb(var(--${v}) / <alpha-value>)`;
export default {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: { bg: c("bg"), surface: c("surface"), ink: c("ink"), muted: c("muted"), line: c("line"), accent: c("accent") },
      fontFamily: { sans: ["var(--font-inter)", "system-ui", "sans-serif"] },
      transitionTimingFunction: { apple: "cubic-bezier(0.16, 1, 0.3, 1)" },
      keyframes: {
        rise: { from: { opacity: "0", transform: "translateY(10px) scale(.99)" }, to: { opacity: "1", transform: "none" } },
        blobA: { "0%,100%": { transform: "translate(0,0) scale(1)" }, "50%": { transform: "translate(-9vw,10vh) scale(1.18)" } },
        blobB: { "0%,100%": { transform: "translate(0,0) scale(1)" }, "50%": { transform: "translate(10vw,-9vh) scale(1.22)" } },
        blobC: { "0%,100%": { transform: "translate(0,0) scale(.9)" }, "50%": { transform: "translate(6vw,6vh) scale(1.15)" } },
        shake: { "0%,100%": { transform: "translateX(0)" }, "20%": { transform: "translateX(-5px)" }, "40%": { transform: "translateX(5px)" }, "60%": { transform: "translateX(-3px)" }, "80%": { transform: "translateX(3px)" } },
        bob: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-5px)" } },
        dot: { "0%,80%,100%": { opacity: ".35", transform: "translateY(0)" }, "40%": { opacity: "1", transform: "translateY(-4px)" } },
      },
      animation: { "blob-a": "blobA 16s ease-in-out infinite", "blob-b": "blobB 20s ease-in-out infinite", "blob-c": "blobC 24s ease-in-out infinite", shake: "shake .4s ease-in-out", bob: "bob 2.4s ease-in-out infinite", rise: "rise .5s cubic-bezier(.16,1,.3,1) both", dot: "dot 1.2s infinite" },
    },
  },
  plugins: [],
} satisfies Config;
