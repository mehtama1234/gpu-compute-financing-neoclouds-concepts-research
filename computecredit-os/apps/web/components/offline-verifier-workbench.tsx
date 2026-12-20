"use client";

import { useEffect, useRef, useState } from "react";
import {
  EVIDENCE_BOUNDARY,
  HANDOFF_MANIFEST_FORMAT,
  WORM_SEGMENT_FORMAT,
  sha256Hex,
  validateTrustBundle,
  verifyExportedArtifact,
  verifyInstitutionalHandoffLocal,
  verifyWormChainLocal,
  type ArtifactVerificationResult,
  type InstitutionalHandoffVerificationResult,
  type TrustBundle,
  type WormChainVerificationResult,
} from "./browser-verifier";
import { ClaimKey, ClaimMark } from "./sd-finance/finance";

const MAX_ARTIFACT_BYTES = 16 * 1024 * 1024;
const MAX_TRUST_BUNDLE_BYTES = 1024 * 1024;
const SHA256_HEX_RE = /^[0-9a-f]{64}$/;

type LoadedArtifactFile = {
  id: string;
  name: string;
  size: number;
  fileSha256: string;
  parsed: unknown | null;
  parseError: string | null;
};

type LoadedTrustFile = {
  name: string;
  fileSha256: string;
  bundle: TrustBundle | null;
  error: string | null;
};

type VerifiedFileCard = {
  id: string;
  name: string;
  size: number;
  fileSha256: string;
  result: ArtifactVerificationResult;
};

function isWormSegment(value: unknown): value is { header: { format: string; sequence?: unknown } } {
  return (
    value !== null &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    "header" in value &&
    value.header !== null &&
    typeof value.header === "object" &&
    !Array.isArray(value.header) &&
    (value.header as Record<string, unknown>).format === WORM_SEGMENT_FORMAT
  );
}

function isHandoffManifest(value: unknown): value is { format: string } {
  return (
    value !== null &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    (value as Record<string, unknown>).format === HANDOFF_MANIFEST_FORMAT
  );
}

async function readJsonFile(file: File, limitBytes: number): Promise<{ fileSha256: string; parsed: unknown }> {
  if (file.size > limitBytes) {
    throw new Error(`${file.name} exceeds the ${(limitBytes / (1024 * 1024)).toFixed(0)} MiB browser-local limit.`);
  }
  const raw = new Uint8Array(await file.arrayBuffer());
  const fileSha256 = await sha256Hex(raw);
  try {
    const parsed: unknown = JSON.parse(new TextDecoder().decode(raw));
    return { fileSha256, parsed };
  } catch {
    throw new Error(`${file.name} is not valid UTF-8 JSON.`);
  }
}

export default function OfflineVerifierWorkbench() {
  const [artifactFiles, setArtifactFiles] = useState<LoadedArtifactFile[]>([]);
  const [trustFile, setTrustFile] = useState<LoadedTrustFile | null>(null);
  const [trustPin, setTrustPin] = useState("");
  const [pinError, setPinError] = useState<string | null>(null);
  const [cards, setCards] = useState<VerifiedFileCard[]>([]);
  const [wormChain, setWormChain] = useState<WormChainVerificationResult | null>(null);
  const [handoffReport, setHandoffReport] = useState<InstitutionalHandoffVerificationResult | null>(null);
  const [verifying, setVerifying] = useState(false);

  const artifactInputRef = useRef<HTMLInputElement | null>(null);
  const trustInputRef = useRef<HTMLInputElement | null>(null);

  function downloadHandoffReport() {
    if (!handoffReport) return;
    const blob = new Blob([JSON.stringify(handoffReport, null, 2) + "\n"], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `handoff-report-${handoffReport.handoff_report_sha256.slice(0, 12)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleArtifactFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) {
      setArtifactFiles([]);
      return;
    }
    const loaded: LoadedArtifactFile[] = [];
    for (let i = 0; i < fileList.length; i += 1) {
      const file = fileList[i];
      const id = `${file.name}-${file.size}-${file.lastModified}-${i}`;
      try {
        const { fileSha256, parsed } = await readJsonFile(file, MAX_ARTIFACT_BYTES);
        loaded.push({
          id,
          name: file.name,
          size: file.size,
          fileSha256,
          parsed,
          parseError: null,
        });
      } catch (err) {
        loaded.push({
          id,
          name: file.name,
          size: file.size,
          fileSha256: "",
          parsed: null,
          parseError: err instanceof Error ? err.message : "Could not read file.",
        });
      }
    }
    setArtifactFiles(loaded);
  }

  async function handleTrustFile(file: File | undefined) {
    if (!file) {
      setTrustFile(null);
      return;
    }
    try {
      const { fileSha256, parsed } = await readJsonFile(file, MAX_TRUST_BUNDLE_BYTES);
      const bundle = await validateTrustBundle(parsed);
      setTrustFile({
        name: file.name,
        fileSha256,
        bundle,
        error: null,
      });
    } catch (err) {
      setTrustFile({
        name: file.name,
        fileSha256: "",
        bundle: null,
        error: err instanceof Error ? err.message : "Invalid signing trust bundle.",
      });
    }
  }

  function clearAll() {
    setArtifactFiles([]);
    setTrustFile(null);
    setTrustPin("");
    setPinError(null);
    setCards([]);
    setWormChain(null);
    setHandoffReport(null);
    if (artifactInputRef.current) artifactInputRef.current.value = "";
    if (trustInputRef.current) trustInputRef.current.value = "";
  }

  useEffect(() => {
    let cancelled = false;

    async function runLocalVerification() {
      const normalizedPin = trustPin.trim().toLowerCase();
      let activeTrustBundle: TrustBundle | null = null;
      let nextPinError: string | null = null;

      if (normalizedPin) {
        if (!SHA256_HEX_RE.test(normalizedPin)) {
          nextPinError = "Trust-bundle SHA-256 pin must be 64 hexadecimal characters.";
        } else if (!trustFile) {
          nextPinError = "Select a signing trust bundle JSON file to match the entered SHA-256 pin.";
        } else if (trustFile.error || !trustFile.bundle) {
          nextPinError = trustFile.error ?? "Selected signing trust bundle is invalid.";
        } else if (trustFile.fileSha256 !== normalizedPin) {
          nextPinError =
            "Selected trust bundle file SHA-256 does not match the independently obtained pin.";
        } else {
          activeTrustBundle = trustFile.bundle;
        }
      } else if (trustFile) {
        if (trustFile.error || !trustFile.bundle) {
          nextPinError = trustFile.error ?? "Selected signing trust bundle is invalid.";
        } else {
          activeTrustBundle = trustFile.bundle;
        }
      }

      if (cancelled) return;
      setPinError(nextPinError);

      if (artifactFiles.length === 0) {
        setCards([]);
        setWormChain(null);
        setHandoffReport(null);
        setVerifying(false);
        return;
      }

      setVerifying(true);
      const nextCards: VerifiedFileCard[] = [];
      const wormCandidates: { sequence: number; value: unknown }[] = [];
      let manifestCandidate: LoadedArtifactFile | null = null;

      for (const item of artifactFiles) {
        if (item.parseError || item.parsed === null) {
          nextCards.push({
            id: item.id,
            name: item.name,
            size: item.size,
            fileSha256: item.fileSha256,
            result: {
              ok: false,
              artifact_type: "unreadable",
              digest_sha256: null,
              declared_sha256: null,
              signers: [],
              quorum_status: null,
              trust_status: "UNREADABLE_FILE",
              institutional_acceptance: false,
              evidence_boundary: EVIDENCE_BOUNDARY,
              errors: [item.parseError ?? "File could not be parsed as JSON."],
            },
          });
          continue;
        }

        if (isHandoffManifest(item.parsed)) {
          manifestCandidate = item;
          continue;
        }

        const result = await verifyExportedArtifact(item.parsed, nextPinError ? null : activeTrustBundle);
        const adjustedResult: ArtifactVerificationResult = nextPinError
          ? {
              ...result,
              ok: false,
              trust_status: "TRUST_PIN_ERROR",
              errors: [nextPinError, ...result.errors],
            }
          : result;

        nextCards.push({
          id: item.id,
          name: item.name,
          size: item.size,
          fileSha256: item.fileSha256,
          result: adjustedResult,
        });

        if (isWormSegment(item.parsed)) {
          const seq = item.parsed.header.sequence;
          wormCandidates.push({
            sequence: typeof seq === "number" && Number.isFinite(seq) ? seq : Number.MAX_SAFE_INTEGER,
            value: item.parsed,
          });
        }
      }

      let nextHandoffReport: InstitutionalHandoffVerificationResult | null = null;
      if (manifestCandidate && manifestCandidate.parsed !== null) {
        const companionFiles = artifactFiles
          .filter((f) => f.id !== manifestCandidate?.id && f.parsed !== null && !f.parseError)
          .map((f) => ({ name: f.name, fileSha256: f.fileSha256, parsed: f.parsed }));
        const rawReport = await verifyInstitutionalHandoffLocal(
          manifestCandidate.parsed,
          companionFiles,
          nextPinError ? null : activeTrustBundle,
        );
        nextHandoffReport = nextPinError
          ? {
              ...rawReport,
              ok: false,
              trust_status: "TRUST_PIN_ERROR",
              errors: [nextPinError, ...rawReport.errors],
            }
          : rawReport;
      }

      let nextWormChain: WormChainVerificationResult | null = null;
      if (wormCandidates.length > 1) {
        const orderedSegments = [...wormCandidates]
          .sort((a, b) => a.sequence - b.sequence)
          .map((entry) => entry.value);
        const chainResult = await verifyWormChainLocal(
          orderedSegments,
          nextPinError ? null : activeTrustBundle,
        );
        nextWormChain = nextPinError
          ? {
              ...chainResult,
              ok: false,
              trust_status: "TRUST_PIN_ERROR",
              errors: [nextPinError, ...chainResult.errors],
            }
          : chainResult;
      }

      if (cancelled) return;
      setCards(nextCards);
      setWormChain(nextWormChain);
      setHandoffReport(nextHandoffReport);
      setVerifying(false);
    }

    void runLocalVerification();
    return () => {
      cancelled = true;
    };
  }, [artifactFiles, trustFile, trustPin]);

  const verifiedCount = cards.filter((card) => card.result.ok).length;
  const invalidCount = cards.length - verifiedCount;

  return (
    <>
      <div className="row" style={{ alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "12px" }}>
        <h1>Offline cryptographic verifier</h1>
        <span className="sd-badge sd-badge--status pill">Zero bytes uploaded</span>
      </div>

      <section className="panel sd-card custody-review-scope">
        <span className="sd-badge sd-badge--status pill">
          BROWSER-LOCAL WEBCRYPTO · SHA-256 &amp; ED25519
        </span>
        <p>
          Verify exported ComputeCredit artifacts (<code>computecredit-oracle-index/1</code>,{" "}
          <code>computecredit-worm-audit-segment/1</code>,{" "}
          <code>computecredit-tabletop-rehearsal/1</code>,{" "}
          <code>computecredit-institutional-handoff-manifest/1</code>,{" "}
          <code>computecredit-facility/1</code>, and <code>computecredit-abs-trustee/*</code>)
          directly inside this browser tab. No files, digests, or public keys are sent to any
          server.
        </p>
        <p>
          <strong>Evidence boundary:</strong> {EVIDENCE_BOUNDARY}
        </p>
      </section>

      <section className="panel sd-card custody-review-form" aria-label="Local file selection">
        <h2>Select exported artifacts and optional trust bundle</h2>
        <div className="custody-review-files">
          <label>
            Exported artifact JSON files (select one or more)
            <input
              ref={artifactInputRef}
              type="file"
              accept=".json,application/json"
              multiple
              onChange={(event) => void handleArtifactFiles(event.currentTarget.files)}
            />
            <small>
              Select multiple <code>computecredit-worm-audit-segment/1</code> files to also verify
              contiguous 1..N hash-chain continuity.
            </small>
          </label>

          <label>
            Optional pinned signing trust bundle (.json)
            <input
              ref={trustInputRef}
              type="file"
              accept=".json,application/json"
              onChange={(event) => void handleTrustFile(event.currentTarget.files?.[0])}
            />
            {trustFile && !trustFile.error && (
              <small>
                Local SHA-256 · <code>{trustFile.fileSha256}</code> ({trustFile.bundle?.keys.length ?? 0} keys)
              </small>
            )}
            {trustFile?.error && <small className="audit-state audit-state-bad">{trustFile.error}</small>}
          </label>
        </div>

        <label>
          Optional 64-hex trust-bundle SHA-256 pin (obtained out-of-band)
          <input
            type="text"
            maxLength={64}
            placeholder="64 lowercase hex characters (optional)"
            value={trustPin}
            onChange={(event) => setTrustPin(event.target.value)}
            autoComplete="off"
            spellCheck={false}
          />
          <small>
            When supplied, the selected trust bundle bytes must match this exact SHA-256 digest
            before any key in the bundle is trusted.
          </small>
        </label>

        {pinError && (
          <p role="alert" className="audit-state audit-state-bad">
            {pinError}
          </p>
        )}

        <div className="row">
          <button
            type="button"
            className="button"
            onClick={clearAll}
            disabled={artifactFiles.length === 0 && !trustFile && !trustPin}
          >
            Clear local selection
          </button>
          <span className="custody-review-hint">
            {verifying
              ? "Verifying locally with WebCrypto…"
              : cards.length > 0
                ? `${verifiedCount} verified locally · ${invalidCount} invalid · 0 bytes uploaded`
                : "All checks run locally in your browser via crypto.subtle."}
          </span>
        </div>
      </section>

      {handoffReport && (
        <section className="panel sd-card custody-review-result" aria-live="polite">
          <div className="row" style={{ alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}>
            <h2>Institutional handoff manifest verification</h2>
            <div className="row" style={{ alignItems: "center", gap: "8px" }}>
              <ClaimMark claim={handoffReport.ok ? "VERIFIED" : "UNSUPPORTED"} />
              <span className={`audit-state ${handoffReport.ok ? "audit-state-good" : "audit-state-bad"}`}>
                {handoffReport.ok ? "HANDOFF VERIFIED LOCAL" : "HANDOFF INVALID"}
              </span>
              <button type="button" onClick={downloadHandoffReport}>
                Download Offline Handoff Report (.json)
              </button>
            </div>
          </div>
          <dl className="audit-facts">
            <div>
              <dt>Handoff ID</dt>
              <dd><code>{handoffReport.handoff_id ?? "—"}</code></dd>
            </div>
            <div>
              <dt>Institution ref</dt>
              <dd><code>{handoffReport.institution_ref ?? "—"}</code></dd>
            </div>
            <div>
              <dt>Verified sections</dt>
              <dd>{handoffReport.verified_section_count}</dd>
            </div>
            <div>
              <dt>Wave 2 tabletop replays</dt>
              <dd>{handoffReport.wave2_tabletop_replays.length}</dd>
            </div>
            <div>
              <dt>Trust status</dt>
              <dd>{handoffReport.trust_status}</dd>
            </div>
            <div>
              <dt>Handoff report SHA-256</dt>
              <dd><code>{handoffReport.handoff_report_sha256}</code></dd>
            </div>
            <div>
              <dt>Institutional acceptance</dt>
              <dd>false (5 external gates remain open)</dd>
            </div>
          </dl>
          {handoffReport.errors.length > 0 && (
            <ul className="audit-links">
              {handoffReport.errors.map((err, index) => (
                <li key={`${err}-${index}`}>{err}</li>
              ))}
            </ul>
          )}
        </section>
      )}

      {wormChain && (
        <section className="panel sd-card custody-review-result" aria-live="polite">
          <div className="row" style={{ alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}>
            <h2>WORM audit chain verification ({wormChain.segment_count} segments)</h2>
            <div className="row" style={{ alignItems: "center", gap: "8px" }}>
              <ClaimMark claim={wormChain.ok ? "VERIFIED" : "UNSUPPORTED"} />
              <span className={`audit-state ${wormChain.ok ? "audit-state-good" : "audit-state-bad"}`}>
                {wormChain.ok ? "VERIFIED LOCAL" : "INVALID"}
              </span>
            </div>
          </div>
          <dl className="audit-facts">
            <div>
              <dt>Workspace ID</dt>
              <dd><code>{wormChain.workspace_id ?? "—"}</code></dd>
            </div>
            <div>
              <dt>Segments</dt>
              <dd>{wormChain.segment_count}</dd>
            </div>
            <div>
              <dt>Total records</dt>
              <dd>{wormChain.total_records}</dd>
            </div>
            <div>
              <dt>Trust status</dt>
              <dd>{wormChain.trust_status}</dd>
            </div>
            <div>
              <dt>Head segment SHA-256</dt>
              <dd><code>{wormChain.head_segment_sha256 ?? "—"}</code></dd>
            </div>
            <div>
              <dt>Institutional acceptance</dt>
              <dd>false (local byte &amp; key check only)</dd>
            </div>
          </dl>
          {wormChain.errors.length > 0 && (
            <ul className="audit-links">
              {wormChain.errors.map((err, index) => (
                <li key={`${err}-${index}`}>{err}</li>
              ))}
            </ul>
          )}
        </section>
      )}

      {cards.map((card) => {
        const { result } = card;
        return (
          <section
            key={card.id}
            className="panel sd-card custody-review-result"
            aria-live="polite"
          >
            <div className="row" style={{ alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}>
              <h2>{card.name}</h2>
              <div className="row" style={{ alignItems: "center", gap: "8px" }}>
                <ClaimMark claim={result.ok ? "VERIFIED" : "UNSUPPORTED"} />
                <span className={`audit-state ${result.ok ? "audit-state-good" : "audit-state-bad"}`}>
                  {result.ok ? "VERIFIED LOCAL" : "INVALID"}
                </span>
              </div>
            </div>

            <dl className="audit-facts">
              <div>
                <dt>Artifact type</dt>
                <dd><code>{result.artifact_type}</code></dd>
              </div>
              <div>
                <dt>Trust status</dt>
                <dd>{result.trust_status}</dd>
              </div>
              {result.quorum_status && (
                <div>
                  <dt>Quorum status</dt>
                  <dd>{result.quorum_status}</dd>
                </div>
              )}
              <div>
                <dt>Computed canonical SHA-256</dt>
                <dd><code>{result.digest_sha256 ?? "—"}</code></dd>
              </div>
              {card.fileSha256 && (
                <div>
                  <dt>Raw file SHA-256</dt>
                  <dd><code>{card.fileSha256}</code></dd>
                </div>
              )}
              <div>
                <dt>Institutional acceptance</dt>
                <dd>false</dd>
              </div>
            </dl>

            <div>
              <h3 style={{ margin: "4px 0 8px", fontSize: "14px" }}>
                Signers ({result.signers.length})
              </h3>
              {result.signers.length === 0 ? (
                <p className="muted" style={{ margin: 0 }}>No Ed25519 attestations found.</p>
              ) : (
                <dl className="audit-facts">
                  {result.signers.map((signer, index) => (
                    <div key={`${signer.key_id || "unknown"}-${signer.signer_role || index}-${index}`}>
                      <dt>
                        {signer.signer_role || "unknown role"}{" "}
                        <span className={`audit-state ${signer.verified ? "audit-state-good" : "audit-state-bad"}`}>
                          {signer.verified ? "VALID" : "INVALID"}
                        </span>
                      </dt>
                      <dd>
                        Key ID: <code>{signer.key_id || "—"}</code>
                        {signer.trust_status ? ` · trust: ${signer.trust_status}` : ""}
                        {signer.error ? ` · ${signer.error}` : ""}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
            </div>

            {result.errors.length > 0 && (
              <div>
                <h3 style={{ margin: "4px 0 6px", fontSize: "14px" }}>Verification errors</h3>
                <ul className="audit-links">
                  {result.errors.map((err, index) => (
                    <li key={`${err}-${index}`}>{err}</li>
                  ))}
                </ul>
              </div>
            )}

            <p style={{ margin: 0, fontSize: "12px" }}>{result.evidence_boundary}</p>
          </section>
        );
      })}

      <ClaimKey
        title="Signal Desk evidence claim grammar"
        note="Local WebCrypto checks confirm canonical SHA-256 digests and Ed25519 signatures only; institutional acceptance remains separate."
      />
    </>
  );
}
