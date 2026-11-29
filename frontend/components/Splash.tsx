"use client";
import { useLayoutEffect, useRef } from "react";
import gsap from "gsap";

const LETTERS = ["G", "l", "y", "c", "o"];

export default function Splash({ onReveal, onDone }: { onReveal: () => void; onDone: () => void }) {
  const root = useRef<HTMLDivElement>(null);
  const word = useRef<HTMLDivElement>(null);
  const ball = useRef<HTMLSpanElement>(null);
  const end = useRef<HTMLSpanElement>(null);
  const letters = useRef<HTMLSpanElement[]>([]);

  useLayoutEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const ctx = gsap.context(() => {
      const w = word.current!.getBoundingClientRect();
      const rects = letters.current.map((l) => l.getBoundingClientRect());
      const e = end.current!.getBoundingClientRect();
      const size = ball.current!.offsetWidth;
      const restY = e.bottom - w.top - size / 2; // dot rests on the baseline
      const startX = rects[0].left - w.left;
      const land = [...rects.slice(0, 4).map((r) => r.right - w.left), e.left + e.width / 2 - w.left];
      const hop = rects[0].height * 0.7;

      gsap.set(ball.current, { xPercent: -50, yPercent: -50, x: land[land.length - 1], y: restY });
      const tl = gsap.timeline({ onComplete: onDone });

      if (reduce) {
        gsap.set(letters.current, { opacity: 0 });
        tl.to(letters.current, { opacity: 1, duration: 0.4 }).to({}, { duration: 0.5 });
      } else {
        gsap.set(letters.current, { opacity: 0, y: 18 });
        gsap.set(ball.current, { x: startX, opacity: 0 });
        tl.to(letters.current, { opacity: 1, y: 0, duration: 0.8, stagger: 0.07, ease: "expo.out" })
          .to(ball.current, { opacity: 1, duration: 0.25 }, "-=0.35");
        land.forEach((x, i) => {
          const label = `h${i}`;
          tl.addLabel(label, ">-0.02")
            .to(ball.current, { x, duration: 0.42, ease: "sine.inOut" }, label)
            .to(ball.current, { y: restY - hop, duration: 0.21, ease: "power2.out" }, label)
            .to(ball.current, { y: restY, duration: 0.21, ease: "power2.in" }, `${label}+=0.21`)
            .to(letters.current[i], { y: -5, duration: 0.12, yoyo: true, repeat: 1, ease: "power2.out" }, `${label}+=0.12`);
        });
        tl.to(ball.current, { scaleY: 0.65, scaleX: 1.3, duration: 0.09, yoyo: true, repeat: 1, ease: "power2.out" });
      }
      tl.to({}, { duration: 0.45 }).call(onReveal).to(root.current, { opacity: 0, duration: 0.6, ease: "power2.inOut" });
    }, root);
    return () => ctx.revert();
  }, [onDone, onReveal]);

  return (
    <div ref={root} className="fixed inset-0 z-50 grid place-items-center bg-bg" aria-label="Glyco. loading">
      <div ref={word} className="relative inline-flex items-baseline text-[clamp(56px,9vw,104px)] font-bold leading-none tracking-tight text-accent">
        {LETTERS.map((ch, i) => (
          <span key={i} ref={(el) => { if (el) letters.current[i] = el; }} className="inline-block">{ch}</span>
        ))}
        <span ref={end} className="inline-block w-[0.2em]" />
        <span ref={ball} className="absolute left-0 top-0 block h-[0.16em] w-[0.16em] rounded-full bg-accent" />
      </div>
    </div>
  );
}
