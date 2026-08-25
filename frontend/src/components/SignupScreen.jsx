import { useState } from "react";
import { signupStart, signupVerify } from "../services/api";

export default function SignupScreen({ onSignup, onSwitchToLogin }) {
  const [step, setStep] = useState(1);
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleStartSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await signupStart(username, email, password);
      setStep(2);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifySubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const data = await signupVerify(username, code);
      onSignup(data.access_token);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-screen">
      {step === 1 ? (
        <form className="login-form" onSubmit={handleStartSubmit}>
          <h2>Create account</h2>
          <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Username" />
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" />
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" />
          {error && <p className="login-error">{error}</p>}
          <button type="submit" disabled={loading}>{loading ? "Sending code..." : "Sign up"}</button>
          <p className="switch-auth">Already have an account? <button type="button" className="link-btn" onClick={onSwitchToLogin}>Log in</button></p>
        </form>
      ) : (
        <form className="login-form" onSubmit={handleVerifySubmit}>
          <h2>Enter verification code</h2>
          <p className="verify-hint">We sent a 6-digit code to {email}</p>
          <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="6-digit code" maxLength={6} />
          {error && <p className="login-error">{error}</p>}
          <button type="submit" disabled={loading}>{loading ? "Verifying..." : "Verify & Create Account"}</button>
        </form>
      )}
    </div>
  );
}