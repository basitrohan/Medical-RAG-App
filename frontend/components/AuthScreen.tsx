"use client";
import { FormEvent, useState } from "react";
import { login, loginVerify, signupStart, signupVerify } from "@/lib/api";

const field = "h-11 w-full rounded-xl border border-ink/10 bg-surface/40 px-4 text-sm outline-none backdrop-blur-md transition-all duration-300 ease-apple placeholder:text-muted/70 hover:-translate-y-px hover:border-accent/40 hover:bg-surface/60 hover:shadow-md hover:shadow-accent/10 focus:-translate-y-px focus:border-accent/60 focus:bg-surface/70 focus:ring-2 focus:ring-accent/20";
const link = "relative font-medium text-ink transition-colors duration-300 hover:text-accent after:absolute after:-bottom-0.5 after:left-0 after:h-px after:w-full after:origin-left after:scale-x-0 after:bg-accent after:transition-transform after:duration-300 after:ease-apple hover:after:scale-x-100";

function Submit({ loading, children }: { loading: boolean; children: React.ReactNode }) {
  return (
    <button type="submit" disabled={loading}
      className="group relative mt-1 flex h-11 w-full items-center justify-center gap-2 overflow-hidden rounded-xl bg-accent text-sm font-medium text-white shadow-lg shadow-accent/20 transition-all duration-300 ease-apple hover:-translate-y-0.5 hover:shadow-xl hover:shadow-accent/35 hover:brightness-105 active:translate-y-0 active:scale-[0.97] disabled:opacity-60">
      <span aria-hidden className="pointer-events-none absolute inset-y-0 -left-1/3 w-1/3 -skew-x-12 bg-white/30 opacity-0 transition-all duration-700 ease-apple group-hover:left-[110%] group-hover:opacity-100" />
      {loading && <span aria-hidden className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/40 border-t-white" />}
      <span className="relative">{children}</span>
    </button>
  );
}

export default function AuthScreen({ revealed, leaving, onAuth }: { revealed: boolean; leaving: boolean; onAuth: (token: string, username: string) => void }) {
  const [view, setView] = useState<"login" | "signup">("login");
  const [step, setStep] = useState(1);
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [hint, setHint] = useState("");

  const run = async (e: FormEvent, fn: () => Promise<void>) => {
    e.preventDefault(); setError(""); setLoading(true);
    try { await fn(); } catch (err) { setError(err instanceof Error ? err.message : "Something went wrong"); }
    finally { setLoading(false); }
  };
  const switchTo = (v: "login" | "signup") => { setView(v); setStep(1); setError(""); };

  // Staggered entrance: each block rises, un-blurs and fades in one after another.
  const on = revealed && !leaving;
  const st = (i: number) => ({
    style: { transitionDelay: leaving ? "0ms" : `${i * 90}ms` },
    className: `transition-all duration-[800ms] ease-apple ${on ? "translate-y-0 opacity-100 blur-0" : leaving ? "-translate-y-3 scale-[.97] opacity-0 blur-sm" : "translate-y-5 opacity-0 blur-sm"}`,
  });

  const title = view === "login" ? (step === 1 ? "Welcome back" : "Check your email") : step === 1 ? "Create your account" : "Check your email";
  const sub = view === "login"
    ? step === 2
      ? <>We sent a 6-digit code to {hint || "your email"}</>
      : <>First time here? <button type="button" className={link} onClick={() => switchTo("signup")}>Sign up for free</button></>
    : step === 1
      ? <>Already have an account? <button type="button" className={link} onClick={() => switchTo("login")}>Log in</button></>
      : <>We sent a 6-digit code to {email}</>;
  const err = error && <p key={error} role="alert" className="animate-shake text-center text-xs text-red-500">{error}</p>;

  return (
    <main className={`relative grid h-dvh place-items-center overflow-hidden px-5 transition-opacity duration-500 ease-apple ${leaving ? "opacity-0" : "opacity-100"}`}>
      {/* slowly drifting green glows */}
      <div aria-hidden className={`pointer-events-none absolute inset-0 transition-opacity duration-[1400ms] ${revealed ? "opacity-100" : "opacity-0"}`}>
        <div className="blob animate-blob-a absolute -right-40 -top-40 h-[34rem] w-[34rem] rounded-full bg-accent/25 blur-3xl" />
        <div className="blob animate-blob-b absolute -bottom-48 -left-40 h-[34rem] w-[34rem] rounded-full bg-accent/20 blur-3xl" />
        <div className="blob animate-blob-c absolute left-1/2 top-1/3 h-[22rem] w-[22rem] -translate-x-1/2 rounded-full bg-accent/10 blur-3xl" />
      </div>

      <div className="relative flex w-full max-w-[19rem] flex-col items-center">
        <div {...st(0)}>
          <h2 className="cursor-default select-none text-5xl font-bold tracking-tight text-accent transition-all duration-500 ease-apple hover:scale-105 hover:drop-shadow-[0_0_16px_rgb(var(--accent)/0.5)]" aria-label="Glyco">
            Glyco<span className="bob inline-block animate-bob">.</span>
          </h2>
        </div>
        <h1 {...st(1)} className={`mt-6 text-2xl font-semibold tracking-tight ${st(1).className}`}>{title}</h1>
        <p {...st(2)} className={`mt-2 text-center text-sm text-muted ${st(2).className}`}>{sub}</p>

        <div {...st(3)} className={`w-full ${st(3).className}`}>
          {view === "login" && step === 2 ? (
            <form key="login-verify" className="animate-rise mt-8 flex w-full flex-col gap-3" onSubmit={(e) => run(e, async () => { const d = await loginVerify(username, code); onAuth(d.access_token, username); })}>
              <input className={`${field} text-center tracking-[0.4em]`} value={code} onChange={(e) => setCode(e.target.value)} placeholder="6-digit code" maxLength={6} inputMode="numeric" autoComplete="one-time-code" autoFocus />
              {err}
              <Submit loading={loading}>{loading ? "Verifying..." : "Verify & Sign in"}</Submit>
              <button type="button" className="text-center text-xs text-muted transition-all duration-300 hover:-translate-x-0.5 hover:text-ink" onClick={() => { setStep(1); setCode(""); setError(""); }}>← Back</button>
            </form>
          ) : view === "login" ? (
            <form key="login" className="animate-rise mt-8 flex w-full flex-col gap-3" onSubmit={(e) => run(e, async () => {
              const d = await login(username, password);
              setHint(d.email_hint || ""); setCode(""); setStep(2);
            })}>
              <input className={field} value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Username" autoComplete="username" />
              <input className={field} type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" autoComplete="current-password" />
              {err}
              <Submit loading={loading}>{loading ? "Signing in..." : "Sign in"}</Submit>
            </form>
          ) : step === 1 ? (
            <form key="signup" className="animate-rise mt-8 flex w-full flex-col gap-3" onSubmit={(e) => run(e, async () => { await signupStart(username, email, password); setStep(2); })}>
              <input className={field} value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Username" autoComplete="username" />
              <input className={field} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" autoComplete="email" />
              <input className={field} type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" autoComplete="new-password" />
              {err}
              <Submit loading={loading}>{loading ? "Sending code..." : "Sign up"}</Submit>
            </form>
          ) : (
            <form key="verify" className="animate-rise mt-8 flex w-full flex-col gap-3" onSubmit={(e) => run(e, async () => { const d = await signupVerify(username, code); onAuth(d.access_token, username); })}>
              <input className={`${field} text-center tracking-[0.4em]`} value={code} onChange={(e) => setCode(e.target.value)} placeholder="6-digit code" maxLength={6} inputMode="numeric" autoComplete="one-time-code" />
              {err}
              <Submit loading={loading}>{loading ? "Verifying..." : "Verify & Create Account"}</Submit>
              <button type="button" className="text-center text-xs text-muted transition-all duration-300 hover:-translate-x-0.5 hover:text-ink" onClick={() => { setStep(1); setError(""); }}>← Back</button>
            </form>
          )}
        </div>

        <p {...st(4)} className={`mt-10 text-center text-[11px] leading-relaxed text-muted/80 ${st(4).className}`}>Glyco. provides information about diabetes and can make mistakes. Always double-check with a clinician.</p>
      </div>
    </main>
  );
}
