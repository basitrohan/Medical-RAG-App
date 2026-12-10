// Admin API client (only works for accounts with role "admin"; the server checks it on every call).
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export type AdminUser = { username: string; email: string; role: "user" | "admin"; is_active: boolean; last_active?: string | null };
export type LogEvent = {
  id: number; timestamp_utc: string; user_id: string | null; user_role: string | null; status: string;
  blocked: string | number | null; safety_category: string | null; risk_level: string | null;
  question_scrubbed: string | null; grounded: string | null; response_time_ms: string | null; error: string | null;
};

async function call<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      "ngrok-skip-browser-warning": "true", // stops ngrok's free-tier warning page from answering instead of the backend
      ...(init.headers || {}),
    },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(typeof err.detail === "string" ? err.detail : "Request failed");
  }
  return res.json();
}

export const getMe = (t: string) => call<{ username: string; role: "user" | "admin" }>("/me", t);
export const listUsers = (t: string) => call<{ users: AdminUser[] }>("/admin/users", t).then((r) => r.users);
export const setRole = (t: string, u: string, role: "user" | "admin") =>
  call(`/admin/users/${encodeURIComponent(u)}/role`, t, { method: "POST", body: JSON.stringify({ role }) });
export const setActive = (t: string, u: string, active: boolean) =>
  call(`/admin/users/${encodeURIComponent(u)}/active`, t, { method: "POST", body: JSON.stringify({ active }) });
export const deleteUser = (t: string, u: string) => call(`/admin/users/${encodeURIComponent(u)}`, t, { method: "DELETE" });
export const userLogs = (t: string, u: string, limit = 100) =>
  call<{ events: LogEvent[] }>(`/admin/users/${encodeURIComponent(u)}/logs?limit=${limit}`, t).then((r) => r.events);
export const verifyAudit = (t: string) => call<{ ok: boolean; entries_checked: number }>("/admin/audit/verify", t);