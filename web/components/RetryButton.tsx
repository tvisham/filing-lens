"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

/** Re-renders the current page on the server (fetching from the API again). */
export function RetryButton() {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  return (
    <button type="button" disabled={pending} onClick={() => startTransition(() => router.refresh())}>
      {pending ? "Retrying…" : "Try again"}
    </button>
  );
}
