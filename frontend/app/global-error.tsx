"use client";

// Last-resort screen if the root layout itself crashes (no Tailwind/theme available, so plain styles).
export default function GlobalError({ reset }: { error: Error; reset: () => void }) {
  return (
    <html lang="en">
      <body style={{ margin: 0, minHeight: "100vh", display: "grid", placeItems: "center", textAlign: "center", fontFamily: "system-ui, sans-serif", background: "radial-gradient(circle at 80% 0%, rgba(86,185,166,.3), transparent 50%), radial-gradient(circle at 0% 100%, rgba(86,185,166,.22), transparent 50%), #f0f0f0", color: "#1d1d1f" }}>
        <div>
          <div style={{ fontSize: "6rem", fontWeight: 600 }}>500</div>
          <h1 style={{ fontSize: "1.6rem", fontWeight: 500 }}><span style={{ background: "rgba(86,185,166,.3)", color: "#2a9d8f", padding: "2px 12px", borderRadius: 12, marginRight: 10 }}>Oops!</span>Something went wrong</h1>
          <button onClick={reset} style={{ marginTop: 24, border: 0, borderRadius: 999, padding: "10px 24px", background: "#56b9a6", color: "#fff", fontSize: 14, cursor: "pointer" }}>Try again</button>
        </div>
      </body>
    </html>
  );
}
