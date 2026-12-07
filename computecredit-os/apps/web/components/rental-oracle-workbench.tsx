"use client";

import { FormEvent, useState } from "react";
import { api } from "./api";
import { RequestError, useError } from "./shared";

type Result = Record<string, unknown>;

async function digestFile(file: File) {
  if (file.size > 32 * 1024 * 1024) throw new Error("Source evidence exceeds the 32 MiB browser-local hashing limit.");
  const value = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(value), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function saveJson(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function RentalOracleWorkbench() {
  const [sku, setSku] = useState("H100");
  const [sourceReference, setSourceReference] = useState("");
  const [observedOn, setObservedOn] = useState("");
  const [participant, setParticipant] = useState("");
  const [price, setPrice] = useState("");
  const [volume, setVolume] = useState("");
  const [evidenceReference, setEvidenceReference] = useState("");
  const [evidenceFile, setEvidenceFile] = useState<File>();
  const [evidenceSha, setEvidenceSha] = useState("");
  const [permission, setPermission] = useState("");
  const [observationId, setObservationId] = useState("");
  const [decision, setDecision] = useState<"accept" | "reject">("accept");
  const [reviewEvidence, setReviewEvidence] = useState("");
  const [credential, setCredential] = useState("");
  const [settlementDay, setSettlementDay] = useState("");
  const [observationIds, setObservationIds] = useState("");
  const [reviewPacket, setReviewPacket] = useState<Result>();
  const [result, setResult] = useState<Result>();
  const [latest, setLatest] = useState<Result[]>([]);
  const { run, error, retryPath, allowNewAttempt } = useError();

  async function consumeCredential() {
    if (credential.split(".").length === 3) setCredential("");
  }

  async function record(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run(async () => {
      if (!evidenceFile || !evidenceSha) throw new Error("Choose source evidence bytes and wait for the browser digest.");
      if (await digestFile(evidenceFile) !== evidenceSha) throw new Error("Selected evidence bytes changed; hash the file again.");
      const permissionClaim = JSON.parse(permission) as { covers_evidence_sha256?: string };
      if (permissionClaim.covers_evidence_sha256 !== evidenceSha) throw new Error("Permission claim must cover the selected evidence digest.");
      const created = await api("/oracle/rental-observations", {
        sku, source_reference: sourceReference, observed_on: observedOn,
        participant, price, volume, arm_length: true, share_permission: true,
        evidence_reference: evidenceReference, evidence_sha256: evidenceSha,
        permission_evidence: permissionClaim,
      }, credential) as Result;
      setResult(created);
      setObservationId(String(created.id || ""));
      setObservationIds((current) => [...new Set([...current.split(/[\s,]+/).filter(Boolean), String(created.id || "")])].filter(Boolean).join("\n"));
      await consumeCredential();
    });
  }

  async function loadReview() {
    await run(async () => {
      setReviewPacket(await api(`/oracle/rental-observations/${encodeURIComponent(observationId)}`, undefined, credential) as Result);
      await consumeCredential();
    });
  }

  async function submitReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run(async () => {
      setResult(await api(`/oracle/rental-observations/${encodeURIComponent(observationId)}/review`, {
        decision, evidence_reference: reviewEvidence,
      }, credential) as Result);
      await consumeCredential();
    });
  }

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run(async () => {
      const ids = observationIds.split(/[\s,]+/).map((value) => value.trim()).filter(Boolean);
      const published = await api("/oracle/rental-ticks", {
        sku, day: settlementDay, observation_ids: ids,
      }, credential) as Result;
      setResult(published);
      await consumeCredential();
      setLatest(await api(`/oracle/indices/rental_dscr/${encodeURIComponent(sku)}`) as Result[]);
    });
  }

  async function downloadBundle() {
    await run(async () => {
      const bundle = await api(`/oracle/indices/rental_dscr/${encodeURIComponent(sku)}/signed-bundle`, undefined, credential);
      await consumeCredential();
      saveJson(`computecredit-rental-index-${sku}.json`, bundle);
    });
  }

  async function downloadWitness() {
    await run(async () => {
      const witness = await api(`/oracle/indices/rental_dscr/${encodeURIComponent(sku)}/rental-witness/${encodeURIComponent(settlementDay)}`, undefined, credential);
      await consumeCredential();
      saveJson(`computecredit-rental-witness-${sku}-${settlementDay}.json`, witness);
    });
  }

  return <>
    {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
    <section className="panel sd-card">
      <h2>Evidence status</h2>
      <p>Observed rental sources stay distinct from synthetic scenario prints. The API holds publication until every source has a grantor-signed permission claim and two independent signed reviews.</p>
      <p>Source files stay in this browser. Intake sends their SHA-256 digest and references; it does not upload the files or establish source identity, legal authority, delivered service, or institutional acceptance.</p>
      <label>Custodian credential or single-use assertion
        <input type="password" autoComplete="off" value={credential} onChange={(event) => setCredential(event.target.value)} />
      </label>
    </section>

    <div className="grid rental-oracle-grid">
      <section className="panel sd-card">
        <h2>1 · Record source evidence</h2>
        <form onSubmit={record} className="stack">
          <label>SKU<input required maxLength={50} value={sku} onChange={(event) => setSku(event.target.value)} /></label>
          <label>Source reference<input required maxLength={500} value={sourceReference} onChange={(event) => setSourceReference(event.target.value)} /></label>
          <label>Observation date<input type="date" required value={observedOn} onChange={(event) => setObservedOn(event.target.value)} /></label>
          <label>Participant reference<input required minLength={16} maxLength={128} value={participant} onChange={(event) => setParticipant(event.target.value)} /></label>
          <div className="row">
            <label>USD per GPU-hour<input type="number" required min="0.000001" step="0.000001" value={price} onChange={(event) => setPrice(event.target.value)} /></label>
            <label>Volume<input type="number" required min="0.000001" step="0.000001" value={volume} onChange={(event) => setVolume(event.target.value)} /></label>
          </div>
          <label>Evidence reference<input required maxLength={500} value={evidenceReference} onChange={(event) => setEvidenceReference(event.target.value)} /></label>
          <label>Source evidence bytes
            <input type="file" required onChange={(event) => {
              const file = event.target.files?.[0];
              void run(async () => {
                setEvidenceFile(file);
                setEvidenceSha(file ? await digestFile(file) : "");
              });
            }} />
          </label>
          {evidenceSha && <p className="mono">Browser SHA-256 · {evidenceSha}</p>}
          <label>Grantor-signed permission claim JSON
            <textarea required rows={7} value={permission} onChange={(event) => setPermission(event.target.value)} placeholder='{"grantor":"…","permission_sha256":"…","covers_evidence_sha256":"…","allowed_uses":["retain","anonymize","index","credit_decision"],"attestation":{…}}' />
          </label>
          <p className="muted">The permission digest must match the permission document held outside this application. The API checks the signature against its separately configured grantor trust bundle.</p>
          <button className="button primary">Record observed source</button>
        </form>
      </section>

      <section className="panel sd-card">
        <h2>2 · Review one observation</h2>
        <form onSubmit={submitReview} className="stack">
          <label>Observation ID<input required value={observationId} onChange={(event) => setObservationId(event.target.value)} /></label>
          <button type="button" className="button" onClick={loadReview}>Load private review packet</button>
          {reviewPacket && <pre>{JSON.stringify(reviewPacket, null, 2)}</pre>}
          <label>Decision<select value={decision} onChange={(event) => setDecision(event.target.value as "accept" | "reject")}><option value="accept">Accept</option><option value="reject">Reject</option></select></label>
          <label>Review evidence reference<input required maxLength={500} value={reviewEvidence} onChange={(event) => setReviewEvidence(event.target.value)} /></label>
          <p className="muted">The submitter cannot review their own observation. Two distinct authenticated reviewers must accept; one rejection closes the review.</p>
          <button className="button primary">Record independent review</button>
        </form>
      </section>

      <section className="panel sd-card">
        <h2>3 · Publish a closed window</h2>
        <form onSubmit={publish} className="stack">
          <label>Window end date<input type="date" required value={settlementDay} onChange={(event) => setSettlementDay(event.target.value)} /></label>
          <label>Observation IDs · one per line<textarea required rows={7} value={observationIds} onChange={(event) => setObservationIds(event.target.value)} /></label>
          <p className="muted">The three-day VWAP requires at least ten independent participants, 100 volume units, trades on two dates, an active permission claim, and two accepted signed reviews per source. First print for a day locks.</p>
          <button className="button primary">Verify and publish rental print</button>
        </form>
        <div className="row">
          <button type="button" className="button" onClick={downloadBundle}>Download signed index</button>
          <button type="button" className="button" onClick={downloadWitness}>Download private witness</button>
        </div>
      </section>
    </div>

    {result && <section className="panel sd-card"><h2>Latest API result</h2><pre>{JSON.stringify(result, null, 2)}</pre></section>}
    {latest.length > 0 && <section className="panel sd-card"><h2>Locked rental index history</h2><pre>{JSON.stringify(latest, null, 2)}</pre></section>}
    <section className="panel sd-card">
      <h2>Independent offline replay</h2>
      <p>Export the signed index and private witness, then verify them with the separately pinned platform signing bundle and grantor permission bundle. Supply each source and permission artifact as <code>SHA256=PATH</code>; without those bytes the replay refuses to claim source-byte verification.</p>
      <pre>{"python -m packages.reviewer.verify_rental_oracle_witness index.json witness.json --trust-bundle signing-trust.json --trust-bundle-sha256 PIN --permission-trust-bundle grantor-trust.json --permission-trust-bundle-sha256 PIN --evidence SOURCE_SHA256=source.bin --permission-record PERMISSION_SHA256=permission.pdf"}</pre>
    </section>
  </>;
}
