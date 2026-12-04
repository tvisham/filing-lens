import { RetryButton } from "@/components/RetryButton";
import { ApiError } from "@/lib/api";
import { DEMO_MODE } from "@/lib/demo";

/** Status is never color alone: a dot plus a text label. */
export function Status({ passed }: { passed: boolean | null | undefined }) {
  const kind = passed === true ? "pass" : passed === false ? "fail" : "skip";
  const label = passed === true ? "Pass" : passed === false ? "Fail" : "Skipped";
  return (
    <span className={`status ${kind}`}>
      <span className="dot" aria-hidden />
      {label}
    </span>
  );
}

export function ErrorBanner({ error }: { error: unknown }) {
  const message = error instanceof Error ? error.message : String(error);
  const limited = error instanceof ApiError && error.status === 429;
  return (
    <div className="banner error" role="alert">
      <p style={{ margin: "0 0 8px" }}>
        Could not load data from the FilingLens API: {message}.{" "}
        {limited
          ? "Too many requests from your network; wait a minute."
          : DEMO_MODE
            ? "The free demo server may still be starting up; that can take up to a minute."
            : "Is it running? "}
        {!DEMO_MODE && !limited ? <code>uv run filinglens api serve</code> : null}
      </p>
      <RetryButton />
    </div>
  );
}
