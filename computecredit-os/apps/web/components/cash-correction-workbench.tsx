"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { usd } from "./credit-money";
import { Pill, WorkspaceSignIn } from "./shared";
import { Button } from "./ui/button";

type ExceptionRow = {
  kind: string;
  status: string;
  amount_cents: number;
  exception_sha256: string;
  deal_id?: string;
  source_reference?: string;
  facility_event_reference?: string;
  evidence_sha256?: string;
  prior_remittance_id?: string;
  prepared_by?: string;
  evidence_custodian?: string;
  reviewed_by?: string;
};
type Followup = {
  event_sha256: string;
  exception_sha256: string;
  action: string;
  disposition?: string | null;
  decision_reference: string;
  note: string;
  evidence_sha256?: string | null;
  reviewer: string;
  recorded_at: string;
};
type CustodyRecord = {
  exception_sha256: string;
  evidence_sha256: string;
  custody_review?: { decision: string; reviewer: string; decision_reference: string; reason: string } | null;
};
type CashCorrection = {
  id: string;
  correction_sha256: string;
  amount_cents: number;
  evidence_classification: "SYNTHETIC_SCENARIO" | "REPORTED_UNVERIFIED";
  reason: string;
  prepared_by: string;
  recorded_at: string;
  application_status: string;
  applied_cents: number;
  outstanding_cents: number;
  application_count: number;
  basis_evidence_sha256: string;
  evidence_artifact: { status: string; evidence_sha256?: string };
  transaction_authority_artifact: { status: string; evidence_sha256?: string };
  origin_exception_binding?: { exception_sha256: string };
  review?: {
    decision: "approve_future_offset" | "reject";
    reviewed_by: string;
    reason: string;
    transaction_authority_decision: string;
    transaction_authority_reference: string;
    transaction_authority_evidence_sha256: string;
  } | null;
};
type PackageResponse = {
  record: {
    cash_exception_ledger?: { entries?: ExceptionRow[] };
  };
  sha256: string;
};
type EvidenceDraft = { file: File; digest: string; base64: string };

const rootFor = (poolId: string) =>
  `/portfolio/abs-pools/${encodeURIComponent(poolId)}/remittances`;

async function readEvidence(file: File): Promise<EvidenceDraft> {
  if (!file.size || file.size > 1_048_576) {
    throw new Error("Choose an evidence file between 1 byte and 1 MiB.");
  }
  const bytes = new Uint8Array(await file.arrayBuffer());
  const digestBytes = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const digest = Array.from(digestBytes, (value) => value.toString(16).padStart(2, "0")).join("");
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
  }
  return { file, digest, base64: btoa(binary) };
}

export default function CashCorrectionWorkbench({ poolId }: { poolId: string }) {
  const [corrections, setCorrections] = useState<CashCorrection[]>([]);
  const [packageData, setPackageData] = useState<PackageResponse | null>(null);
  const [followups, setFollowups] = useState<Followup[]>([]);
  const [custodyRecords, setCustodyRecords] = useState<Record<string, CustodyRecord[]>>({});
  const [loadingPackage, setLoadingPackage] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const root = useMemo(() => rootFor(poolId), [poolId]);

  const refreshCorrections = useCallback(async () => {
    const rows = await api(`${root}/cash-corrections?pool_id=${encodeURIComponent(poolId)}`);
    setCorrections(rows);
  }, [poolId, root]);

  useEffect(() => {
    void refreshCorrections().catch((reason) =>
      setError(reason instanceof Error ? reason.message : String(reason)),
    );
  }, [refreshCorrections]);

  async function loadPackage() {
    setLoadingPackage(true);
    setError("");
    setNotice("");
    try {
      const data: PackageResponse = await api(`${root}/investor-package`);
      const history = await api(
        `${root}/cash-exception-ledger/${encodeURIComponent(data.sha256)}/follow-ups?pool_id=${encodeURIComponent(poolId)}`,
      );
      setPackageData(data);
      setFollowups(history.events ?? []);
      setCustodyRecords(groupCustody(history.evidence_custody ?? []));
      setNotice("Sealed package snapshot loaded. Its exceptions are ready for review.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setLoadingPackage(false);
    }
  }

  const entries = packageData?.record.cash_exception_ledger?.entries ?? [];
  return (
    <section className="panel sd-card" aria-labelledby="cash-correction-title">
      <div className="row between">
        <div>
          <h2 id="cash-correction-title">Post-collection cash corrections</h2>
          <p className="muted">
            Review a disputed, previously allocated receipt against its sealed investor package. Corrections are
            append-only and apply only as a future internal offset after an independent review.
          </p>
        </div>
        <Button variant="secondary" onClick={() => void loadPackage()} disabled={loadingPackage}>
          {loadingPackage ? "Loading package…" : "Load sealed exception ledger"}
        </Button>
      </div>
      {error && <p role="alert">{error}</p>}
      <WorkspaceSignIn visible={error.includes("Workspace access required")} />
      {notice && <p role="status">{notice}</p>}
      {packageData && (
        <p className="muted">
          Package SHA-256 <code>{packageData.sha256}</code> · package and ledger remain immutable snapshots.
        </p>
      )}
      {packageData && !entries.length && <p className="muted">This sealed package has no cash exceptions to review.</p>}
      {packageData && entries.map((entry) => (
        <CashExceptionReview
          key={`${packageData.sha256}:${entry.exception_sha256}`}
          poolId={poolId}
          root={root}
          packageSha256={packageData.sha256}
          entry={entry}
          events={followups.filter((event) => event.exception_sha256 === entry.exception_sha256)}
          custodyRecords={custodyRecords[entry.exception_sha256] ?? []}
          hasCorrection={corrections.some((item) => item.origin_exception_binding?.exception_sha256 === entry.exception_sha256)}
          onSaved={async () => {
            await refreshCorrections();
            const history = await api(
              `${root}/cash-exception-ledger/${encodeURIComponent(packageData.sha256)}/follow-ups?pool_id=${encodeURIComponent(poolId)}`,
            );
            setFollowups(history.events ?? []);
            setCustodyRecords(groupCustody(history.evidence_custody ?? []));
          }}
        />
      ))}
      <div className="panel sd-card" aria-label="Recorded cash corrections">
        <h3>Recorded correction proposals</h3>
        {!corrections.length ? <p className="muted">No correction proposals are recorded for this pool.</p> : corrections.map((correction) => (
          <CorrectionReviewCard key={correction.id} root={root} poolId={poolId} correction={correction} onSaved={refreshCorrections} />
        ))}
      </div>
      <p className="muted">
        A digest match proves that reviewed bytes match the recorded digest. It does not establish source authority,
        permission, legal effect, cash settlement, or institutional acceptance.
      </p>
    </section>
  );
}

function groupCustody(records: CustodyRecord[]): Record<string, CustodyRecord[]> {
  return records.reduce<Record<string, CustodyRecord[]>>((groups, item) => {
    (groups[item.exception_sha256] ??= []).push(item);
    return groups;
  }, {});
}

function CashExceptionReview({
  poolId, root, packageSha256, entry, events, custodyRecords, hasCorrection, onSaved,
}: {
  poolId: string; root: string; packageSha256: string; entry: ExceptionRow;
  events: Followup[]; custodyRecords: CustodyRecord[]; hasCorrection: boolean; onSaved: () => Promise<void>;
}) {
  const [file, setFile] = useState<EvidenceDraft | null>(null);
  const [classification, setClassification] = useState<"SYNTHETIC_SCENARIO" | "REPORTED_UNVERIFIED">("REPORTED_UNVERIFIED");
  const [label, setLabel] = useState("");
  const [decisionReference, setDecisionReference] = useState("");
  const [note, setNote] = useState("");
  const [localNotice, setLocalNotice] = useState("");
  const [localError, setLocalError] = useState("");
  const [busy, setBusy] = useState(false);
  const evidenceEndpoint = `${root}/cash-exception-ledger/${encodeURIComponent(packageSha256)}/follow-ups/${encodeURIComponent(entry.exception_sha256)}/evidence`;
  const custody = custodyRecords.find((item) => item.evidence_sha256 === file?.digest);
  const correctionFollowup = events.find((event) => event.action === "reconciliation_finding" && event.disposition === "seek_correction");
  const eligible = entry.kind === "SOURCE_CASH_EXCEPTION" && entry.status === "RECEIPT_DISPUTED_AFTER_ALLOCATION" && entry.prior_remittance_id && entry.deal_id && entry.facility_event_reference && entry.evidence_sha256;

  async function chooseFile(next: File | undefined) {
    setLocalError(""); setLocalNotice(""); setFile(null);
    if (!next) return;
    try { setFile(await readEvidence(next)); setLabel(next.name); }
    catch (reason) { setLocalError(reason instanceof Error ? reason.message : String(reason)); }
  }

  async function uploadEvidence(event: FormEvent) {
    event.preventDefault(); if (!file || !label.trim()) return;
    setBusy(true); setLocalError(""); setLocalNotice("");
    try {
      await api(evidenceEndpoint, {
        evidence_sha256: file.digest, evidence_classification: classification,
        media_type: file.file.type || "application/octet-stream", label: label.trim(), content_base64: file.base64,
      });
      setLocalNotice("Evidence bytes retained in the package custody record. Source authority remains unverified.");
      await onSaved();
    } catch (reason) { setLocalError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  async function reviewEvidence(decision: "accept_for_internal_review" | "reject") {
    if (!file) return;
    setBusy(true); setLocalError(""); setLocalNotice("");
    try {
      await api(`${evidenceEndpoint}/${encodeURIComponent(file.digest)}/review`, {
        decision, decision_reference: decisionReference.trim(), reason: note.trim(),
      });
      setLocalNotice(`Evidence custody decision recorded: ${decision}.`); await onSaved();
    } catch (reason) { setLocalError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  async function recordFinding(event: FormEvent) {
    event.preventDefault(); if (!file) return;
    setBusy(true); setLocalError(""); setLocalNotice("");
    try {
      await api(`${root}/cash-exception-ledger/${encodeURIComponent(packageSha256)}/follow-ups?pool_id=${encodeURIComponent(poolId)}`, {
        exception_sha256: entry.exception_sha256, action: "reconciliation_finding", disposition: "seek_correction",
        decision_reference: decisionReference.trim(), note: note.trim(), evidence_sha256: file.digest,
      });
      setLocalNotice("Correction finding recorded against this exact sealed exception."); await onSaved();
    } catch (reason) { setLocalError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  return (
    <article className="panel sd-card" aria-label={`Cash exception ${entry.exception_sha256}`}>
      <div className="row between"><h3>{entry.kind.replaceAll("_", " ")}</h3><Pill value={entry.status} /></div>
      <p>{usd(entry.amount_cents)} · remittance {entry.prior_remittance_id ?? "not recorded"} · facility {entry.deal_id ?? "not recorded"}</p>
      <p>Posting {entry.facility_event_reference ?? "not recorded"} · receipt {entry.source_reference ?? "not recorded"}</p>
      <p className="muted">Exception SHA-256 <code>{entry.exception_sha256}</code> · dispute event <code>{entry.evidence_sha256 ?? "not recorded"}</code></p>
      {events.map((event) => <p className="muted" key={event.event_sha256}>
        Follow-up {event.action}{event.disposition ? ` · ${event.disposition}` : ""} · {event.decision_reference} · reviewer {event.reviewer} · event <code>{event.event_sha256}</code>
      </p>)}
      {eligible ? <>
        <h4>1. Retain and review the finding evidence</h4>
        <p className="muted">Choose a separate custodian and reviewer. A custody decision covers byte integrity and internal workflow use only.</p>
        {!file && <p><label>Evidence file (select retained bytes to verify the digest) <input type="file" onChange={(event) => void chooseFile(event.target.files?.[0])} /></label></p>}
        {!custody && <form onSubmit={(event) => void uploadEvidence(event)}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <label>Evidence class <select value={classification} onChange={(event) => setClassification(event.target.value as typeof classification)}><option value="REPORTED_UNVERIFIED">Reported, unverified</option><option value="SYNTHETIC_SCENARIO">Synthetic scenario</option></select></label>
            <label>Evidence label <input required value={label} onChange={(event) => setLabel(event.target.value)} /></label>
          </div>
          {file && <p>SHA-256 <code>{file.digest}</code> · {file.file.size} bytes</p>}
          <Button type="submit" disabled={busy || !file}>Retain exception evidence</Button>
        </form>}
        {custody && <p>Custody review {custody.custody_review?.decision ?? "awaiting separate review"} · reviewer {custody.custody_review?.reviewer ?? "not recorded"} · digest <code>{custody.evidence_sha256}</code></p>}
        {file && custody && !custody.custody_review && !correctionFollowup && <div>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <label>Decision reference <input required value={decisionReference} onChange={(event) => setDecisionReference(event.target.value)} /></label>
            <label>Review reason <input required value={note} onChange={(event) => setNote(event.target.value)} /></label>
          </div>
          <Button variant="secondary" disabled={busy || !decisionReference.trim() || !note.trim()} onClick={() => void reviewEvidence("accept_for_internal_review")}>Accept bytes for internal review</Button>{" "}
          <Button variant="secondary" disabled={busy || !decisionReference.trim() || !note.trim()} onClick={() => void reviewEvidence("reject")}>Reject evidence bytes</Button>
        </div>}
        {file && custody?.custody_review?.decision === "accept_for_internal_review" && !correctionFollowup && <form onSubmit={(event) => void recordFinding(event)} style={{ marginTop: 12 }}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <label>Finding reference <input required value={decisionReference} onChange={(event) => setDecisionReference(event.target.value)} /></label>
            <label>Finding note <input required value={note} onChange={(event) => setNote(event.target.value)} /></label>
          </div>
          <Button type="submit" disabled={busy || !decisionReference.trim() || !note.trim()}>Record finding: seek correction</Button>
        </form>}
        {file && custody?.custody_review?.decision === "reject" && <p role="alert">The retained bytes were rejected at custody review. A correction finding cannot cite them.</p>}
        {correctionFollowup && <p role="status">Correction finding is recorded. Its event digest is bound into any proposal created below.</p>}
        {correctionFollowup && !hasCorrection && (
          <CorrectionProposalForm poolId={poolId} root={root} entry={entry} packageSha256={packageSha256} followup={correctionFollowup} file={file} classification={classification} onSaved={onSaved} />
        )}
      </> : <p className="muted">This exception is not eligible for a servicing-repayment correction. The backend holds proposals unless the exact prior allocation and dispute evidence match.</p>}
      {localError && <p role="alert">{localError}</p>}
      {localNotice && <p role="status">{localNotice}</p>}
    </article>
  );
}

function CorrectionProposalForm({
  poolId, root, entry, packageSha256, followup, file, classification, onSaved,
}: {
  poolId: string; root: string; entry: ExceptionRow; packageSha256: string;
  followup: Followup; file: EvidenceDraft | null;
  classification: "SYNTHETIC_SCENARIO" | "REPORTED_UNVERIFIED"; onSaved: () => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  async function create(event: FormEvent) {
    event.preventDefault(); if (!file || !entry.deal_id || !entry.prior_remittance_id || !entry.facility_event_reference || !entry.evidence_sha256) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const correction: CashCorrection = await api(`${root}/cash-corrections?pool_id=${encodeURIComponent(poolId)}`, {
        source_remittance_id: entry.prior_remittance_id,
        deal_id: entry.deal_id,
        source_type: "servicing_repay",
        posting_reference: entry.facility_event_reference,
        amount_cents: entry.amount_cents,
        evidence_classification: classification,
        dispute_event_sha256: entry.evidence_sha256,
        origin_package_sha256: packageSha256,
        origin_exception_sha256: entry.exception_sha256,
        origin_followup_event_sha256: followup.event_sha256,
        basis_evidence_sha256: file.digest,
        reason: reason.trim(),
      });
      await api(`${root}/cash-corrections/${encodeURIComponent(correction.id)}/evidence?pool_id=${encodeURIComponent(poolId)}`, {
        evidence_sha256: file.digest, evidence_classification: classification,
        media_type: file.file.type || "application/octet-stream", label: file.file.name,
        content_base64: file.base64,
      });
      setNotice("Immutable correction proposal and its evidence bytes are recorded. Transaction authority still needs a separate document and review.");
      await onSaved();
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }
  return <section aria-label="Prepare correction proposal" style={{ borderTop: "1px solid var(--line)", marginTop: 12, paddingTop: 12 }}>
    <h4>2. Prepare the future-offset proposal</h4>
    <p className="muted">The proposal binds the exact remittance, posting, cents, dispute event, package, exception and finding digests.</p>
    <form onSubmit={(event) => void create(event)}>
      <label>Correction reason <textarea required maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} /></label>{" "}
      <Button type="submit" disabled={busy || !file || !reason.trim()}>{busy ? "Recording…" : "Record correction proposal"}</Button>
    </form>
    {error && <p role="alert">{error}</p>}
    <WorkspaceSignIn visible={error.includes("Workspace access required")} />
    {notice && <p role="status">{notice}</p>}
  </section>;
}

function CorrectionReviewCard({ root, poolId, correction, onSaved }: {
  root: string; poolId: string; correction: CashCorrection; onSaved: () => Promise<void>;
}) {
  const [file, setFile] = useState<EvidenceDraft | null>(null);
  const [label, setLabel] = useState("");
  const [decision, setDecision] = useState<"approve_future_offset" | "reject">("reject");
  const [authorityDecision, setAuthorityDecision] = useState("not_established");
  const [authorityReference, setAuthorityReference] = useState("");
  const [reason, setReason] = useState("");
  const [decisionReference, setDecisionReference] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const endpoint = `${root}/cash-corrections/${encodeURIComponent(correction.id)}`;
  const reviewed = Boolean(correction.review);

  async function selectFile(next: File | undefined) {
    setError(""); setNotice(""); setFile(null);
    if (!next) return;
    try { setFile(await readEvidence(next)); setLabel(next.name); }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
  }

  async function uploadAuthority(event: FormEvent) {
    event.preventDefault(); if (!file || !label.trim()) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api(`${endpoint}/authority-evidence?pool_id=${encodeURIComponent(poolId)}`, {
        evidence_sha256: file.digest, evidence_classification: correction.evidence_classification,
        media_type: file.file.type || "application/octet-stream", label: label.trim(), content_base64: file.base64,
      });
      setNotice("Transaction-authority document bytes retained. The document's legal effect remains unverified."); await onSaved();
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  async function recordReview(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    try {
      await api(`${endpoint}/review?pool_id=${encodeURIComponent(poolId)}`, {
        decision, reason: reason.trim(),
        transaction_authority_decision: decision === "approve_future_offset" ? authorityDecision : "not_established",
        transaction_authority_reference: authorityReference.trim() || decisionReference.trim(),
        transaction_authority_evidence_sha256: correction.transaction_authority_artifact?.evidence_sha256 ?? file?.digest ?? "0".repeat(64),
      });
      setNotice("Independent correction review recorded. This internal record does not establish legal authority or settlement."); await onSaved();
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  return <article style={{ borderTop: "1px solid var(--line)", paddingTop: 12, marginTop: 12 }}>
    <div className="row between"><strong>{correction.application_status.replaceAll("_", " ")}</strong><Pill value={correction.evidence_classification} /></div>
    <p>{usd(correction.amount_cents)} proposal · {usd(correction.applied_cents)} applied internally · {usd(correction.outstanding_cents)} outstanding · {correction.application_count} future applications</p>
    <p>{correction.reason}</p>
    <p className="muted">Correction SHA-256 <code>{correction.correction_sha256}</code> · prepared by {correction.prepared_by}</p>
    <p>Basis evidence · {correction.evidence_artifact.status} · <code>{correction.evidence_artifact.evidence_sha256 ?? correction.basis_evidence_sha256}</code></p>
    <p>Authority document · {correction.transaction_authority_artifact.status}{correction.transaction_authority_artifact.evidence_sha256 ? <> · <code>{correction.transaction_authority_artifact.evidence_sha256}</code></> : null}</p>
    {!reviewed && <>
      {!correction.transaction_authority_artifact.evidence_sha256 && <form onSubmit={(event) => void uploadAuthority(event)}>
        <h4>Retain the transaction-authority document</h4>
        <p className="muted">An approver must cite separately retained bytes. Uploading bytes does not establish legal authority.</p>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}><label>Authority document <input type="file" required onChange={(event) => void selectFile(event.target.files?.[0])} /></label><label>Document label <input required value={label} onChange={(event) => setLabel(event.target.value)} /></label></div>
        {file && <p>SHA-256 <code>{file.digest}</code> · {file.file.size} bytes</p>}
        <Button type="submit" disabled={busy || !file}>Retain authority document</Button>
      </form>}
      <form onSubmit={(event) => void recordReview(event)} style={{ marginTop: 12 }}>
        <h4>Independent correction decision</h4>
        <p className="muted">The reviewer must differ from the proposal preparer and all receipt reviewers. Approval requires retained basis and authority bytes plus an affirmative permission decision.</p>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <label>Decision <select value={decision} onChange={(event) => setDecision(event.target.value as typeof decision)}><option value="reject">Reject proposal</option><option value="approve_future_offset">Approve future internal offset</option></select></label>
          {decision === "approve_future_offset" && <label>Authority finding <select value={authorityDecision} onChange={(event) => setAuthorityDecision(event.target.value)}><option value="not_established">Not established</option><option value="permitted_for_future_offset">Permitted for future offset</option><option value="prohibited">Prohibited</option></select></label>}
          <label>Authority reference <input required value={authorityReference} onChange={(event) => setAuthorityReference(event.target.value)} /></label>
          <label>Decision reference <input required value={decisionReference} onChange={(event) => setDecisionReference(event.target.value)} /></label>
        </div>
        <p><label>Reviewer reason <textarea required maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} /></label></p>
        <Button type="submit" disabled={busy || !reason.trim() || !decisionReference.trim() || !authorityReference.trim() || (decision === "approve_future_offset" && (authorityDecision !== "permitted_for_future_offset" || !correction.transaction_authority_artifact?.evidence_sha256))}>Record independent review</Button>
      </form>
    </>}
    {correction.review && <p role="status">Review {correction.review.decision} · reviewer {correction.review.reviewed_by} · {correction.review.reason} · authority {correction.review.transaction_authority_decision} ({correction.review.transaction_authority_reference})</p>}
    {error && <p role="alert">{error}</p>}
    <WorkspaceSignIn visible={error.includes("Workspace access required")} />
    {notice && <p role="status">{notice}</p>}
  </article>;
}
