"use client";
import { useState } from "react";
import Splash from "@/components/Splash";
import ChatScreen from "@/components/ChatScreen";
import AuthScreen from "@/components/AuthScreen";
import { deactivateAccount } from "@/lib/api";

export default function Page() {
  const [revealed, setRevealed] = useState(false);
  const [splash, setSplash] = useState(true);
  // Same as the old app: the token lives in memory only (a refresh logs out).
  const [token, setToken] = useState<string | null>(null);
  const [username, setUsername] = useState("");
  const [leaving, setLeaving] = useState(false);

  const signOut = () => { setToken(null); setUsername(""); setLeaving(false); };
  // Let the sign-in screen glide out before the chat glides in.
  const signIn = (t: string, u: string) => { setLeaving(true); setTimeout(() => { setToken(t); setUsername(u); }, 550); };
  const deleteAccount = async () => {
    if (!window.confirm("Deactivate your account? You won't be able to log in afterward.")) return;
    try { if (token) await deactivateAccount(token); } catch {}
    signOut();
  };

  return (
    <>
      {token ? (
        <ChatScreen revealed={revealed} token={token} username={username} onLogout={signOut} onDelete={deleteAccount} />
      ) : (
        <AuthScreen revealed={revealed} leaving={leaving} onAuth={signIn} />
      )}
      {splash && <Splash onReveal={() => setRevealed(true)} onDone={() => setSplash(false)} />}
    </>
  );
}
