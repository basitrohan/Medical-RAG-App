const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

export async function signupStart(username, email, password) {
  const response = await fetch(`${API_URL}/signup/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, email, password }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.detail || "Signup failed");
  }
  return response.json();
}

export async function signupVerify(username, code) {
  const response = await fetch(`${API_URL}/signup/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, code }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.detail || "Verification failed");
  }
  return response.json();
}

export async function login(username, password) {
  const body = new URLSearchParams();
  body.append("grant_type", "password");
  body.append("username", username);
  body.append("password", password);

  const response = await fetch(`${API_URL}/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });
  if (!response.ok) throw new Error("Invalid username or password");
  return response.json();
}

export async function deactivateAccount(token) {
  const response = await fetch(`${API_URL}/account/deactivate`, {
    method: "POST",
    headers: { "Authorization": `Bearer ${token}` },
  });
  if (!response.ok) throw new Error("Failed to deactivate account");
  return response.json();
}

export async function askQuestion(question, token) {
  const response = await fetch(`${API_URL}/ask`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${token}`,
    },
    body: JSON.stringify({ question }),
  });
  if (response.status === 401) throw new Error("SESSION_EXPIRED");
  if (!response.ok) throw new Error("Failed to get an answer");
  return response.json();
}