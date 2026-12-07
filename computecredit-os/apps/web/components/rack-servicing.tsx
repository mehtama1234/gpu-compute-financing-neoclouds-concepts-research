"use client";
import { FormEvent, useState, useEffect } from "react";
import { api, clearPendingIdempotencyKey, retryPathForError } from "./api";
import { RequestError, WorkspaceSignIn } from "./shared";
import { usd, parseCents } from "./credit-money";

type Action = "book" | "release" | "repay";
const labels: Record<Action, string> = {
  book: "Book advance",
  release: "Release reservation",
  repay: "Record repayment",
};
type Rack = {
  rack: string;
  reserved_cents: number;
  outstanding_cents: number;
  repaid_cents: number;
};
type Balance = {
  available_cents: number;
  total_reserved_cents: number;
  total_outstanding_cents: number;
  retired_cents: number;
};
type Entry = {
  sequence: number;
  correction?: {
    original_reference: string;
    csv_line: number;
    evidence: string;
  };
  rack: string;
  action: Action;
  amount_cents: number;
  reference: string;
  receipt_status?: string;
  receipt_review?: {
    status: string;
    receipt_reference: string;
    amount_cents: number;
    source_identity: string;
    source_authority: string;
    evidence_sha256: string;
    settled_at: string;
    verified_by: string;
    verified_at: string;
    review_version?: number;
    review_attestation?: { signer_role?: string; key_id?: string };
    source_attestation?: { evidence_classification?: string; attestation?: { signer_reference?: string; key_id?: string } } | null;
    source_attestation_status?: string;
  };
  receipt_review_history?: Array<{ action: string; status: string; reason: string; verified_by: string; verified_at: string; event_sha256: string }>;
  officer: string;
  recorded_at: string;
  rack_before: Rack;
  rack_after: Rack;
  facility_before: Balance;
  facility_after: Balance;
};
type Ledger = {
  racks: Rack[];
  history: Entry[];
  facility: Balance;
  redraw_policy: "revolving" | "non_revolving";
  version: string;
};

export default function RackServicing({
  route,
  ledgerRevision,
}: {
  route: string;
  ledgerRevision: number;
}) {
  const [ledger, setLedger] = useState<Ledger | null>(null),
    [rack, setRack] = useState(""),
    [action, setAction] = useState<Action>("book");
  const [amount, setAmount] = useState(""),
    [reference, setReference] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [retryPath, setRetryPath] = useState<string | null>(null);
  const [receiptCredential, setReceiptCredential] = useState("");
  const [receiptReference, setReceiptReference] = useState("");
  const [receiptSourceIdentity, setReceiptSourceIdentity] = useState("");
  const [receiptSourceAuthority, setReceiptSourceAuthority] = useState("");
  const [receiptEvidenceHash, setReceiptEvidenceHash] = useState("");
  const [receiptSettledAt, setReceiptSettledAt] = useState("");
  const [receiptSourceAttestation, setReceiptSourceAttestation] = useState("");
  const [reviewEventCredential, setReviewEventCredential] = useState("");
  const [reviewEventReason, setReviewEventReason] = useState("");
  const [reviewEventAction, setReviewEventAction] = useState<"dispute" | "amend">("dispute");
  const [amendedReceiptJson, setAmendedReceiptJson] = useState("");
  useEffect(() => {
    let active = true;
    api(route)
      .then((v: Ledger) => {
        if (active) setLedger(v);
      })
      .catch((e) => {
        if (active) setError(String(e));
      });
    return () => {
      active = false;
    };
  }, [route, ledgerRevision]);
  async function refresh() {
    setLedger(await api(route));
  }
  const line = ledger?.racks.find((r) => r.rack === rack) ?? ledger?.racks[0];
  const limit = line
    ? action === "repay"
      ? line.outstanding_cents
      : line.reserved_cents
    : 0;
  let cents = 0;
  try {
    cents = parseCents(amount);
  } catch {
    cents = 0;
  }
  const valid = cents > 0 && cents <= limit;
  async function post(e: FormEvent) {
    e.preventDefault();
    if (!ledger || !line || !valid || busy) return;
    setError("");
    setRetryPath(null);
    setBusy(true);
    try {
      await api(route, {
        version: ledger.version,
        rack: line.rack,
        action,
        amount_cents: cents,
        reference: reference.trim(),
      });
      await refresh();
      setAmount("");
      setReference("");
    } catch (e) {
      setError(String(e));
      setRetryPath(retryPathForError(e));
    } finally {
      setBusy(false);
    }
  }
  async function reviewReceipt(e: FormEvent, posting: Entry) {
    e.preventDefault();
    if (busy) return;
    const reviewPath =
      route.split("/draws/")[0] +
      "/servicing/" +
      encodeURIComponent(posting.reference) +
      "/verify-receipt";
    setError("");
    setRetryPath(null);
    setBusy(true);
    try {
      let sourceAttestation: Record<string, unknown> | null = null;
      if (receiptSourceAttestation.trim()) {
        const parsed: unknown = JSON.parse(receiptSourceAttestation);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("Source receipt attestation must be a JSON object");
        }
        sourceAttestation = parsed as Record<string, unknown>;
      }
      await api(
        reviewPath,
        {
          receipt_reference: receiptReference.trim(),
          amount_cents: posting.amount_cents,
          source_identity: receiptSourceIdentity.trim(),
          source_authority: receiptSourceAuthority.trim(),
          evidence_sha256: receiptEvidenceHash.trim(),
          settled_at: new Date(receiptSettledAt).toISOString(),
          source_attestation: sourceAttestation,
        },
        receiptCredential,
      );
      await refresh();
      setReceiptReference("");
      setReceiptSourceIdentity("");
      setReceiptSourceAuthority("");
      setReceiptEvidenceHash("");
      setReceiptSettledAt("");
      setReceiptSourceAttestation("");
      setReceiptCredential("");
    } catch (e) {
      setError(String(e));
      setRetryPath(retryPathForError(e));
    } finally {
      setBusy(false);
    }
  }
  async function allowNewAttempt() {
    if (retryPath) await clearPendingIdempotencyKey(retryPath);
    setRetryPath(null);
    setError("");
  }
  async function appendReceiptReviewEvent(e: FormEvent, posting: Entry) {
    e.preventDefault();
    if (busy || !reviewEventReason.trim()) return;
    setError("");
    setRetryPath(null);
    setBusy(true);
    try {
      const payload: Record<string, unknown> = {
        action: reviewEventAction,
        reason: reviewEventReason.trim(),
        disputed_fields: reviewEventAction === "dispute" ? ["receipt_reference", "source_attestation", "settlement"] : [],
      };
      if (reviewEventAction === "amend") {
        const receipt: unknown = JSON.parse(amendedReceiptJson);
        if (!receipt || typeof receipt !== "object" || Array.isArray(receipt)) throw new Error("Amended receipt must be a JSON object");
        payload.receipt = receipt;
      }
      const path = route.split("/draws/")[0] + "/servicing/" + encodeURIComponent(posting.reference) + "/receipt-review-events";
      await api(path, payload, reviewEventCredential);
      await refresh();
      setReviewEventReason("");
      setReviewEventCredential("");
      setAmendedReceiptJson("");
    } catch (e) {
      setError(String(e));
      setRetryPath(retryPathForError(e));
    } finally {
      setBusy(false);
    }
  }
  const restores =
    action === "release" ||
    (action === "repay" && ledger?.redraw_policy === "revolving");
  return (
    <section className="panel">
      <h3>Rack servicing ledger</h3>
      {error && (
        <RequestError
          error={error}
          retryPath={retryPath}
          allowNewAttempt={allowNewAttempt}
        />
      )}
      {ledger && (
        <>
          <p>
            {ledger.redraw_policy === "revolving"
              ? "Revolving facility · principal repayments restore availability."
              : "Non-revolving facility · principal repayments retire capacity."}
          </p>
          <table>
            <caption>Current facility balances</caption>
            <tbody>
              {[
                ["Available capacity", ledger.facility.available_cents],
                [
                  "Outstanding principal",
                  ledger.facility.total_outstanding_cents,
                ],
                ["Reserved", ledger.facility.total_reserved_cents],
                ["Retired capacity", ledger.facility.retired_cents],
              ].map(([name, value]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td>{usd(Number(value))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {line ? (
            <>
              <table>
                <caption>Racks on this authorization</caption>
                <thead>
                  <tr>
                    <th>Rack</th>
                    <th>Reserved</th>
                    <th>Booked principal outstanding</th>
                    <th>Principal repaid</th>
                  </tr>
                </thead>
                <tbody>
                  {ledger.racks.map((r) => (
                    <tr key={r.rack}>
                      <th scope="row">{r.rack}</th>
                      <td>{usd(r.reserved_cents)}</td>
                      <td>{usd(r.outstanding_cents)}</td>
                      <td>{usd(r.repaid_cents)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <form onSubmit={post}>
                <div className="row">
                  <label>
                    Servicing rack
                    <select
                      value={line.rack}
                      onChange={(e) => setRack(e.target.value)}
                    >
                      {ledger.racks.map((r) => (
                        <option key={r.rack}>{r.rack}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Servicing action
                    <select
                      value={action}
                      onChange={(e) => setAction(e.target.value as Action)}
                    >
                      {(Object.keys(labels) as Action[]).map((k) => (
                        <option key={k} value={k}>
                          {labels[k]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Posting amount USD
                    <input
                      required
                      inputMode="decimal"
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                    />
                  </label>
                </div>
                <label>
                  Posting reference
                  <input
                    required
                    maxLength={160}
                    value={reference}
                    onChange={(e) => setReference(e.target.value)}
                  />
                </label>
                <p>
                  Use a unique servicing statement or transaction line
                  reference. Maximum for this action: {usd(limit)}.
                </p>
                {valid && (
                  <p>
                    Available capacity after posting:{" "}
                    <strong>
                      {usd(
                        ledger.facility.available_cents +
                          (restores ? cents : 0),
                      )}
                    </strong>
                  </p>
                )}
                <button
                  className="button primary"
                  disabled={busy || !valid || !reference.trim()}
                >
                  Post servicing event
                </button>
              </form>
            </>
          ) : (
            <p>This authorization contains no rack reservation.</p>
          )}
          <h4>Posting history</h4>
          {ledger.history.length ? (
            <ol>
              {[...ledger.history].reverse().map((e) => (
                <li key={e.sequence}>
                  <strong>
                    {labels[e.action]} · {e.rack} · {usd(e.amount_cents)}
                  </strong>
                  <p>
                    {e.reference} · {e.officer} · {e.recorded_at}
                  </p>
                  {e.action === "repay" && (
                    <>
                      <p>Cash receipt status: {e.receipt_status ?? "UNKNOWN"}</p>
                      {e.receipt_review ? (
                        <>
                          <p>
                            SECOND-PERSON RECEIPT REVIEW RECORDED · {e.receipt_review.receipt_reference} · reviewer {e.receipt_review.verified_by} · {e.receipt_review.verified_at}
                          </p>
                          <p role="status">
                            Source receipt signature: {e.receipt_review.source_attestation_status ?? "NOT SUPPLIED"}
                            {e.receipt_review.source_attestation?.evidence_classification && ` · ${e.receipt_review.source_attestation.evidence_classification}`}
                            {e.receipt_review.source_attestation?.attestation?.signer_reference && ` · signer ${e.receipt_review.source_attestation.attestation.signer_reference}`}
                          </p>
                          <p role="status">
                            {e.receipt_review.review_version === 2
                              ? "SIGNED REVIEW CLAIM · OFFLINE TRUST VERIFICATION REQUIRED"
                              : "LEGACY UNSIGNED REVIEW CLAIM"}
                            {e.receipt_review.review_attestation?.signer_role &&
                              ` · platform key role ${e.receipt_review.review_attestation.signer_role}`}
                            {e.receipt_review.review_attestation?.key_id &&
                              ` · key ${e.receipt_review.review_attestation.key_id}`}
                          </p>
                          <small>
                            Receipt SHA-256 <code>{e.receipt_review.evidence_sha256}</code>. The application does not authenticate or store the underlying receipt bytes or prove settlement.
                          </small>
                          {!!e.receipt_review_history?.length && (
                            <ol aria-label="Receipt review event history">
                              {e.receipt_review_history.map((event) => (
                                <li key={event.event_sha256}>
                                  {event.action.toUpperCase()} · {event.status} · {event.verified_by} · {event.verified_at} · {event.reason}
                                </li>
                              ))}
                            </ol>
                          )}
                          <form onSubmit={(event) => void appendReceiptReviewEvent(event, e)}>
                            <h5>Append receipt dispute or amendment</h5>
                            <p>A separate custodian records an immutable review event. Amendments require source-signed receipt JSON and remain subject to offline trust verification.</p>
                            <label>Review event <select value={reviewEventAction} onChange={(event) => setReviewEventAction(event.target.value as "dispute" | "amend")}><option value="dispute">Dispute receipt</option><option value="amend">Amend receipt</option></select></label>
                            <label>Reason <input required maxLength={2000} value={reviewEventReason} onChange={(event) => setReviewEventReason(event.target.value)} /></label>
                            {reviewEventAction === "amend" && <label>Replacement receipt review JSON<textarea required rows={8} value={amendedReceiptJson} onChange={(event) => setAmendedReceiptJson(event.target.value)} placeholder='{"receipt_reference":"...","source_identity":"...","source_authority":"...","evidence_sha256":"...","settled_at":"...Z","amount_cents":100,"source_attestation":{}}' /></label>}
                            <label>Custodian credential or gateway assertion <input required type="password" value={reviewEventCredential} onChange={(event) => setReviewEventCredential(event.target.value)} /></label>
                            <button className="button" disabled={busy || !reviewEventReason.trim()}>Append immutable review event</button>
                          </form>
                        </>
                      ) : (
                        e.receipt_status === "POSTED_UNVERIFIED" && (
                          <form onSubmit={(event) => void reviewReceipt(event, e)}>
                            <h5>Review repayment receipt</h5>
                            <p>
                              A settlement reviewer other than the posting officer must inspect the receipt artifact outside this application. This form records the review claim; the artifact remains outside the application.
                            </p>
                            <label>
                              Custodian credential or gateway assertion
                              <input
                                required
                                type="password"
                                value={receiptCredential}
                                onChange={(event) => setReceiptCredential(event.target.value)}
                              />
                            </label>
                            <label>
                              Receipt reference
                              <input required maxLength={160} value={receiptReference} onChange={(event) => setReceiptReference(event.target.value)} />
                            </label>
                            <label>
                              Settlement source identity
                              <input required maxLength={200} value={receiptSourceIdentity} onChange={(event) => setReceiptSourceIdentity(event.target.value)} />
                            </label>
                            <label>
                              Settlement source authority
                              <input required maxLength={200} value={receiptSourceAuthority} onChange={(event) => setReceiptSourceAuthority(event.target.value)} />
                            </label>
                            <label>
                              Receipt artifact SHA-256
                              <input required pattern="[0-9a-f]{64}" value={receiptEvidenceHash} onChange={(event) => setReceiptEvidenceHash(event.target.value)} />
                            </label>
                            <label>
                              Settled at
                              <input required type="datetime-local" value={receiptSettledAt} onChange={(event) => setReceiptSettledAt(event.target.value)} />
                            </label>
                            <label>
                              Source-signed receipt attestation (JSON, optional until authorized intake is available)
                              <textarea
                                rows={6}
                                spellCheck={false}
                                value={receiptSourceAttestation}
                                onChange={(event) => setReceiptSourceAttestation(event.target.value)}
                                placeholder='Paste the source-signed object defined by servicing-receipt-attestation.schema.json'
                              />
                            </label>
                            <small>
                              The source signature is stored unchecked and must be reproduced offline with the separately pinned servicing receipt trust bundle. It does not establish cash settlement or legal authority.
                            </small>
                            <button className="button secondary" disabled={busy}>
                              Record independent receipt review
                            </button>
                          </form>
                        )
                      )}
                    </>
                  )}
                  {e.correction && (
                    <p>
                      Correction to {e.correction.original_reference} ·
                      Statement line {e.correction.csv_line} ·{" "}
                      {e.correction.evidence}
                    </p>
                  )}
                  <p>
                    Available {usd(e.facility_before.available_cents)} →{" "}
                    {usd(e.facility_after.available_cents)} · Rack reserved{" "}
                    {usd(e.rack_before.reserved_cents)} →{" "}
                    {usd(e.rack_after.reserved_cents)} · Rack principal{" "}
                    {usd(e.rack_before.outstanding_cents)} →{" "}
                    {usd(e.rack_after.outstanding_cents)}
                  </p>
                </li>
              ))}
            </ol>
          ) : (
            <p>No servicing events recorded.</p>
          )}
        </>
      )}
      <DrawDisbursementReconciliation route={route} />
      <button
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            await refresh();
          } catch (e) {
            setError(String(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        Refresh servicing balances
      </button>
    </section>
  );
}

type DisbursementStatement = {
  id: string;
  statement_reference: string;
  source_identity: string;
  source_authority: string;
  source_sha256: string;
  authorization_manifest_status: string;
  replay_commitment: { replay_basis_sha256: string; reconciliation_sha256: string };
  replay_review: {
    reviewer: string;
    decision: string;
    offline_report_sha256: string;
    source_authorization_status_claim: string;
  } | null;
  imported_at: string;
  imported_by: string;
  reconciliation: {
    status: string;
    booked_cents: number;
    allocated_cents: number;
    exception_count?: number;
    posting_reconciliations: {
      posting_reference: string;
      rack: string;
      booked_cents: number;
      allocated_cents: number;
      status: string;
    }[];
    unplanned_payment_rows: { line_reference: string; posting_reference: string; allocated_cents: number }[];
  };
};

function DrawDisbursementReconciliation({ route }: { route: string }) {
  const statementRoute = route.replace(/\/servicing$/, "/disbursement-statements");
  const instructionRoute = route.replace(/\/servicing$/, "/funding-instructions");
  const [statements, setStatements] = useState<DisbursementStatement[]>([]);
  const [reference, setReference] = useState("");
  const [sourceIdentity, setSourceIdentity] = useState("");
  const [sourceAuthority, setSourceAuthority] = useState("");
  const [authorizationManifest, setAuthorizationManifest] = useState("");
  const [importCredential, setImportCredential] = useState("");
  const [reviewCredential, setReviewCredential] = useState("");
  const [offlineReportSha, setOfflineReportSha] = useState("");
  const [trustBundleSha, setTrustBundleSha] = useState("");
  const [reviewSourceStatus, setReviewSourceStatus] = useState("");
  const [reviewRationale, setReviewRationale] = useState("");
  const [csvText, setCsvText] = useState("line_reference,payment_reference,instruction_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at\n");
  const [fundingInstruction, setFundingInstruction] = useState("");
  const [instructionCredential, setInstructionCredential] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  async function refreshStatements() {
    const value = await api(statementRoute);
    setStatements(value.statements);
  }
  useEffect(() => {
    void refreshStatements().catch((e) => setError(String(e)));
  }, [statementRoute]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      let parsedManifest: Record<string, unknown> | undefined;
      if (authorizationManifest.trim()) {
        const parsed: unknown = JSON.parse(authorizationManifest);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("Authorization manifest must be a JSON object.");
        }
        parsedManifest = parsed as Record<string, unknown>;
      }
      await api(statementRoute, {
        statement_reference: reference.trim(),
        source_identity: sourceIdentity.trim(),
        source_authority: sourceAuthority.trim(),
        csv_text: csvText,
        ...(parsedManifest ? { authorization_manifest: parsedManifest } : {}),
      }, importCredential.trim());
      await refreshStatements();
      setNotice("Disbursement statement reconciled and saved as an immutable observation.");
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function submitFundingInstruction(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const parsed: unknown = JSON.parse(fundingInstruction);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("Funding instruction must be a JSON object.");
      }
      await api(instructionRoute, { instruction: parsed }, instructionCredential.trim());
      setNotice("Signed funding instruction saved. Its source signature remains unchecked until offline verification with the pinned source trust bundle.");
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function submitReplayReview(event: FormEvent, statement: DisbursementStatement) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`${statementRoute}/${statement.id}/replay-review`, {
        replay_basis_sha256: statement.replay_commitment.replay_basis_sha256,
        reconciliation_sha256: statement.replay_commitment.reconciliation_sha256,
        offline_report_sha256: offlineReportSha.trim(),
        trust_bundle_sha256: trustBundleSha.trim() || null,
        source_authorization_status: reviewSourceStatus,
        decision: "confirmed",
        rationale: reviewRationale.trim(),
      }, reviewCredential.trim());
      await refreshStatements();
      setNotice("Second officer replay attestation recorded. The API stores the report digest as a reviewer claim.");
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return <section aria-label="Draw disbursement reconciliation" style={{ borderTop: "1px solid var(--border, #ddd)", marginTop: 16, paddingTop: 12 }}>
    <h4>Reconcile lender disbursements</h4>
    <p className="muted">Allocate each declared bank payment to exact booked rack postings and, when available, a recorded lender funding instruction. A payment may fund several postings and a posting may have multiple payments. The source labels and CSV digest do not authenticate bank authority or prove settlement.</p>
    {error && <p role="alert">{error}</p>}
    <WorkspaceSignIn visible={error.includes("Workspace access required")} />
    {notice && <p role="status">{notice}</p>}
    <form onSubmit={(event) => void submitFundingInstruction(event)}>
      <h5>Record lender funding instruction</h5>
      <p className="muted">Paste the source-signed JSON defined by <code>lender-funding-instruction.schema.json</code>. The API checks the draw authorization and rack amounts, then stores it immutably. It does not authenticate the lender signature or prove that payment was sent.</p>
      <label>Funding instruction custodian credential or gateway assertion<input required type="password" value={instructionCredential} onChange={(event) => setInstructionCredential(event.target.value)} /></label>
      <label>Signed lender funding instruction JSON<textarea required rows={5} value={fundingInstruction} onChange={(event) => setFundingInstruction(event.target.value)} /></label>
      <button className="button secondary" disabled={busy}>Record funding instruction</button>
    </form>
    <form onSubmit={(event) => void submit(event)}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <label>Statement reference<input required maxLength={160} value={reference} onChange={(event) => setReference(event.target.value)} /></label>
        <label>Source identity<input required maxLength={200} value={sourceIdentity} onChange={(event) => setSourceIdentity(event.target.value)} /></label>
        <label>Declared authority basis<input required maxLength={200} value={sourceAuthority} onChange={(event) => setSourceAuthority(event.target.value)} /></label>
      </div>
      <label>Statement importer custodian credential or gateway assertion<input required type="password" value={importCredential} onChange={(event) => setImportCredential(event.target.value)} /></label>
      <label>Payment allocation CSV<textarea required rows={5} maxLength={10_000_000} value={csvText} onChange={(event) => setCsvText(event.target.value)} /></label>
      <label>Optional signed source authorization manifest JSON<textarea rows={4} value={authorizationManifest} onChange={(event) => setAuthorizationManifest(event.target.value)} placeholder="Paste the source-signed manifest defined by the published schema" /></label>
      <p className="muted">The API checks manifest structure and exact statement bindings. Only offline verification with a separately pinned source trust bundle checks the signature.</p>
      <p className="muted">To link payments to a recorded lender instruction, use columns <code>line_reference,payment_reference,instruction_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at</code>. The legacy seven-column format remains available for prior statements but does not link payment lines to a funding instruction. Keep the original statement bytes with the institution's evidence record.</p>
      <button className="button secondary" disabled={busy}>Reconcile disbursement statement</button>
    </form>
    {statements.map((statement) => <article key={statement.id} style={{ borderTop: "1px solid var(--border, #ddd)", marginTop: 12, paddingTop: 8 }}>
      <strong>{statement.statement_reference} · {statement.reconciliation.status}</strong>
      <p>{usd(statement.reconciliation.allocated_cents)} allocated / {usd(statement.reconciliation.booked_cents)} booked · imported {statement.imported_at} by {statement.imported_by} · {statement.source_identity} · {statement.source_authority} · source authorization {statement.authorization_manifest_status}</p>
      <code>CSV SHA-256 {statement.source_sha256}</code>
      <p className="muted">Replay basis SHA-256 <code>{statement.replay_commitment.replay_basis_sha256}</code><br />Reconciliation SHA-256 <code>{statement.replay_commitment.reconciliation_sha256}</code></p>
      {statement.replay_review ? (
        <p role="status">Second officer {statement.replay_review.reviewer} recorded {statement.replay_review.decision} · report {statement.replay_review.offline_report_sha256} · source claim {statement.replay_review.source_authorization_status_claim}</p>
      ) : (
        <form onSubmit={(event) => void submitReplayReview(event, statement)}>
          <h5>Second officer offline replay review</h5>
          <p className="muted">Run the portable verifier on the downloaded facility package first. Enter the verifier report digest and the same external source trust-bundle pin used by that run. The API checks statement/replay hashes and records your signed review claim; it does not verify the external bundle authority.</p>
          <label>Second officer custodian credential or gateway assertion<input required type="password" value={reviewCredential} onChange={(event) => setReviewCredential(event.target.value)} /></label>
          <label>Offline verifier report SHA-256<input required pattern="[0-9a-f]{64}" value={offlineReportSha} onChange={(event) => setOfflineReportSha(event.target.value)} /></label>
          <label>Source authorization status from verifier<select required value={reviewSourceStatus} onChange={(event) => setReviewSourceStatus(event.target.value)}>
            <option value="">Select verifier result</option>
            <option value="SOURCE_AUTHORIZATION_NOT_SUPPLIED">Source authorization not supplied</option>
            <option value="SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED">Signature not checked</option>
            <option value="AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED">Signature checked against pinned trust bundle</option>
          </select></label>
          <label>Offline source trust-bundle SHA-256<input pattern="[0-9a-f]{64}" value={trustBundleSha} onChange={(event) => setTrustBundleSha(event.target.value)} /></label>
          <label>Second officer rationale<textarea required rows={2} value={reviewRationale} onChange={(event) => setReviewRationale(event.target.value)} /></label>
          <button className="button secondary" disabled={busy}>Record independent replay review</button>
        </form>
      )}
      <ul>{statement.reconciliation.posting_reconciliations.map((posting) => <li key={posting.posting_reference}>{posting.rack} · {posting.posting_reference} · {usd(posting.allocated_cents)} / {usd(posting.booked_cents)} · {posting.status}</li>)}</ul>
      {statement.reconciliation.unplanned_payment_rows.map((row) => <p key={row.line_reference}>Unplanned line {row.line_reference} → {row.posting_reference} · {usd(row.allocated_cents)}</p>)}
    </article>)}
  </section>;
}
