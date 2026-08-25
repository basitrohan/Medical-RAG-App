import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export default function MessageBubble({ role, text, sources, grounded, unsupportedClaims }) {
  const [showSources, setShowSources] = useState(false);
  const [showFlag, setShowFlag] = useState(false);
  const isUser = role === "user";
  const hasFlag = grounded === false && unsupportedClaims && unsupportedClaims.length > 0;

  return (
    <div className={`message ${isUser ? "user" : "assistant"}`}>
      {isUser ? (
        <p>{text}</p>
      ) : (
        <div className="markdown-content">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
        </div>
      )}

      <div className="message-footer">
        {sources && sources.length > 0 && (
          <button className="sources-toggle" onClick={() => setShowSources((v) => !v)}>
            {showSources ? "Hide sources" : "Show sources"}
          </button>
        )}
        {hasFlag && (
          <button className="review-badge" onClick={() => setShowFlag((v) => !v)}>
            ⚠ Review recommended
          </button>
        )}
      </div>

      {showSources && sources && sources.length > 0 && (
        <div className="sources">
          {sources.map((s, i) => (
            <span key={i}>{s.source} (p.{s.page}){i < sources.length - 1 ? " · " : ""}</span>
          ))}
        </div>
      )}

      {showFlag && hasFlag && (
        <div className="unsupported-claims">
          {unsupportedClaims.map((c, i) => <div key={i}>• {c}</div>)}
        </div>
      )}
    </div>
  );
}