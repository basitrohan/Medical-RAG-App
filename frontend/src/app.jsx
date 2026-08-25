import { useState } from "react";
import ChatWindow from "./components/ChatWindow";
import InputBar from "./components/InputBar";
import LoginScreen from "./components/LoginScreen";
import SignupScreen from "./components/SignupScreen";
import { askQuestion, deactivateAccount } from "./services/api";
import "./index.css";

const SUGGESTED_QUESTIONS = [
  "What is the target A1C for most adults with diabetes?",
  "What is the first-line medication for type 2 diabetes?",
  "What are the glycemic goals for older adults?",
];

function BotAvatar() {
  return (
    <svg width="44" height="44" viewBox="0 0 48 48" fill="none">
      <rect x="10" y="14" width="28" height="24" rx="10" fill="#18181b" />
      <circle cx="20" cy="26" r="2.5" fill="#fff" />
      <circle cx="28" cy="26" r="2.5" fill="#fff" />
      <line x1="24" y1="14" x2="24" y2="7" stroke="#18181b" strokeWidth="2" />
      <circle cx="24" cy="6" r="2.5" fill="#ec4899" />
    </svg>
  );
}

export default function App() {
  const [token, setToken] = useState(null);
  const [authView, setAuthView] = useState("login"); // "login" | "signup"
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);

  if (!token) {
    return authView === "login" ? (
      <LoginScreen onLogin={setToken} onSwitchToSignup={() => setAuthView("signup")} />
    ) : (
      <SignupScreen onSignup={setToken} onSwitchToLogin={() => setAuthView("login")} />
    );
  }

  async function handleSend(question) {
    setMessages((prev) => [...prev, { role: "user", text: question }]);
    setLoading(true);
    try {
      const data = await askQuestion(question, token);
      setMessages((prev) => [...prev, { role: "assistant", text: data.answer, sources: data.sources, grounded: data.grounded, unsupportedClaims: data.unsupported_claims }]);
    } catch (err) {
      if (err.message === "SESSION_EXPIRED") {
        setToken(null);
        return;
      }
      setMessages((prev) => [...prev, { role: "assistant", text: "Something went wrong. Please try again." }]);
    } finally {
      setLoading(false);
    }
  }

  function handleLogout() {
    setToken(null);
    setMessages([]);
  }

  async function handleDeleteAccount() {
    if (!window.confirm("Deactivate your account? You won't be able to log in afterward.")) return;
    try { await deactivateAccount(token); } catch {}
    setToken(null);
    setMessages([]);
  }

  return (
    <div className="app">
      <div className="app-header">
        <div className="header-corner">
          <button className="logout-btn" onClick={handleLogout}>Log out</button>
          <button className="delete-account-btn" onClick={handleDeleteAccount}>Delete account</button>
        </div>
        <BotAvatar />
        <button className="clear-chat-btn" onClick={() => setMessages([])}>Clear Chat</button>
      </div>

      {messages.length === 0 ? (
        <div className="empty-state">
          <p>Trusted information for better diabetes care.</p>
          <div className="suggestions">
            {SUGGESTED_QUESTIONS.map((q, i) => (
              <button key={i} className="suggestion-chip" onClick={() => handleSend(q)}>
                {q}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <ChatWindow messages={messages} loading={loading} />
      )}

      <InputBar onSend={handleSend} disabled={loading} />
    </div>
  );
}