"use client";
import { useEffect, useRef, useState } from "react";
import { useTheme } from "next-themes";
import gsap from "gsap";
import { ChevronDown, LogOut, Moon, ShieldCheck, Sun, User, UserX } from "lucide-react"; // 👈 Added UserX icon
import AdminPanel from "./AdminPanel";
import { getMe } from "@/lib/admin";

type Props = { username: string; token: string; onLogout: () => void; onDelete: () => void };

export default function ProfileMenu({ username, token, onLogout, onDelete }: Props) {
  const [open, setOpen] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const { theme, setTheme, resolvedTheme } = useTheme();
  const wrap = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => setMounted(true), []);
  useEffect(() => { getMe(token).then((m) => setIsAdmin(m.role === "admin")).catch(() => setIsAdmin(false)); }, [token]);

  useEffect(() => {
    if (!open) return;
    gsap.fromTo(panel.current, { opacity: 0, y: -8, scale: 0.96 }, { opacity: 1, y: 0, scale: 1, duration: 0.35, ease: "expo.out", transformOrigin: "top right" });
    gsap.fromTo(panel.current!.querySelectorAll("[data-i]"), { opacity: 0, y: -4 }, { opacity: 1, y: 0, duration: 0.3, stagger: 0.04, delay: 0.05, ease: "power2.out" });
    const out = (e: MouseEvent) => !wrap.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", out); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", out); document.removeEventListener("keydown", esc); };
  }, [open]);

  const active = mounted ? resolvedTheme : undefined;
  const opt = (v: "light" | "dark", Icon: typeof Sun, label: string) => (
    <button onClick={() => setTheme(v)} aria-pressed={active === v}
      className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-medium transition-all duration-300 ease-apple active:scale-95 ${active === v ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink"}`}>
      <Icon size={13} /> {label}
    </button>
  );

  return (
    <div ref={wrap} className="relative">
      <button onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}
        className="group flex items-center gap-2 rounded-full py-1 pl-3 pr-1 text-xs text-ink transition-colors duration-300 hover:bg-ink/5 active:scale-[0.97]">
        <span className="hidden sm:inline">{username}</span>
        <span className="grid h-7 w-7 place-items-center rounded-full bg-accent/15 text-accent transition-transform duration-300 ease-apple group-hover:scale-105"><User size={15} /></span>
        <ChevronDown size={12} className={`text-muted transition-transform duration-300 ease-apple ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <div ref={panel} role="menu" className="glass absolute right-0 top-full z-40 mt-2 w-64 rounded-2xl bg-surface/45 p-2">
          <div data-i className="px-3 py-2.5">
            <p className="text-sm font-semibold">{username}</p>
          </div>
          <div data-i className="mx-1 my-1 h-px bg-ink/10" />
          <div data-i className="px-1 py-1">
            <p className="px-2 pb-1.5 text-[11px] font-medium uppercase tracking-wide text-muted">Appearance</p>
            <div className="flex gap-1 rounded-xl bg-ink/5 p-1">{opt("light", Sun, "Light")}{opt("dark", Moon, "Dark")}</div>
          </div>
          <div data-i className="mx-1 my-1 h-px bg-ink/10" />
          {isAdmin && (
            <button data-i role="menuitem" onClick={() => { setOpen(false); setAdminOpen(true); }}
              className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-ink transition-colors duration-200 hover:bg-ink/5 active:scale-[0.98]">
              <ShieldCheck size={15} /> Admin panel
            </button>
          )}
          
          {/*  Added the Delete Account button here */}
          <button data-i role="menuitem" onClick={() => { setOpen(false); onDelete(); }}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-red-500 transition-colors duration-200 hover:bg-red-500/10 active:scale-[0.98]">
            <UserX size={15} /> Delete Account
          </button>

          <button data-i role="menuitem" onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-ink transition-colors duration-200 hover:bg-ink/5 active:scale-[0.98]">
            <LogOut size={15} /> Log out
          </button>
        </div>
      )}
      {adminOpen && <AdminPanel token={token} me={username} onClose={() => setAdminOpen(false)} />}
    </div>
  );
}