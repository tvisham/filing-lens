"use client";

import { useEffect, useState } from "react";

/** Shown while a page waits for the API. After a few seconds it explains why: the free API
 * instance sleeps when idle, and the first request wakes it (up to about a minute). Quick
 * loads never see the message. */
export function WakeNotice({ afterMs = 3000 }: { afterMs?: number }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), afterMs);
    return () => clearTimeout(timer);
  }, [afterMs]);
  return (
    <div className="loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden />
      <span>
        {slow
          ? "Waking up the server: the free API sleeps after 15 minutes without visitors and can take up to a minute to start."
          : "Loading…"}
      </span>
    </div>
  );
}
