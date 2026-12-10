import { getSessionId } from "@/lib/session";

// Streaming client for POST /ask/stream (server-sent events over fetch).
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export type FinalAnswer = {
  answer: string;
  sources: { source: string; page: number }[];
  grounded: boolean;
  unsupported_claims: string[];
  risk_level: string;
};

/** An error the server reported (for example a rate limit): `detail` is safe to show to the user. */
export class StreamError extends Error {
  constructor(public status: number, public detail: string) { super(detail); }
}

export type StreamHandlers = {
  onStatus?: (text: string) => void; // "Checking your question…", "Searching the ADA guidelines…", ...
  onText: (textSoFar: string) => void; // the answer so far (already stripped of links and HTML by the server)
};

/** Resolves with the final, fully checked answer. Throws Error("SESSION_EXPIRED") on 401. */
export async function askStream(question: string, token: string, h: StreamHandlers): Promise<FinalAnswer> {
  const res = await fetch(`${API_URL}/ask/stream`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      "ngrok-skip-browser-warning": "true",
      ...(getSessionId() ? { "X-Session-Id": getSessionId() } : {}),
    },
    body: JSON.stringify({ question }),
  });
  if (res.status === 401) throw new Error("SESSION_EXPIRED");
  if (res.status === 404 || res.status === 405) throw new Error("STREAM_UNAVAILABLE"); // older backend without /ask/stream
  if (!res.ok || !res.body) throw new Error("Request failed");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let final: FinalAnswer | null = null;

  const handle = (raw: string) => {
    const line = raw.split("\n").find((l) => l.startsWith("data: "));
    if (!line) return;
    const ev = JSON.parse(line.slice(6));
    if (ev.type === "status") h.onStatus?.(ev.text);
    else if (ev.type === "text") h.onText(ev.text);
    else if (ev.type === "final") final = ev as FinalAnswer;
    else if (ev.type === "error") {
      if (ev.status === 401) throw new Error("SESSION_EXPIRED");
      throw new StreamError(ev.status, ev.detail || "Request failed");
    }
  };

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) !== -1) {
      handle(buf.slice(0, i));
      buf = buf.slice(i + 2);
    }
  }
  if (!final) throw new Error("The answer was interrupted. Please try again.");
  return final;
}