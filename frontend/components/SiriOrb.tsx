"use client";
import { useEffect, useRef } from "react";

// Siri-style helix wave in Glyco greens. Each ribbon is the band between two phase-shifted sine edges,
// so the bands twist and cross like a slow tornado spiral travelling left -> right, tapering at both ends.
const R = [
  { c: "#0f9d8a", o: 0.5, b: 5, ph: 0, dl: 1.9, amp: 34 },
  { c: "#56b9a6", o: 0.55, b: 4, ph: 1.3, dl: 1.5, amp: 30 },
  { c: "#34d399", o: 0.45, b: 3, ph: 2.6, dl: 1.7, amp: 27 },
  { c: "#99f6e4", o: 0.55, b: 2, ph: 3.9, dl: 1.3, amp: 22 },
  { c: "#d1fae5", o: 0.7, b: 1.2, ph: 5.2, dl: 1.1, amp: 16 },
];
const N = 48, W = 400, CY = 80, SPEED = 0.55; // rad/s: slow and smooth

const build = (t: number, r: (typeof R)[number], i: number) => {
  const top: string[] = [], bot: string[] = [];
  for (let n = 0; n <= N; n++) {
    const u = n / N, x = 20 + u * (W - 40);
    const env = Math.pow(Math.sin(Math.PI * u), 1.1);
    const th = u * 7 - t * SPEED * (1 + i * 0.06) + r.ph;
    top.push(`${x.toFixed(1)} ${(CY + r.amp * env * Math.sin(th)).toFixed(1)}`);
    bot.push(`${x.toFixed(1)} ${(CY + r.amp * env * Math.sin(th + r.dl)).toFixed(1)}`);
  }
  return `M${top.join(" L")} L${bot.reverse().join(" L")} Z`;
};

export default function SiriOrb({ show }: { show: boolean }) {
  const refs = useRef<(SVGPathElement | null)[]>([]);
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0; const t0 = performance.now();
    const draw = (now: number) => {
      const t = (now - t0) / 1000;
      refs.current.forEach((p, i) => p?.setAttribute("d", build(t, R[i], i)));
      if (!still) raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, []);

  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 grid place-items-center">
      <div className={`transition-all duration-[1400ms] ease-apple ${show ? "scale-100 opacity-100" : "scale-90 opacity-0"}`}>
        <svg viewBox="0 0 400 160" className="h-auto w-[min(25rem,70vw)] overflow-visible">
          <defs>
            <linearGradient id="wfade" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0" stopColor="#fff" stopOpacity="0" /><stop offset=".2" stopColor="#fff" stopOpacity="1" />
              <stop offset=".8" stopColor="#fff" stopOpacity="1" /><stop offset="1" stopColor="#fff" stopOpacity="0" />
            </linearGradient>
            <mask id="wmask" maskUnits="userSpaceOnUse" x="0" y="0" width="400" height="160"><rect width="400" height="160" fill="url(#wfade)" /></mask>
            {R.map((r, i) => <filter key={i} id={`wb${i}`} x="-20%" y="-60%" width="140%" height="220%"><feGaussianBlur stdDeviation={r.b} /></filter>)}
          </defs>
          <g mask="url(#wmask)">
            {R.map((r, i) => <path key={i} ref={(el) => { refs.current[i] = el; }} className="orb-ribbon" fill={r.c} fillOpacity={r.o} filter={`url(#wb${i})`} d={build(0, r, i)} />)}
          </g>
        </svg>
      </div>
    </div>
  );
}
