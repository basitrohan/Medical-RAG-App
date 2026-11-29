"use client";
import { ReactNode } from "react";

// Shared full-screen error layout: big code, green-highlighted word, short text, actions.
// Same drifting green gradient background as the sign-in screen.
type Props = { code: string; highlight: string; title: string; text: string; children?: ReactNode };

export default function ErrorScreen({ code, highlight, title, text, children }: Props) {
  return (
    <div className="fixed inset-0 z-[100] flex flex-col items-center justify-center overflow-hidden bg-bg px-6 text-center">
      <div aria-hidden className="pointer-events-none absolute inset-0">
        <div className="blob animate-blob-a absolute -right-40 -top-40 h-[34rem] w-[34rem] rounded-full bg-accent/25 blur-3xl" />
        <div className="blob animate-blob-b absolute -bottom-48 -left-40 h-[34rem] w-[34rem] rounded-full bg-accent/20 blur-3xl" />
        <div className="blob animate-blob-c absolute left-1/2 top-1/3 h-[22rem] w-[22rem] -translate-x-1/2 rounded-full bg-accent/10 blur-3xl" />
      </div>
      <div role="alert" className="relative flex flex-col items-center">
        <p className={`animate-rise select-none font-semibold leading-none tracking-tight text-ink ${code.length > 3 ? "text-[4rem] sm:text-[6.5rem]" : "text-[7rem] sm:text-[10rem]"}`}>{code}</p>
        <h1 style={{ animationDelay: "120ms" }} className="animate-rise mt-4 flex flex-wrap items-center justify-center gap-3 text-2xl font-medium text-ink sm:text-3xl">
          <span className="rounded-xl bg-accent/30 px-3 py-0.5 text-accent dark:bg-accent/20">{highlight}</span>
          <span>{title}</span>
        </h1>
        <p style={{ animationDelay: "220ms" }} className="animate-rise mt-4 max-w-md text-sm leading-relaxed text-muted">{text}</p>
        <div style={{ animationDelay: "320ms" }} className="animate-rise mt-8 flex flex-wrap items-center justify-center gap-3">{children}</div>
      </div>
    </div>
  );
}

export const btn = "rounded-full bg-accent px-6 py-2.5 text-sm font-medium text-white transition-all duration-300 ease-apple hover:-translate-y-0.5 hover:brightness-110 hover:shadow-lg hover:shadow-accent/30 active:scale-95";
export const btn2 = "glass rounded-full bg-surface/30 px-6 py-2.5 text-sm font-medium text-ink transition-all duration-300 ease-apple hover:-translate-y-0.5 hover:bg-surface/50 active:scale-95";
