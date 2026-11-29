"use client";
import { useEffect, useRef, useState } from "react";
import gsap from "gsap";
import { ChevronDown, LogOut, Trash2, User } from "lucide-react";
import ThemeSwitch from "./ThemeSwitch";
import { DOCTOR } from "@/lib/profile";
type Props = { username: string; onLogout: () => void; onDelete: () => void };

export default function ProfileMenu({ username, onLogout, onDelete }: Props) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    gsap.fromTo(panel.current, { opacity: 0, y: -8, scale: 0.96 }, { opacity: 1, y: 0, scale: 1, duration: 0.35, ease: "expo.out", transformOrigin: "top right" });
    gsap.fromTo(panel.current!.querySelectorAll("[data-i]"), { opacity: 0, y: -4 }, { opacity: 1, y: 0, duration: 0.3, stagger: 0.04, delay: 0.05, ease: "power2.out" });
    const out = (e: MouseEvent) => !wrap.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", out); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", out); document.removeEventListener("keydown", esc); };
  }, [open]);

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
            <p className="text-sm font-semibold">Dr. {username}</p>
            <dl className="mt-1.5 space-y-0.5 text-xs">
              <div className="flex justify-between gap-3"><dt className="text-muted">Doctor ID</dt><dd className="font-medium">{DOCTOR.id}</dd></div>
              <div className="flex justify-between gap-3"><dt className="text-muted">Role</dt><dd className="font-medium">{DOCTOR.role}</dd></div>
            </dl>
          </div>
          <div data-i className="mx-1 my-1 h-px bg-ink/10" />
          <div data-i className="flex items-center justify-between px-3 py-2">
            <p className="text-[11px] font-medium uppercase tracking-wide text-muted">Appearance</p>
            <ThemeSwitch />
          </div>
          <div data-i className="mx-1 my-1 h-px bg-ink/10" />
          <button data-i role="menuitem" onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-ink transition-colors duration-200 hover:bg-ink/5 active:scale-[0.98]">
            <LogOut size={15} /> Log out
          </button>
          <button data-i role="menuitem" onClick={onDelete}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-red-500 transition-colors duration-200 hover:bg-red-500/10 active:scale-[0.98]">
            <Trash2 size={15} /> Delete account
          </button>
        </div>
      )}
    </div>
  );
}
