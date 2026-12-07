"use client";

import Link from "next/link";

export default function ErrorBoundary({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const safeMessage =
    error?.message && error.message.trim().length > 0
      ? error.message
      : "An unexpected error interrupted rendering for this workspace.";

  return (
    <main className="shell">
      <section className="panel" role="alert" aria-labelledby="operator-error-heading">
        <p className="eyebrow">Fail-closed boundary</p>
        <h1 id="operator-error-heading" style={{ marginTop: "8px" }}>
          Operator view interrupted
        </h1>

        <div className="error">
          <p style={{ margin: 0, color: "inherit" }}>{safeMessage}</p>
          {error?.digest && (
            <p className="digest" style={{ margin: "8px 0 0", fontSize: "12px", fontFamily: "Consolas, monospace" }}>
              Error digest: {error.digest}
            </p>
          )}
        </div>

        <p>
          Do not assume any in-flight write committed. Use Check recorded status
          or Access audit before retrying a write.
        </p>

        <div className="row">
          <button type="button" className="button primary" onClick={() => reset()}>
            Retry view
          </button>
          <Link className="button secondary" href="/">
            Return to overview
          </Link>
          <Link className="button secondary" href="/security/access-audit">
            Access audit
          </Link>
        </div>
      </section>
    </main>
  );
}
