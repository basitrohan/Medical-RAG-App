"use client";
import { useEffect, useRef, useState } from "react";
import { ArrowUp, Trash2 } from "lucide-react";
import ProfileMenu from "./ProfileMenu";
import SiriOrb from "./SiriOrb";
import MessageBubble from "./MessageBubble";
import { Msg, askQuestion } from "@/lib/api";
import { StreamError, askStream } from "@/lib/stream";

const SUGGESTED = [
  "What is the target A1C for most adults with diabetes?",
  "What is the first-line medication for type 2 diabetes?",
  "What are the glycemic goals for older adults?",
];

const rise = (revealed: boolean, delay: number) => ({ style: { transitionDelay: `${delay}ms` }, className: `transition-[opacity,transform] duration-700 ease-apple ${revealed ? "opacity-100 translate-y-0" : "opacity-0 translate-y-3"}` });

// Where each chip starts (gathered toward the centre) before it spreads out to its place.
const SPREAD = ["translateX(60%) scale(.8)", "translateX(-60%) scale(.8)", "translateY(-90%) scale(.8)"];

type Props = { revealed: boolean; token: string; username: string; onLogout: () => void; onDelete?: () => void /* unused, kept so page.tsx still compiles */ };

export default function ChatScreen({ revealed: ready, token, username, onLogout }: Props) {
  // Mount hidden, then animate in on the next frames (Apple-style ease) instead of popping in.
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => requestAnimationFrame(() => setShown(true)));
    return () => cancelAnimationFrame(id);
  }, []);
  const revealed = ready && shown;
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(""); // what the backend is doing right now
  const [streaming, setStreaming] = useState(false); // true once answer text has started to arrive
  const end = useRef<HTMLDivElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy]);

  const send = async (override?: string) => {
    const text = (override ?? input).trim();
    if (!text || busy) return;
    setMsgs((m) => [...m, { id: crypto.randomUUID(), role: "user", text }]);
    setInput(""); setBusy(true); setStatus(""); setStreaming(false);
    if (area.current) area.current.style.height = "auto";

    const aid = crypto.randomUUID();
    let created = false;
    const put = (patch: Partial<Msg>) => {
      if (!created) { created = true; setMsgs((m) => [...m, { id: aid, role: "assistant", text: "", ...patch } as Msg]); }
      else setMsgs((m) => m.map((x) => (x.id === aid ? { ...x, ...patch } : x)));
    };
    try {
      const d = await askStream(text, token, {
        onStatus: setStatus,
        onText: (t) => { setStreaming(true); put({ text: t }); },
      });
      put({ text: d.answer, sources: d.sources, grounded: d.grounded, unsupportedClaims: d.unsupported_claims });
    } catch (err) {
      if (err instanceof Error && err.message === "SESSION_EXPIRED") { onLogout(); return; }
      if (!created && err instanceof Error && err.message === "STREAM_UNAVAILABLE") {
        // an older backend without /ask/stream: use the normal request
        try {
          const d = await askQuestion(text, token);
          put({ text: d.answer, sources: d.sources, grounded: d.grounded, unsupportedClaims: d.unsupported_claims });
          return;
        } catch (err2) {
          if (err2 instanceof Error && err2.message === "SESSION_EXPIRED") { onLogout(); return; }
        }
      }
      const known = err instanceof StreamError && (err.status === 400 || err.status === 429);
      put({ text: known ? (err as StreamError).detail : "Something went wrong. Please try again." });
    } finally { setBusy(false); setStreaming(false); setStatus(""); }
  };

  return (
    <main className={`relative flex h-dvh flex-col overflow-hidden transition-all duration-[900ms] ease-apple ${shown ? "scale-100 opacity-100" : "scale-[1.03] opacity-0"}`}>
      <header {...rise(revealed, 0)} className={`absolute inset-x-0 top-0 z-30 grid grid-cols-3 items-start px-5 pb-6 pt-5 ${rise(revealed, 0).className}`}>
        <div aria-hidden className="frost-fade pointer-events-none absolute inset-0 -z-10" />
        <div>
          <button onClick={() => setMsgs([])} aria-label="Clear chat" className="glass group flex h-8 items-center rounded-full !border-ink bg-surface/30 px-[9px] text-ink transition-all duration-300 ease-apple hover:bg-surface/50 focus-visible:bg-surface/50 active:scale-95">
            <span className="max-w-0 overflow-hidden whitespace-nowrap text-[10px] font-medium opacity-0 transition-all duration-500 ease-apple group-hover:mr-2 group-hover:ml-1 group-hover:max-w-[5rem] group-hover:opacity-100 group-focus-visible:mr-2 group-focus-visible:ml-1 group-focus-visible:max-w-[5rem] group-focus-visible:opacity-100">Clear Chat</span>
            <Trash2 size={14} className="shrink-0 transition-transform duration-300 ease-apple group-hover:-rotate-6" />
          </button>
        </div>
        <div className="text-center">
          <p className="inline-block cursor-default text-xl font-bold text-accent transition-all duration-300 ease-apple hover:scale-110 hover:brightness-110 hover:drop-shadow-[0_0_10px_rgb(var(--accent)/0.55)]">Glyco.</p>
          <p className="mt-0.5 text-[11px] text-muted">Diabetic Assistant</p>
        </div>
        
        <div className="flex justify-end"><ProfileMenu username={username} token={token} onLogout={onLogout} /></div>
      </header>

      <section className="absolute inset-0 overflow-y-auto pb-36 pt-24">
        {msgs.length === 0 ? (
          <div className="relative h-full px-6">
            <SiriOrb show={revealed} />
            <div className="absolute inset-0 grid place-items-center px-6">
              <h1 {...rise(revealed, 450)} className={`max-w-3xl text-center text-2xl font-semibold tracking-tight text-ink/60 dark:text-white/60 sm:text-3xl ${rise(revealed, 450).className}`}>Trusted information for better diabetes care.</h1>
            </div>
            <div className="absolute inset-x-0 bottom-4 mx-auto flex max-w-3xl flex-wrap justify-center gap-2.5 px-6">
              {SUGGESTED.map((q, i) => (
                <button key={q} onClick={() => send(q)}
                  style={{ transitionDelay: revealed ? `${650 + i * 130}ms` : "0ms", transform: revealed ? "none" : SPREAD[i] }}
                  className={`glass group relative overflow-hidden rounded-full bg-surface/25 px-4 py-2 text-center text-xs text-ink transition-[opacity,transform,background-color] duration-[1100ms] ease-apple hover:-translate-y-0.5 hover:bg-surface/50 active:scale-95 ${revealed ? "opacity-100 blur-0" : "opacity-0 blur-sm"}`}><span aria-hidden className="pointer-events-none absolute inset-0 rounded-full border border-accent bg-accent/15 opacity-0 transition-opacity duration-300 group-hover:opacity-100 group-focus-visible:opacity-100" /><span className="relative transition-colors duration-300 group-hover:text-accent">{q}</span></button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto flex max-w-2xl flex-col gap-4 px-5 py-6" aria-live="polite">
            {msgs.map((m) => <MessageBubble key={m.id} m={m} />)}
            {busy && !streaming && <div role="status" aria-label="Glyco is typing" className="glass animate-rise flex w-fit items-center gap-1 rounded-2xl bg-surface/25 px-3 py-2.5">{[0, 1, 2].map((i) => <span key={i} className="h-1.5 w-1.5 animate-dot rounded-full bg-accent" style={{ animationDelay: `${i * 0.18}s` }} />)}{status && <span className="ml-2 text-[11px] text-muted">{status}</span>}</div>}
            <div ref={end} />
          </div>
        )}
      </section>

      <footer style={{ transitionDelay: revealed ? "350ms" : "0ms" }} className={`absolute inset-x-0 bottom-0 z-30 bg-gradient-to-t from-bg via-bg/80 to-transparent px-5 pb-5 pt-8 transition-all duration-[1100ms] ease-apple ${revealed ? "translate-y-0 opacity-100" : "translate-y-28 opacity-0"}`}>
        <div className="glow-ring mx-auto max-w-2xl">
        <div className="hairline relative z-10 flex items-end gap-2 rounded-3xl bg-surface/40 p-1.5 pl-5 shadow-lg shadow-black/10 backdrop-blur-2xl backdrop-saturate-150 transition-shadow duration-500 focus-within:shadow-accent/20 focus-within:ring-1 focus-within:ring-accent/40">
          <textarea ref={area} rows={1} value={input} aria-label="Message Glyco"
            onChange={(e) => { setInput(e.target.value); e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight, 140) + "px"; }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            placeholder="Ask about diabetes, medications, nutrition, glucose management, and more."
            className="max-h-36 flex-1 resize-none bg-transparent py-2 text-sm outline-none placeholder:text-muted/70 focus-visible:outline-none" />
          <button onClick={() => send()} disabled={!input.trim() || busy} aria-label="Send"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-accent text-white transition-all duration-300 ease-apple hover:scale-105 hover:brightness-105 active:scale-90 disabled:scale-100 disabled:opacity-40"><ArrowUp size={16} /></button>
        </div>
        </div>
        <p className="mx-auto mt-3 max-w-2xl text-center text-[11px] text-muted">Medical provides information about diabetes. It can make mistakes, double check before final decision.</p>
      </footer>
    </main>
  );
}