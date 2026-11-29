"use client";
import ErrorScreen, { btn, btn2 } from "@/components/ErrorScreen";

// Shown when something crashes while the app is running.
export default function Error({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <ErrorScreen code="500" highlight="Oops!" title="Something went wrong" text="Glyco ran into an unexpected problem. Please try again, or head back to the start.">
      <button onClick={reset} className={btn}>Try again</button>
      <a href="/" className={btn2}>Go back home</a>
    </ErrorScreen>
  );
}
