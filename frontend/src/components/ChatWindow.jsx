import MessageBubble from "./MessageBubble";

export default function ChatWindow({ messages, loading }) {
  return (
    <div className="chat-window">
      {messages.map((m, i) => (
        <MessageBubble key={i} role={m.role} text={m.text} sources={m.sources} grounded={m.grounded} unsupportedClaims={m.unsupportedClaims} />
      ))}
      {loading && (
        <div className="typing-indicator-wrapper">
          <div className="typing-indicator">
            <span></span><span></span><span></span>
          </div>
        </div>
      )}
    </div>
  );
}