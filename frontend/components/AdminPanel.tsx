"use client";
import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowLeft, ScrollText, ShieldCheck, Trash2, X } from "lucide-react";
import { AdminUser, LogEvent, deleteUser, listUsers, setActive, setRole, userLogs, verifyAudit } from "@/lib/admin";

type Props = { token: string; me: string; onClose: () => void };

export default function AdminPanel({ token, me, onClose }: Props) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [logsFor, setLogsFor] = useState<string | null>(null);
  const [events, setEvents] = useState<LogEvent[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  const run = useCallback(async (fn: () => Promise<void>) => {
    setBusy(true); setErr("");
    try { await fn(); } catch (e) { setErr(e instanceof Error ? e.message : "Something went wrong"); } finally { setBusy(false); }
  }, []);

  const refresh = useCallback(() => run(async () => setUsers(await listUsers(token))), [run, token]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);

  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, []);

  const openLogs = (u: string) => run(async () => { setEvents(await userLogs(token, u)); setLogsFor(u); });
  const toggleActive = (u: AdminUser) => run(async () => { await setActive(token, u.username, !u.is_active); setUsers(await listUsers(token)); });
  const toggleRole = (u: AdminUser) => run(async () => {
    if (!window.confirm(`Make ${u.username} ${u.role === "admin" ? "a normal user" : "an admin"}?`)) return;
    await setRole(token, u.username, u.role === "admin" ? "user" : "admin"); setUsers(await listUsers(token));
  });
  const remove = (u: AdminUser) => run(async () => {
    if (!window.confirm(`Permanently delete ${u.username}? Their audit history is kept.`)) return;
    await deleteUser(token, u.username); setUsers(await listUsers(token));
  });
  const verify = () => run(async () => {
    const r = await verifyAudit(token);
    setNote(r.ok ? `Audit log intact (${r.entries_checked} entries)` : "TAMPERING DETECTED in the audit log");
  });

  const lastSeen = (v?: string | null) => (v ? v.slice(0, 16).replace("T", " ") + " UTC" : "never");
  const btn = "rounded-lg px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-40";
  if (!mounted) return null;
  return createPortal(
    <div className="fixed inset-0 z-[100] grid place-items-center bg-black/50 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-label="Admin panel" className="glass flex max-h-[85vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl bg-surface/95 text-ink shadow-2xl">
        <div className="flex items-center justify-between border-b border-ink/10 px-5 py-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            {logsFor && <button aria-label="Back" onClick={() => setLogsFor(null)} className="rounded-full p-1 hover:bg-ink/5"><ArrowLeft size={16} /></button>}
            {logsFor ? `Activity: ${logsFor}` : "Admin panel"}
          </div>
          <div className="flex items-center gap-2">
            {!logsFor && <button onClick={verify} disabled={busy} className={`${btn} flex items-center gap-1 text-accent hover:bg-accent/10`}><ShieldCheck size={13} /> Verify audit log</button>}
            <button aria-label="Close" onClick={onClose} className="rounded-full p-1 hover:bg-ink/5"><X size={16} /></button>
          </div>
        </div>
        {(err || note) && <p className={`px-5 py-2 text-xs ${err ? "text-red-500" : "text-accent"}`}>{err || note}</p>}
        <div className="min-h-0 flex-1 overflow-auto px-5 py-3">
          {!logsFor ? (
            <table className="w-full text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wide text-muted"><tr><th className="py-2">User</th><th>Email</th><th>Role</th><th>Account</th><th>Last activity</th><th className="text-right">Actions</th></tr></thead>
              <tbody>
                {users.map((u) => {
                  const self = u.username.toLowerCase() === me.toLowerCase();
                  return (
                    <tr key={u.username} className="border-t border-ink/10">
                      <td className="py-2 font-medium">{u.username}{self && <span className="ml-1 text-xs text-muted">(you)</span>}</td>
                      <td className="text-muted">{u.email}</td>
                      <td>{u.role}</td>
                      <td className={u.is_active ? "text-accent" : "text-red-500"}>{u.is_active ? "enabled" : "deactivated"}</td>
                      <td className="whitespace-nowrap text-muted">{lastSeen(u.last_active)}</td>
                      <td className="space-x-1 whitespace-nowrap text-right">
                        <button onClick={() => openLogs(u.username)} disabled={busy} className={`${btn} hover:bg-ink/5`}><ScrollText size={12} className="mr-1 inline" />Logs</button>
                        {!self && <>
                          <button onClick={() => toggleRole(u)} disabled={busy} className={`${btn} hover:bg-ink/5`}>{u.role === "admin" ? "Make user" : "Make admin"}</button>
                          <button onClick={() => toggleActive(u)} disabled={busy} className={`${btn} hover:bg-ink/5`}>{u.is_active ? "Deactivate" : "Activate"}</button>
                          <button onClick={() => remove(u)} disabled={busy || u.role === "admin"} title={u.role === "admin" ? "Make this admin a normal user first" : "Delete account"} className={`${btn} text-red-500 hover:bg-red-500/10`}><Trash2 size={12} className="inline" /></button>
                        </>}
                      </td>
                    </tr>
                  );
                })}
                {!users.length && !busy && <tr><td colSpan={6} className="py-6 text-center text-muted">No users yet</td></tr>}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="text-[11px] uppercase tracking-wide text-muted"><tr><th className="py-2">Time (UTC)</th><th>Status</th><th>Safety</th><th>Risk</th><th>Question (scrubbed)</th></tr></thead>
              <tbody>
                {events.map((e) => (
                  <tr key={e.id} className="border-t border-ink/10 align-top">
                    <td className="whitespace-nowrap py-2 pr-3 text-muted">{e.timestamp_utc.slice(0, 19).replace("T", " ")}</td>
                    <td className="pr-3">{e.status}</td>
                    <td className="pr-3">{e.safety_category ?? "–"}</td>
                    <td className="pr-3">{e.risk_level ?? "–"}</td>
                    <td className="break-words">{e.question_scrubbed}{e.error ? <span className="text-red-500"> [{e.error}]</span> : null}</td>
                  </tr>
                ))}
                {!events.length && <tr><td colSpan={5} className="py-6 text-center text-muted">No activity recorded</td></tr>}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}