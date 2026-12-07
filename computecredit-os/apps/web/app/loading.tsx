export default function Loading() {
  return (
    <main className="shell">
      <section className="panel" role="status" aria-live="polite">
        <p className="eyebrow">ComputeCredit OS</p>
        <h2 style={{ marginTop: "8px", marginBottom: "6px" }}>
          Loading ComputeCredit OS workspace...
        </h2>
        <p style={{ margin: 0 }}>
          Preparing workspace telemetry, facility records, and evidence bindings.
        </p>
      </section>
    </main>
  );
}
