// One random id per browser tab session; sent as X-Session-Id so Langfuse and the audit log can group a conversation.
// It is random (not derived from the user) and lives in sessionStorage, so it disappears when the tab is closed.
export function getSessionId(): string {
  try {
    let id = sessionStorage.getItem("glyco_session");
    if (!id) {
      id = crypto.randomUUID();
      sessionStorage.setItem("glyco_session", id);
    }
    return id;
  } catch {
    return ""; // storage blocked: the header is simply omitted
  }
}