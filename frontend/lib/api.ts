// Backend client (ported 1:1 from the old Vite frontend's services/api.js).
const API_URL = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";
// Note: I added .replace(/\/$/, "") above. This automatically removes a trailing slash if one accidentally exists in Vercel!

export type Source = { source: string; page: number | string };
export type Msg = {
  id: string;
  role: "user" | "assistant";
  text: string;
  sources?: Source[];
  grounded?: boolean;
  unsupportedClaims?: string[];
};
export type AskResponse = { answer: string; sources?: Source[]; grounded?: boolean; unsupported_claims?: string[] };

async function fail(res: Response, fallback: string): Promise<never> {
  const err = await res.json().catch(() => ({}));
  throw new Error(err.detail || fallback);
}

const baseHeaders = {
  "Content-Type": "application/json",
  "ngrok-skip-browser-warning": "true" // 👈 THIS BYPASSES THE NGROK WARNING PAGE
};

export async function signupStart(username: string, email: string, password: string) {
  const res = await fetch(`${API_URL}/signup/start`, {
    method: "POST", 
    headers: baseHeaders,
    body: JSON.stringify({ username, email, password }),
  });
  if (!res.ok) await fail(res, "Signup failed");
  return res.json();
}

export async function signupVerify(username: string, code: string): Promise<{ access_token: string }> {
  const res = await fetch(`${API_URL}/signup/verify`, {
    method: "POST", 
    headers: baseHeaders,
    body: JSON.stringify({ username, code }),
  });
  if (!res.ok) await fail(res, "Verification failed");
  return res.json();
}

export async function login(username: string, password: string): Promise<{ access_token: string }> {
  const body = new URLSearchParams();
  body.append("grant_type", "password");
  body.append("username", username);
  body.append("password", password);
  
  const res = await fetch(`${API_URL}/login`, {
    method: "POST", 
    headers: { 
      "Content-Type": "application/x-www-form-urlencoded",
      "ngrok-skip-browser-warning": "true" 
    }, 
    body,
  });
  if (!res.ok) throw new Error("Invalid username or password");
  return res.json();
}

export async function deactivateAccount(token: string) {
  const res = await fetch(`${API_URL}/account/deactivate`, { 
    method: "POST", 
    headers: { 
      Authorization: `Bearer ${token}`,
      "ngrok-skip-browser-warning": "true" 
    } 
  });
  if (!res.ok) throw new Error("Failed to deactivate account");
  return res.json();
}

export async function askQuestion(question: string, token: string): Promise<AskResponse> {
  const res = await fetch(`${API_URL}/ask`, {
    method: "POST",
    headers: { 
      ...baseHeaders,
      Authorization: `Bearer ${token}` 
    },
    body: JSON.stringify({ question }),
  });
  if (res.status === 401) throw new Error("SESSION_EXPIRED");
  if (!res.ok) throw new Error("Failed to get an answer");
  return res.json();
}