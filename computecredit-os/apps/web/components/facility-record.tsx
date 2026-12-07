"use client";
import { useEffect, useState, FormEvent } from "react";
import Link from "next/link";
import { api, apiResponse } from "./api";
import { usd } from "./credit-money";

type Side = {
  rack: string;
  action: string;
  amount_cents: number;
  csv_line?: number;
  review_id?: string;
  sequence?: number;
  reference?: string;
  redraw_policy?: string;
  adjustments?: string[];
};
type Line = {
  reference: string;
  status: string;
  affected_cents: number;
  statement: Side | null;
  ledger: Side | null;
  disposition: {
    outcome: string;
    evidence: string;
    evidence_status?: string;
    rationale: string;
    case_id: string | null;
    officer: string;
    confirmation_text?: string;
    receipt_reference?: string;
    receipt_sequence?: number;
    ledger_posting_status?: string;
    available_before_cents?: number;
    available_after_cents?: number;
  } | null;
};
type Statement = {
  id: string;
  reference: string;
  source_sha256: string;
  source_status?: string;
  period_start: string;
  period_end: string;
  imported_at: string;
  imported_by: string;
  csv_text: string;
  conversion_manifest_status?: string;
  conversion_manifest_verification?: {
    signer_reference: string;
    key_id: string;
    trust_bundle_sha256: string;
    statement_sha256: string;
  } | null;
  conversion_manifest?: {
    evidence_classification: string;
    facility_reference: string;
    source_system: string;
    source_snapshot_sha256: string;
    included_source_statuses: string[];
    included_records: Array<{
      transaction_reference: string;
      source_record_reference?: string | null;
      source_record_sha256?: string | null;
      rack_reference?: string | null;
      action?: string | null;
      amount_cents?: number | null;
      source_status: string;
      receipt_evidence?: { evidence_sha256: string } | null;
      receipt_status: string;
    }>;
    excluded_records?: Array<{
      transaction_reference: string;
      source_record_reference?: string | null;
      source_record_sha256?: string | null;
      rack_reference?: string | null;
      action?: string | null;
      amount_cents?: number | null;
      source_status: string;
      receipt_evidence?: { evidence_sha256: string } | null;
      receipt_status: string;
    }>;
    limitations: string[];
  } | null;
  lines: Line[];
};
type FileInfo = { id: string; sealed_at: string; sha256: string };
const today = () => new Date().toISOString().slice(0, 10);
const statusLabels: Record<string, string> = {
  matched: "Matched",
  missing_statement: "Missing from statement",
  missing_ledger: "Missing from ledger",
  classification_mismatch: "Rack or action differs",
  amount_mismatch: "Amount differs",
};
export default function FacilityRecord({
  deal,
  onCorrection,
}: {
  deal: string;
  onCorrection: () => void;
}) {
  const base = "/deals/" + deal;
  const [statements, setStatements] = useState<Statement[]>([]),
    [files, setFiles] = useState<FileInfo[]>([]),
    [current, setCurrent] = useState(""),
    [selected, setSelected] = useState("");
  const [csv, setCsv] = useState(""),
    [manifestText, setManifestText] = useState(""),
    [problem, setProblem] = useState(""),
    [busy, setBusy] = useState(false),
    [outcome, setOutcome] = useState("explained");
  const statement = statements.find((x) => x.id === current) ?? statements[0],
    line = statement?.lines.find((x) => x.reference === selected);
  const lineSourceRows = line && statement?.conversion_manifest
    ? [
        ...statement.conversion_manifest.included_records.map((row) => ({ ...row, classification: "included" })),
        ...(statement.conversion_manifest.excluded_records ?? []).map((row) => ({ ...row, classification: "excluded" })),
      ].filter((row) => row.transaction_reference === line.reference)
    : [];
  async function load() {
    const [docs, records] = await Promise.all([
      api(base + "/statements"),
      api(base + "/facility-files"),
    ]);
    setStatements(docs);
    setFiles(records);
  }
  useEffect(() => {
    void load().catch((e) => setProblem(String(e)));
  }, [base]);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await fn();
    } catch (e) {
      setProblem(String(e));
    } finally {
      setBusy(false);
    }
  }
  function ingest(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    void run(async () => {
      const rawManifest = String(f.get("conversion_manifest") ?? "").trim();
      let conversionManifest: Record<string, unknown> | undefined;
      if (rawManifest) {
        let parsed: unknown;
        try {
          parsed = JSON.parse(rawManifest);
        } catch {
          throw Error("Conversion manifest must be valid JSON");
        }
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
          throw Error("Conversion manifest must be a JSON object");
        conversionManifest = parsed as Record<string, unknown>;
      }
      const r = await api(base + "/statements", {
        reference: f.get("reference"),
        period_start: f.get("start"),
        period_end: f.get("end"),
        csv_text: csv,
        ...(conversionManifest ? { conversion_manifest: conversionManifest } : {}),
      });
      await load();
      setCurrent(r.id);
      setSelected("");
    });
  }
  function dispose(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!line || !statement) return;
    const f = new FormData(e.currentTarget);
    void run(async () => {
      await api(base + "/statements/" + statement.id + "/disposition", {
        line_reference: line.reference,
        outcome,
        evidence: f.get("evidence"),
        rationale: f.get("rationale"),
        ...(outcome === "corrected"
          ? { confirmation_text: f.get("confirmation") }
          : {}),
        trigger: outcome === "escalated" ? f.get("trigger") : null,
      });
      if (outcome === "corrected") onCorrection();
      await load();
    });
  }
  async function download(id: string) {
    const response = await apiResponse(base + "/facility-files/" + id);
    const url = URL.createObjectURL(await response.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "facility-review-" + id + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section className="panel sd-card">
      <h2>Statement reconciliation</h2>
      {problem && <p role="alert">{problem}</p>}
      <details>
        <summary>Import lender statement</summary>
        <form onSubmit={ingest}>
          <div className="row">
            <label>
              Statement reference
              <input name="reference" required maxLength={160} />
            </label>
            <label>
              Period start (UTC)
              <input type="date" name="start" defaultValue={today()} required />
            </label>
            <label>
              Period end (UTC)
              <input type="date" name="end" defaultValue={today()} required />
            </label>
          </div>
          <p>
            Compare all postings recorded during the inclusive UTC dates. Use
            the header <code>reference,rack,action,amount_cents</code> and
            actions book, release or repay.
          </p>
          <label>
            CSV file
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file)
                  void run(async () => {
                    if (file.size > 500000) throw Error("File exceeds 500 KB");
                    setCsv(await file.text());
                  });
              }}
            />
          </label>
          <label>
            Statement CSV
            <textarea
              value={csv}
              required
              rows={5}
              maxLength={500000}
              onChange={(e) => setCsv(e.target.value)}
            />
          </label>
          <label>
            Optional converter provenance manifest
            <input
              type="file"
              accept=".json,application/json"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file)
                  void run(async () => {
                    if (file.size > 10000000)
                      throw Error("Manifest file exceeds 10 MB");
                    setManifestText(await file.text());
                  });
              }}
            />
            <textarea
              name="conversion_manifest"
              value={manifestText}
              rows={4}
              maxLength={10000000}
              onChange={(e) => setManifestText(e.target.value)}
            />
          </label>
          <p>
            Paste or select the offline converter's manifest JSON to bind its
            status and source references to this CSV. The match does not
            authenticate the source or verify cash settlement.
          </p>
          <button disabled={busy}>Compare statement</button>
        </form>
      </details>
      {statement && (
        <>
          <label>
            Saved statement
            <select
              value={statement.id}
              onChange={(e) => {
                setCurrent(e.target.value);
                setSelected("");
              }}
            >
              {statements.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.reference}
                </option>
              ))}
            </select>
          </label>
          <p>
            {statement.period_start} through {statement.period_end} UTC ·{" "}
            {statement.lines.filter((x) => x.status === "matched").length}{" "}
            matched ·{" "}
            {statement.lines.filter((x) => x.status !== "matched").length}{" "}
            exceptions ·{" "}
            {usd(statement.lines.reduce((s, x) => s + x.affected_cents, 0))}{" "}
            affected at import
          </p>
          <details>
            <summary>Statement source</summary>
            <p>
              {statement.source_status ?? "SOURCE STATUS UNKNOWN"} · CSV supplied by{" "}
              {statement.imported_by} at {statement.imported_at}. Its digest records
              the imported bytes; source authenticity is not independently verified.
            </p>
            <code>{statement.source_sha256}</code>
            <pre>{statement.csv_text}</pre>
            {statement.conversion_manifest && (
              <>
                <h3>Conversion provenance</h3>
                <p>
                  {statement.conversion_manifest_status ?? "MANIFEST STATUS UNKNOWN"} ·{" "}
                  {statement.conversion_manifest.evidence_classification} ·{" "}
                  {statement.conversion_manifest.source_system} · source snapshot{" "}
                  <code>{statement.conversion_manifest.source_snapshot_sha256}</code>
                </p>
                <p>
                  Selected source statuses: {statement.conversion_manifest.included_source_statuses.join(", ") || "none"}.
                  Receipt evidence remains reported and unverified.
                </p>
                {statement.conversion_manifest_verification && (
                  <p>
                    Authorization signature verified for{" "}
                    {statement.conversion_manifest_verification.signer_reference} · key{" "}
                    <code>{statement.conversion_manifest_verification.key_id}</code> · pinned trust bundle{" "}
                    <code>{statement.conversion_manifest_verification.trust_bundle_sha256}</code>.
                    This verifies the attested bytes, not human or legal authority.
                  </p>
                )}
                <ul>
                  {statement.conversion_manifest.limitations.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
                <details>
                  <summary>Full conversion manifest</summary>
                  <pre>{JSON.stringify(statement.conversion_manifest, null, 2)}</pre>
                </details>
              </>
            )}
          </details>
          <table>
            <caption>Reconciled statement lines</caption>
            <thead>
              <tr>
                <th>Reference</th>
                <th>Statement</th>
                <th>Ledger</th>
                <th>Affected</th>
                <th>Disposition</th>
              </tr>
            </thead>
            <tbody>
              {statement.lines.map((r) => (
                <tr key={r.reference}>
                  <th>
                    <button
                      onClick={() => {
                        setSelected(r.reference);
                        setOutcome("explained");
                      }}
                    >
                      {r.reference}
                    </button>
                  </th>
                  {[r.statement, r.ledger].map((x, i) => (
                    <td key={i}>
                      {x
                        ? x.rack +
                          " · " +
                          x.action +
                          " · " +
                          usd(x.amount_cents)
                        : "Missing"}
                    </td>
                  ))}
                  <td>{usd(r.affected_cents)}</td>
                  <td>
                    {statusLabels[r.status]} ·{" "}
                    {r.disposition?.outcome ??
                      (r.status === "matched" ? "complete" : "open")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {line && (
            <div key={statement.id + line.reference}>
              <h3>Review {line.reference}</h3>
              <p>
                {statusLabels[line.status]} · {usd(line.affected_cents)}{" "}
                affected · CSV line {line.statement?.csv_line ?? "absent"} ·
                ledger sequence {line.ledger?.sequence ?? "absent"}
              </p>
              {!!line.ledger?.adjustments?.length && (
                <p>
                  Includes corrective receipts{" "}
                  {line.ledger.adjustments.join(", ")}
                </p>
              )}
              <section aria-label="Repayment source and decision links">
                <h4>Source and decision lineage</h4>
                {lineSourceRows.length === 1 ? (
                  <>
                    <p>
                      Manifest {lineSourceRows[0].classification} row · {lineSourceRows[0].source_status} · source record{" "}
                      {lineSourceRows[0].source_record_reference ?? "reference absent"} · reported row amount{" "}
                      {lineSourceRows[0].amount_cents != null ? usd(lineSourceRows[0].amount_cents) : "not mapped"}
                    </p>
                    <p>Source record SHA-256: <code>{lineSourceRows[0].source_record_sha256 ?? "not mapped"}</code></p>
                    <p>Statement source snapshot SHA-256: <code>{statement.conversion_manifest?.source_snapshot_sha256}</code></p>
                  </>
                ) : lineSourceRows.length > 1 ? (
                  <p role="alert">Multiple manifest rows claim this transaction reference; source-row mapping is ambiguous.</p>
                ) : (
                  <p>No unique declared conversion-manifest row is linked to this transaction.</p>
                )}
                {line.ledger?.review_id && (
                  <p>
                    <Link href={`${base}/draws?review_id=${encodeURIComponent(line.ledger.review_id)}`}>
                      Open associated draw decision
                    </Link>
                    {" "}· internal facility ledger link; it does not establish lender funding or settlement.
                  </p>
                )}
                <p className="muted">
                  The manifest and snapshot bind supplied bytes and declared row mappings. They do not authenticate the source authority or prove cash settlement.
                </p>
              </section>
              {line.disposition ? (
                <>
                  <p>
                    {line.disposition.officer} ·{" "}
                    {line.disposition.evidence_status ?? "EVIDENCE STATUS UNKNOWN"} ·{" "}
                    {line.disposition.rationale} · {line.disposition.evidence}
                  </p>
                  {line.disposition.outcome === "corrected" && (
                    <div aria-label="Repayment ledger correction posting">
                      <p>
                        Ledger adjustment {usd(line.affected_cents)} ·{" "}
                        {line.disposition.ledger_posting_status ?? "POSTED STATUS UNKNOWN"} · ledger record{" "}
                        {line.disposition.receipt_sequence} ·{" "}
                        {line.disposition.receipt_reference}
                      </p>
                      <p>
                        This adjusts the servicing ledger from officer-reported
                        confirmation text; cash settlement is not verified.
                      </p>
                      <p>
                        Available capacity{" "}
                        {usd(line.disposition.available_before_cents!)} →{" "}
                        {usd(line.disposition.available_after_cents!)}
                      </p>
                      <blockquote>
                        {line.disposition.confirmation_text}
                      </blockquote>
                    </div>
                  )}
                  {line.disposition.case_id && (
                    <Link href={"/recovery/" + line.disposition.case_id}>
                      Open linked recovery case
                    </Link>
                  )}
                </>
              ) : (
                line.status !== "matched" && (
                  <form onSubmit={dispose}>
                    <label>
                      Exception disposition
                      <select
                        value={outcome}
                        onChange={(e) => setOutcome(e.target.value)}
                      >
                        <option value="explained">Document explanation</option>
                        {line.status === "amount_mismatch" &&
                          line.ledger?.action === "repay" &&
                          line.statement!.amount_cents >
                            line.ledger.amount_cents && (
                            <option value="corrected">
                              Post confirmed repayment difference (cash unverified)
                            </option>
                          )}
                        <option value="escalated">Escalate to recovery</option>
                      </select>
                    </label>
                    {outcome === "corrected" && (
                      <>
                        <p>
                          Apply {usd(line.affected_cents)} to{" "}
                          {line.ledger?.rack}.{" "}
                          {line.ledger?.redraw_policy === "revolving"
                            ? "Available capacity increases by this amount."
                            : "Repaid principal retires capacity under this facility."}
                        </p>
                        <label>
                          Cash confirmation text (officer-reported; not receipt verification)
                          <textarea
                            required
                            name="confirmation"
                            maxLength={4000}
                          />
                        </label>
                      </>
                    )}
                    {outcome === "escalated" && (
                      <label>
                        Confirmed recovery trigger
                        <select required name="trigger" defaultValue="">
                          <option value="" disabled>
                            Select confirmed event
                          </option>
                          <option value="borrower_default">
                            Borrower default
                          </option>
                          <option value="offtaker_default">
                            Offtaker default
                          </option>
                          <option value="hardware_damage">
                            Hardware damage
                          </option>
                        </select>
                      </label>
                    )}
                    <label>
                      Supporting evidence reference
                      <input required maxLength={1000} name="evidence" />
                    </label>
                    <p className="muted">
                      Evidence references and officer statements are retained as
                      assertions; the application does not authenticate them.
                    </p>
                    <label>
                      Officer rationale
                      <textarea required maxLength={2000} name="rationale" />
                    </label>
                    <button disabled={busy}>
                      {outcome === "corrected"
                        ? "Post corrective repayment (cash unverified)"
                        : "Record disposition"}
                    </button>
                  </form>
                )
              )}
            </div>
          )}
        </>
      )}
      <h2>Independent facility review</h2>
      <p>
        Seal the underwriting evidence, rack decisions, capacity ledger,
        statements, monitoring signals and recovery history as one dated review
        file.
      </p>
      <button
        disabled={busy}
        onClick={() =>
          void run(async () => {
            await api(base + "/facility-files", {});
            await load();
          })
        }
      >
        Seal facility record
      </button>
      {files.map((x) => (
        <div key={x.id} className="row">
          <span>
            {x.sealed_at} · <code>{x.sha256}</code>
          </span>
          <button
            disabled={busy}
            onClick={() => void run(() => download(x.id))}
          >
            Download facility record
          </button>
        </div>
      ))}
    </section>
  );
}
