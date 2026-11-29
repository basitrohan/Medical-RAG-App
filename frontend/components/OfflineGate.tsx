"use client";
import { useEffect, useState } from "react";
import ErrorScreen, { btn } from "./ErrorScreen";

// Shows the error screen whenever the browser loses its connection; hides itself when it returns.
export default function OfflineGate() {
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    const up = () => setOffline(false), down = () => setOffline(true);
    setOffline(!navigator.onLine);
    window.addEventListener("online", up); window.addEventListener("offline", down);
    return () => { window.removeEventListener("online", up); window.removeEventListener("offline", down); };
  }, []);
  if (!offline) return null;
  return (
    <ErrorScreen code="Offline" highlight="Oops!" title="No internet connection" text="Check your Wi-Fi or network cable. Glyco will come back on its own as soon as you're online.">
      <button onClick={() => setOffline(!navigator.onLine)} className={btn}>Try again</button>
    </ErrorScreen>
  );
}
