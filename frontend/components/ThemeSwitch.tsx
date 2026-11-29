"use client";
import { useEffect, useState } from "react";
import { useTheme } from "next-themes";
import { Moon, Sun } from "lucide-react";

// Liquid-glass segmented switch: sun (light) | moon (dark). A frosted thumb slides under the active icon.
export default function ThemeSwitch() {
  const { setTheme, resolvedTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const dark = mounted && resolvedTheme === "dark";
  return (
    <button role="switch" aria-checked={dark} aria-label="Dark mode" onClick={() => setTheme(dark ? "light" : "dark")}
      className="liquid group relative h-8 w-[4.5rem] shrink-0 rounded-full p-0.5 transition-transform duration-300 ease-apple hover:scale-[1.04] active:scale-95">
      <span aria-hidden className={`liquid-thumb absolute left-0.5 top-0.5 h-7 w-[calc(50%-0.125rem)] rounded-full transition-transform duration-500 ease-apple ${dark ? "translate-x-full" : "translate-x-0"}`} />
      <span className="relative z-10 grid h-full grid-cols-2 place-items-center">
        <Sun size={13} className={`transition-all duration-500 ease-apple ${dark ? "scale-90 text-ink/55" : "scale-110 text-white"}`} />
        <Moon size={13} className={`transition-all duration-500 ease-apple ${dark ? "scale-110 text-white" : "scale-90 text-ink/55"}`} />
      </span>
    </button>
  );
}
