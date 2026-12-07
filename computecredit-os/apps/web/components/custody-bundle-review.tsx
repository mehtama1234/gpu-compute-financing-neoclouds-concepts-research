"use client";

import Link from "next/link";
import type { FormEvent } from "react";
import { useState } from "react";
import { api } from "./api";
import { RequestError, useError, WorkspaceSignIn } from "./shared";

const API_PATH = "/recovery/lifecycle-custody-bundle-reviews";
const REVIEW_FORMAT = "computecredit-lifecycle-custody-bundle-review/1";
const REVIEW_TRUST_FORMAT = "computecredit-lifecycle-custody-bundle-review-trust/1";
const REPORT_FORMAT = "computecredit-lifecycle-custody-evidence-bundle/1";

type ReplayReport = {
  format: string;
  status: string;
  bundle_sha256: string;
  manifest_sha256: string;
  custody_report: Record<string, unknown>;
  sha256: string;
};
type Review = {
  format: string;
  decision: "confirmed" | "disputed";
  operator_reference: string;
  reviewer_reference: string;
  bundle_sha256: string;
  replay_report_sha256: string;
  manifest_sha256: string;
  custody_report_sha256: string;
  key_id: string;
  algorithm: string;
  signature_hex: string;
};
type ReviewerTrust = {
  format: string;
  keys: {
    reviewer_reference: string;
    key_id: string;
    public_key_hex: string;
    status: string;
  }[];
};
type SelectedFile<T> = { file: File; value: T; sha256: string };
type Registration = {
  status: string;
  bundle_sha256: string;
  replay_report_sha256: string;
  manifest_sha256: string;
  custody_report_sha256: string;
  review_attestation_sha256: string;
  reviewer_trust_bundle_sha256: string;
  reviewer_reference: string;
  verified_by: string;
  decision: string;
  access_request_id: string;
  offline_signature_status: string;
  scope: string;
  review_attestation?: { signer_role?: string; key_id?: string };
};

function hexBytes(value: string, expectedBytes: number) {
  if (value.length !== expectedBytes * 2 || !/^[0-9a-f]+$/.test(value)) {
    throw new Error(`Expected ${expectedBytes} bytes of lowercase hexadecimal.`);
  }
  return Uint8Array.from(value.match(/.{2}/g)!, (pair) => parseInt(pair, 16));
}

async function sha256(raw: ArrayBuffer) {
  const value = await crypto.subtle.digest("SHA-256", raw);
  return Array.from(new Uint8Array(value), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    const object = value as Record<string, unknown>;
    return `{${Object.keys(object).sort().map((key) => `${JSON.stringify(key)}:${canonical(object[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

async function parseJsonFile<T>(file: File, limitBytes: number): Promise<SelectedFile<T>> {
  if (file.size > limitBytes) throw new Error(`${file.name} exceeds the local file size limit.`);
  const raw = await file.arrayBuffer();
  let value: T;
  try {
    value = JSON.parse(new TextDecoder().decode(raw)) as T;
  } catch {
    throw new Error(`${file.name} is not valid UTF-8 JSON.`);
  }
  return { file, value, sha256: await sha256(raw) };
}

async function verifyOfflineReview(bundleSha: string, report: ReplayReport, review: Review, trust: ReviewerTrust) {
  if (report.format !== REPORT_FORMAT || report.status !== "BUNDLE_BYTES_VERIFIED_AND_CUSTODY_REPLAYED") {
    throw new Error("Select the successful offline custody-bundle replay report.");
  }
  if (!/^[0-9a-f]{64}$/.test(report.sha256) || report.bundle_sha256 !== bundleSha) {
    throw new Error("Replay report does not bind to the selected bundle file.");
  }
  if (review.format !== REVIEW_FORMAT || review.algorithm !== "Ed25519") {
    throw new Error("Unsupported offline reviewer attestation.");
  }
  if (review.bundle_sha256 !== bundleSha || review.replay_report_sha256 !== report.sha256 ||
      review.manifest_sha256 !== report.manifest_sha256) {
    throw new Error("Offline reviewer attestation is bound to a different bundle or replay report.");
  }
  const custodyDigest = await sha256(new TextEncoder().encode(canonical(report.custody_report)).buffer);
  if (review.custody_report_sha256 !== custodyDigest) {
    throw new Error("Offline reviewer attestation does not bind to this custody report.");
  }
  const reportCore = { ...report } as Record<string, unknown>;
  delete reportCore.sha256;
  const reportDigest = await sha256(new TextEncoder().encode(canonical(reportCore)).buffer);
  if (report.sha256 !== reportDigest) throw new Error("Replay report self-digest is invalid.");
  if (review.operator_reference.trim() !== review.operator_reference ||
      review.reviewer_reference.trim() !== review.reviewer_reference ||
      !review.operator_reference || !review.reviewer_reference ||
      review.operator_reference === review.reviewer_reference) {
    throw new Error("Offline review must name distinct operator and reviewer references.");
  }
  if (review.decision !== "confirmed" && review.decision !== "disputed") {
    throw new Error("Offline review decision is invalid.");
  }
  if (trust.format !== REVIEW_TRUST_FORMAT || !Array.isArray(trust.keys)) {
    throw new Error("Unsupported reviewer trust bundle.");
  }
  const trustReferences = trust.keys.map((entry) => entry.reviewer_reference);
  const trustKeyIds = trust.keys.map((entry) => entry.key_id);
  if (trustReferences.some((value) => typeof value !== "string") ||
      new Set(trustReferences).size !== trustReferences.length ||
      new Set(trustKeyIds).size !== trustKeyIds.length ||
      trust.keys.some((entry) => !["active", "retired", "revoked"].includes(entry.status))) {
    throw new Error("Reviewer trust bundle contains invalid or duplicate key entries.");
  }
  const active = trust.keys.filter((entry) => entry.reviewer_reference === review.reviewer_reference && entry.status === "active");
  if (active.length !== 1 || active[0].key_id !== review.key_id) {
    throw new Error("Reviewer key is not uniquely active in the selected trust bundle.");
  }
  const publicBytes = hexBytes(active[0].public_key_hex, 32);
  const computedKeyId = (await sha256(publicBytes.buffer)).slice(0, 16);
  if (computedKeyId !== active[0].key_id) throw new Error("Reviewer trust key ID does not match its public key.");
  const signature = hexBytes(review.signature_hex, 64);
  const body = { ...review } as Record<string, unknown>;
  delete body.signature_hex;
  const bodyDigest = await sha256(new TextEncoder().encode(canonical(body)).buffer);
  let publicKey: CryptoKey;
  try {
    publicKey = await crypto.subtle.importKey("raw", publicBytes, { name: "Ed25519" }, false, ["verify"]);
  } catch {
    throw new Error("This browser cannot verify Ed25519. Run the documented offline verifier before registration.");
  }
  const verified = await crypto.subtle.verify(
    { name: "Ed25519" }, publicKey, signature,
    new TextEncoder().encode(`${REVIEW_FORMAT}:${bodyDigest}`),
  );
  if (!verified) throw new Error("Offline reviewer signature is invalid.");
}

export default function CustodyBundleReviewWorkbench() {
  const [bundle, setBundle] = useState<SelectedFile<null> | null>(null);
  const [report, setReport] = useState<SelectedFile<ReplayReport> | null>(null);
  const [review, setReview] = useState<SelectedFile<Review> | null>(null);
  const [trust, setTrust] = useState<SelectedFile<ReviewerTrust> | null>(null);
  const [trustPin, setTrustPin] = useState("");
  const [operatorReference, setOperatorReference] = useState("");
  const [reviewerReference, setReviewerReference] = useState("");
  const [decision, setDecision] = useState<"confirmed" | "disputed" | "">("");
  const [credential, setCredential] = useState("");
  const [registration, setRegistration] = useState<Registration | null>(null);
  const { run, error, retryPath, allowNewAttempt } = useError();

  async function selectBundle(file?: File) {
    if (!file) return setBundle(null);
    if (file.size > 256 * 1024 * 1024) throw new Error("Custody bundle exceeds the 256 MiB limit.");
    setBundle({ file, value: null, sha256: await sha256(await file.arrayBuffer()) });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!bundle || !report || !review || !trust) throw new Error("Select the bundle, replay report, signed review, and reviewer trust bundle.");
    const fields = new FormData(event.currentTarget);
    const operator = String(fields.get("operator_reference") || "").trim();
    const reviewer = String(fields.get("reviewer_reference") || "").trim();
    const rationale = String(fields.get("rationale") || "").trim();
    if (operator !== review.value.operator_reference || reviewer !== review.value.reviewer_reference) {
      throw new Error("Operator and reviewer references must match the signed offline review.");
    }
    if (String(fields.get("decision")) !== review.value.decision) {
      throw new Error("Registration decision must match the signed offline review.");
    }
    if (trustPin.trim().toLowerCase() !== trust.sha256) {
      throw new Error("Reviewer trust file does not match the independently obtained SHA-256 pin.");
    }
    await verifyOfflineReview(bundle.sha256, report.value, review.value, trust.value);
    const body = {
      bundle_sha256: bundle.sha256,
      replay_report_sha256: report.value.sha256,
      manifest_sha256: report.value.manifest_sha256,
      custody_report_sha256: review.value.custody_report_sha256,
      review_attestation_sha256: review.sha256,
      reviewer_trust_bundle_sha256: trust.sha256,
      operator_reference: operator,
      reviewer_reference: reviewer,
      decision: review.value.decision,
      rationale,
    };
    const result = await api(API_PATH, body, credential) as Registration;
    setRegistration(result);
    if (credential.split(".").length === 3) setCredential("");
  }

  return (
    <>
      {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
      <section className="panel sd-card custody-review-scope">
        <span className="sd-badge sd-badge--status pill">OFFLINE EVIDENCE · AUTHENTICATED REGISTRATION</span>
        <p>Replay the bundle with the documented offline CLI first. This workbench checks the bundle/report bindings and Ed25519 reviewer signature in your browser, then registers the signed decision with the API. Bundle and signature files stay in this browser; the API receives their digests only. The API does not replay the bundle or establish institutional acceptance.</p>
        <p><Link href="/security/access-audit">Review the resulting access-audit link →</Link></p>
        <details>
          <summary>Offline preparation commands</summary>
          <p>Run these locally first. Obtain the trust bundle digest through a separate trusted channel. The form never sends the selected evidence files to the API.</p>
          <pre><code>{`python -m packages.reviewer.lifecycle_dossier_custody_bundle verify custody-evidence.zip > custody-replay.json
python -m packages.reviewer.lifecycle_custody_bundle_review sign \\
  custody-evidence.zip custody-replay.json reviewer:independent operator:preparer \\
  /secure/reviewer-ed25519.key custody-review.json \\
  --decision confirmed --rationale "Reviewed the replayed bundle and its component evidence limits."
python -m packages.reviewer.lifecycle_custody_bundle_review verify \\
  custody-evidence.zip custody-replay.json custody-review.json reviewer-trust.json \\
  <independently-obtained-reviewer-trust-sha256>`}</code></pre>
        </details>
      </section>

      <form className="panel sd-card custody-review-form" onSubmit={(event) => { event.preventDefault(); void run(() => submit(event)); }}>
        <h2>Verify and register an offline review</h2>
        <div className="custody-review-files">
          <label>Sealed custody bundle (.zip)<input type="file" accept=".zip,application/zip" required onChange={(event) => void run(() => selectBundle(event.currentTarget.files?.[0]))} />{bundle && <small>Local SHA-256 · <code>{bundle.sha256}</code></small>}</label>
          <label>Offline replay report (.json)<input type="file" accept="application/json,.json" required onChange={(event) => { const file = event.currentTarget.files?.[0]; void run(async () => { setReport(file ? await parseJsonFile<ReplayReport>(file, 4 * 1024 * 1024) : null); }); }} />{report && <small>Report · {report.value.status} · {report.value.sha256}</small>}</label>
          <label>Signed reviewer attestation (.json)<input type="file" accept="application/json,.json" required onChange={(event) => { const file = event.currentTarget.files?.[0]; void run(async () => { const selected = file ? await parseJsonFile<Review>(file, 1024 * 1024) : null; setReview(selected); setOperatorReference(selected?.value.operator_reference || ""); setReviewerReference(selected?.value.reviewer_reference || ""); setDecision(selected?.value.decision || ""); }); }} />{review && <small>Local file SHA-256 · <code>{review.sha256}</code></small>}</label>
          <label>Pinned reviewer trust bundle (.json)<input type="file" accept="application/json,.json" required onChange={(event) => { const file = event.currentTarget.files?.[0]; void run(async () => { setTrust(file ? await parseJsonFile<ReviewerTrust>(file, 1024 * 1024) : null); }); }} />{trust && <small>Local file SHA-256 · <code>{trust.sha256}</code></small>}</label>
          <label>Independently obtained reviewer trust SHA-256 pin<input required minLength={64} maxLength={64} pattern="[0-9a-fA-F]{64}" value={trustPin} onChange={(event) => setTrustPin(event.target.value)} autoComplete="off" /><small>Compare this out-of-band pin with the selected trust file digest above.</small></label>
        </div>
        <div className="custody-review-files">
          <label>Bundle operator reference<input name="operator_reference" required maxLength={160} value={operatorReference} onChange={(event) => setOperatorReference(event.target.value)} /></label>
          <label>Independent reviewer reference<input name="reviewer_reference" required maxLength={160} value={reviewerReference} onChange={(event) => setReviewerReference(event.target.value)} /></label>
          <label>Signed decision<select name="decision" required value={decision} onChange={(event) => setDecision(event.target.value as "confirmed" | "disputed" | "")}><option value="" disabled>Select signed decision</option><option value="confirmed">Confirmed</option><option value="disputed">Disputed</option></select></label>
          <label>Custodian credential or single-use assertion<input name="credential" type="password" autoComplete="off" required value={credential} onChange={(event) => setCredential(event.target.value)} /></label>
        </div>
        <label>Registration rationale<textarea name="rationale" rows={4} minLength={1} maxLength={4000} required placeholder="Record why this decision is being registered." /></label>
        <div className="row">
          <button className="button primary" disabled={!bundle || !report || !review || !trust}>Verify signature and register</button>
          <span className="custody-review-hint">Reviewer reference must match your authenticated custodian identity.</span>
        </div>
        <WorkspaceSignIn visible={error.includes("Workspace access required")} />
      </form>

      {registration && <section className="panel sd-card custody-review-result" aria-live="polite">
        <span className="sd-badge sd-badge--status pill">{registration.status}</span>
        <h2>Registration recorded</h2>
        <p>The API recorded the supplied digests and access-audit link. It did not verify or retain the offline evidence files.</p>
        <dl className="audit-facts">
          <div><dt>Decision</dt><dd>{registration.decision}</dd></div>
          <div><dt>Reviewer</dt><dd>{registration.reviewer_reference}</dd></div>
          <div><dt>Request ID</dt><dd><code>{registration.access_request_id}</code></dd></div>
          <div><dt>Bundle digest</dt><dd><code>{registration.bundle_sha256}</code></dd></div>
          <div><dt>Review file digest</dt><dd><code>{registration.review_attestation_sha256}</code></dd></div>
          <div><dt>Offline signature at API</dt><dd>{registration.offline_signature_status}</dd></div>
        </dl>
        <p><Link href="/security/access-audit">Open access audit and confirm the recorded resource link →</Link></p>
      </section>}
    </>
  );
}
