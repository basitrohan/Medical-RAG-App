"use client";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Msg } from "@/lib/api";

export default function MessageBubble({ m }: { m: Msg }) {
  const [showSources, setShowSources] = useState(false);
  const [showFlag, setShowFlag] = useState(false);
  const isUser = m.role === "user";
  const hasSources = !!m.sources?.length;
  const hasFlag = m.grounded === false && !!m.unsupportedClaims?.length;
  const btn = "rounded-full bg-ink/5 px-2.5 py-1 text-[11px] font-medium text-muted transition-colors hover:text-ink";

  return (
    <div className={`animate-rise flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed glass ${isUser ? "bg-accent/80 text-white" : "bg-surface/25 text-black dark:text-white"}`}>
        {isUser ? <p className="whitespace-pre-wrap">{m.text}</p> : <div className="md"><ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text}</ReactMarkdown></div>}
        {(hasSources || hasFlag || (!isUser && m.grounded === true)) && (
          <div className="mt-2 flex flex-wrap gap-2">
            {!isUser && m.grounded === true && <span className="rounded-full bg-accent/15 px-2.5 py-1 text-[11px] font-medium text-accent">✓ Grounded in ADA 2026 sources</span>}
            {hasSources && <button className={btn} onClick={() => setShowSources((v) => !v)}>{showSources ? "Hide sources" : "Show sources"}</button>}
            {hasFlag && <button className={`${btn} !text-amber-600 dark:!text-amber-400`} onClick={() => setShowFlag((v) => !v)}>⚠ Review recommended · {m.unsupportedClaims!.length} unsupported {m.unsupportedClaims!.length === 1 ? "claim" : "claims"}</button>}
          </div>
        )}
        {showSources && hasSources && (
          <p className="mt-2 text-xs text-muted">{m.sources!.map((s, i) => <span key={i}>{s.source} (p.{s.page}){i < m.sources!.length - 1 ? " · " : ""}</span>)}</p>
        )}
        {showFlag && hasFlag && <div className="mt-2 space-y-1 text-xs text-muted">{m.unsupportedClaims!.map((c, i) => <div key={i}>• {c}</div>)}</div>}
      </div>
    </div>
  );
}
