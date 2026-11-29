import Link from "next/link";
import ErrorScreen, { btn } from "@/components/ErrorScreen";

export default function NotFound() {
  return (
    <ErrorScreen code="404" highlight="Oops!" title="Page not found" text="The page you're looking for doesn't exist or has been moved.">
      <Link href="/" className={btn}>Go back home</Link>
    </ErrorScreen>
  );
}
