/**
 * Zero-server-trust browser-local cryptographic verifier for ComputeCredit OS
 * exported artifacts and hash-chained WORM audit segments.
 *
 * Uses native WebCrypto (`crypto.subtle`) only — zero React imports, zero network calls.
 */

export const EVIDENCE_BOUNDARY =
  "Browser-local digest and Ed25519 verification proves byte equality and key control only; " +
  "it does not establish source authority, legal effect, settlement, or institutional acceptance.";

export const WORM_SEGMENT_FORMAT = "computecredit-worm-audit-segment/1";
export const WORM_CHAIN_VERIFICATION_FORMAT = "computecredit-worm-audit-chain-verification/1";
export const SIGNING_TRUST_BUNDLE_FORMAT = "computecredit-signing-trust-bundle/1";
export const TABLETOP_REHEARSAL_FORMAT = "computecredit-tabletop-rehearsal/1";
export const HANDOFF_MANIFEST_FORMAT = "computecredit-institutional-handoff-manifest/1";
export const HANDOFF_REPORT_FORMAT = "computecredit-institutional-handoff-report/1";
export const OPEN_EXTERNAL_GATES = [
  "historical_replays",
  "live_shadow_and_repeat_use",
  "production_control_acceptance",
  "partner_recovery_tabletop",
  "institution_used_permissioned_sale_oracle",
] as const;

const SHA256_HEX_RE = /^[0-9a-f]{64}$/;
const KEY_ID_HEX_RE = /^[0-9a-f]{16}$/;
const ED25519_SIG_HEX_RE = /^[0-9a-f]{128}$/;
const TRUST_STATUSES = new Set(["active", "retired", "revoked"]);

export type TrustKeyStatus = "active" | "retired" | "revoked";

export type TrustKeyEntry = {
  role?: string;
  reviewer_reference?: string;
  algorithm?: string;
  key_id: string;
  public_key_hex: string;
  status: TrustKeyStatus | string;
};

export type TrustBundle = {
  format: string;
  keys: TrustKeyEntry[];
};

export type VerifiedSigner = {
  verified: boolean;
  key_id: string;
  signer_role: string;
  public_key_hex: string;
  signer_subject_hash: string | null;
  trust_status: string | null;
  error?: string;
};

export type ArtifactVerificationResult = {
  ok: boolean;
  artifact_type: string;
  digest_sha256: string | null;
  declared_sha256: string | null;
  signers: VerifiedSigner[];
  quorum_status: string | null;
  trust_status: string;
  institutional_acceptance: false;
  evidence_boundary: string;
  errors: string[];
  details?: Record<string, unknown>;
};

export type WormChainVerificationResult = {
  ok: boolean;
  format: string;
  workspace_id: string | null;
  segment_count: number;
  total_records: number;
  head_segment_sha256: string | null;
  trust_status: string;
  institutional_acceptance: false;
  evidence_boundary: string;
  errors: string[];
  segments: ArtifactVerificationResult[];
};

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function hexToBytes(hex: string, expectedBytes: number, label: string): Uint8Array {
  if (typeof hex !== "string" || hex.length !== expectedBytes * 2 || !/^[0-9a-f]+$/.test(hex)) {
    throw new Error(`${label} must be ${expectedBytes} bytes of lowercase hexadecimal.`);
  }
  const out = new Uint8Array(expectedBytes);
  for (let i = 0; i < expectedBytes; i += 1) {
    out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return out;
}

function toArrayBuffer(bytes: Uint8Array): ArrayBuffer {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  return copy.buffer;
}

/**
 * Recursively sorts object keys and emits compact JSON matching Python
 * `json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)`.
 */
export function canonicalJson(value: unknown): string {
  if (value === null) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      throw new Error("Canonical JSON cannot encode NaN or Infinity.");
    }
    return JSON.stringify(value);
  }
  if (typeof value === "string") return JSON.stringify(value);
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalJson(item)).join(",")}]`;
  }
  if (isPlainObject(value)) {
    const keys = Object.keys(value)
      .filter((key) => value[key] !== undefined)
      .sort();
    return `{${keys.map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(",")}}`;
  }
  throw new Error(`Unsupported value type in canonical JSON: ${typeof value}`);
}

/**
 * Computes lowercase SHA-256 hex digest over UTF-8 text or raw bytes using WebCrypto.
 */
export async function sha256Hex(input: Uint8Array | string): Promise<string> {
  const bytes = typeof input === "string" ? new TextEncoder().encode(input) : input;
  const digest = await crypto.subtle.digest("SHA-256", toArrayBuffer(bytes));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/**
 * Validates the structural and cryptographic integrity of a signing trust bundle.
 */
export async function validateTrustBundle(bundle: unknown): Promise<TrustBundle> {
  if (!isPlainObject(bundle)) {
    throw new Error("Trust bundle must be a JSON object.");
  }
  const format = bundle.format;
  if (typeof format !== "string" || !format) {
    throw new Error("Trust bundle is missing a format identifier.");
  }
  const keys = bundle.keys;
  if (!Array.isArray(keys) || keys.length === 0 || keys.length > 100) {
    throw new Error("Trust bundle must contain between 1 and 100 keys.");
  }
  const seenKeyIds = new Set<string>();
  const validatedKeys: TrustKeyEntry[] = [];
  for (const item of keys) {
    if (!isPlainObject(item)) {
      throw new Error("Trust bundle key entry must be a JSON object.");
    }
    const keyId = item.key_id;
    const publicKeyHex = item.public_key_hex;
    const status = item.status;
    if (typeof keyId !== "string" || !KEY_ID_HEX_RE.test(keyId)) {
      throw new Error("Trust bundle key_id must be 16 lowercase hex characters.");
    }
    if (typeof publicKeyHex !== "string" || !SHA256_HEX_RE.test(publicKeyHex)) {
      throw new Error("Trust bundle public_key_hex must be 32-byte lowercase hex.");
    }
    if (typeof status !== "string" || !TRUST_STATUSES.has(status)) {
      throw new Error("Trust bundle key status must be active, retired, or revoked.");
    }
    if (item.algorithm !== undefined && item.algorithm !== "Ed25519") {
      throw new Error("Trust bundle contains an unsupported key algorithm.");
    }
    if (seenKeyIds.has(keyId)) {
      throw new Error(`Trust bundle contains duplicate key_id ${keyId}.`);
    }
    const pubBytes = hexToBytes(publicKeyHex, 32, "Trust bundle public_key_hex");
    const derivedKeyId = (await sha256Hex(pubBytes)).slice(0, 16);
    if (derivedKeyId !== keyId) {
      throw new Error(`Trust bundle key_id ${keyId} does not match public_key_hex.`);
    }
    seenKeyIds.add(keyId);
    validatedKeys.push({
      role: typeof item.role === "string" ? item.role : undefined,
      reviewer_reference:
        typeof item.reviewer_reference === "string" ? item.reviewer_reference : undefined,
      algorithm: typeof item.algorithm === "string" ? item.algorithm : "Ed25519",
      key_id: keyId,
      public_key_hex: publicKeyHex,
      status,
    });
  }
  return { format, keys: validatedKeys };
}

/**
 * Verifies a single Ed25519 attestation over `${signer_role}:${digestHex}`
 * (or `${signer_role}:${digestHex}:${signer_subject_hash}` when bound to a subject hash).
 */
export async function verifyEd25519Attestation(
  digestHex: string,
  attestation: Record<string, unknown>,
  trustBundle?: TrustBundle | null,
): Promise<VerifiedSigner> {
  const keyId = typeof attestation.key_id === "string" ? attestation.key_id : "";
  const signerRole = typeof attestation.signer_role === "string" ? attestation.signer_role : "";
  const publicKeyHex =
    typeof attestation.public_key_hex === "string" ? attestation.public_key_hex : "";
  const subjectHash =
    typeof attestation.signer_subject_hash === "string" ? attestation.signer_subject_hash : null;

  const fail = (error: string, trustStatus: string | null = null): VerifiedSigner => ({
    verified: false,
    key_id: keyId,
    signer_role: signerRole,
    public_key_hex: publicKeyHex,
    signer_subject_hash: subjectHash,
    trust_status: trustStatus,
    error,
  });

  if (!SHA256_HEX_RE.test(digestHex)) {
    return fail("Target digest must be a 64-character lowercase SHA-256 hex string.");
  }
  if (!isPlainObject(attestation)) {
    return fail("Attestation must be a JSON object.");
  }
  if (attestation.algorithm !== "Ed25519") {
    return fail(`Unsupported attestation algorithm: ${String(attestation.algorithm ?? "missing")}.`);
  }
  if (attestation.signed_digest !== digestHex) {
    return fail("Attestation signed_digest does not match computed artifact digest.");
  }
  if (!signerRole) {
    return fail("Attestation is missing signer_role.");
  }
  if (!SHA256_HEX_RE.test(publicKeyHex)) {
    return fail("Attestation public_key_hex must be 32-byte lowercase hex.");
  }
  if (!KEY_ID_HEX_RE.test(keyId)) {
    return fail("Attestation key_id must be 16 lowercase hex characters.");
  }
  const signatureHex = attestation.signature_hex;
  if (typeof signatureHex !== "string" || !ED25519_SIG_HEX_RE.test(signatureHex)) {
    return fail("Attestation signature_hex must be 64-byte lowercase hex.");
  }
  if (attestation.signer_subject_hash !== undefined && attestation.signer_subject_hash !== null) {
    if (typeof attestation.signer_subject_hash !== "string" || !SHA256_HEX_RE.test(attestation.signer_subject_hash)) {
      return fail("Attestation signer_subject_hash must be a 64-character lowercase hex digest.");
    }
  }

  let pubBytes: Uint8Array;
  let sigBytes: Uint8Array;
  try {
    pubBytes = hexToBytes(publicKeyHex, 32, "public_key_hex");
    sigBytes = hexToBytes(signatureHex, 64, "signature_hex");
  } catch (err) {
    return fail(err instanceof Error ? err.message : "Invalid hexadecimal encoding.");
  }

  const derivedKeyId = (await sha256Hex(pubBytes)).slice(0, 16);
  if (derivedKeyId !== keyId) {
    return fail("Attestation key_id does not match SHA-256(public_key_bytes)[0:16].");
  }

  let trustStatus: string | null = null;
  if (trustBundle) {
    let validatedBundle: TrustBundle;
    try {
      validatedBundle = await validateTrustBundle(trustBundle);
    } catch (err) {
      return fail(
        err instanceof Error ? err.message : "Signing trust bundle is invalid.",
        "INVALID_TRUST_BUNDLE",
      );
    }
    const match = validatedBundle.keys.find((entry) => entry.key_id === keyId);
    if (!match) {
      return fail(`Signing key_id ${keyId} is not present in the pinned trust bundle.`, "UNKNOWN_KEY");
    }
    if (match.public_key_hex !== publicKeyHex) {
      return fail("Attestation public_key_hex does not match the pinned trust bundle.", "KEY_MISMATCH");
    }
    if (match.role && match.role !== signerRole) {
      return fail(
        `Attestation signer_role (${signerRole}) does not match trusted key role (${match.role}).`,
        "ROLE_MISMATCH",
      );
    }
    if (match.status === "revoked") {
      return fail(`Signing key_id ${keyId} is marked revoked in the trust bundle.`, "revoked");
    }
    trustStatus = match.status;
  }

  const messageText = subjectHash
    ? `${signerRole}:${digestHex}:${subjectHash}`
    : `${signerRole}:${digestHex}`;
  const messageBytes = new TextEncoder().encode(messageText);

  let cryptoKey: CryptoKey;
  try {
    cryptoKey = await crypto.subtle.importKey(
      "raw",
      toArrayBuffer(pubBytes),
      { name: "Ed25519" },
      false,
      ["verify"],
    );
  } catch {
    return fail(
      "This browser's WebCrypto runtime does not support Ed25519 verification.",
      trustStatus,
    );
  }

  const valid = await crypto.subtle.verify(
    "Ed25519",
    cryptoKey,
    toArrayBuffer(sigBytes),
    toArrayBuffer(messageBytes),
  );
  if (!valid) {
    return fail("Ed25519 signature verification failed.", trustStatus);
  }

  return {
    verified: true,
    key_id: keyId,
    signer_role: signerRole,
    public_key_hex: publicKeyHex,
    signer_subject_hash: subjectHash,
    trust_status: trustStatus,
  };
}

function collectAttestations(artifact: Record<string, unknown>): Record<string, unknown>[] {
  const collected: Record<string, unknown>[] = [];
  const seen = new Set<string>();

  const pushUnique = (item: unknown) => {
    if (!isPlainObject(item)) return;
    const dedupeKey = `${String(item.signer_role ?? "")}:${String(item.key_id ?? "")}:${String(item.signature_hex ?? "")}`;
    if (seen.has(dedupeKey)) return;
    seen.add(dedupeKey);
    collected.push(item);
  };

  if (Array.isArray(artifact.attestations)) {
    for (const item of artifact.attestations) {
      pushUnique(item);
    }
  }
  if (isPlainObject(artifact.attestation)) {
    pushUnique(artifact.attestation);
  }
  return collected;
}

function extractQuorumStatus(artifact: Record<string, unknown>): string | null {
  if (typeof artifact.quorum_status === "string" && artifact.quorum_status) {
    return artifact.quorum_status;
  }
  if (isPlainObject(artifact.quorum) && typeof artifact.quorum.status === "string") {
    return artifact.quorum.status;
  }
  return null;
}

function summarizeTrustStatus(
  signers: VerifiedSigner[],
  trustBundle?: TrustBundle | null,
): string {
  if (signers.length === 0) {
    return "NO_ATTESTATION";
  }
  if (!trustBundle) {
    return signers.every((signer) => signer.verified)
      ? "UNPINNED_SELF_CONTAINED"
      : "SIGNATURE_INVALID";
  }
  if (signers.some((signer) => signer.trust_status === "revoked")) {
    return "REVOKED_KEY";
  }
  if (signers.some((signer) => !signer.verified)) {
    return "TRUST_OR_SIGNATURE_FAILED";
  }
  if (signers.some((signer) => signer.trust_status === "retired")) {
    return "TRUST_BUNDLE_VERIFIED_RETIRED_KEY";
  }
  return "TRUST_BUNDLE_VERIFIED";
}

function isSupportedRecordFormat(format: unknown): format is string {
  if (typeof format !== "string") return false;
  return (
    format === "computecredit-oracle-index/1" ||
    format === "computecredit-facility/1" ||
    format.startsWith("computecredit-abs-trustee/")
  );
}

/**
 * Verifies an exported ComputeCredit artifact (`computecredit-oracle-index/1`,
 * `computecredit-worm-audit-segment/1`, `computecredit-facility/1`, or
 * `computecredit-abs-trustee/*`) locally in the browser.
 */
export async function verifyExportedArtifact(
  artifact: unknown,
  trustBundle?: TrustBundle | null,
): Promise<ArtifactVerificationResult> {
  const baseFail = (
    artifactType: string,
    errors: string[],
    digestSha256: string | null = null,
    declaredSha256: string | null = null,
    signers: VerifiedSigner[] = [],
    quorumStatus: string | null = null,
    details?: Record<string, unknown>,
  ): ArtifactVerificationResult => ({
    ok: false,
    artifact_type: artifactType,
    digest_sha256: digestSha256,
    declared_sha256: declaredSha256,
    signers,
    quorum_status: quorumStatus,
    trust_status: summarizeTrustStatus(signers, trustBundle),
    institutional_acceptance: false,
    evidence_boundary: EVIDENCE_BOUNDARY,
    errors,
    details,
  });

  if (!isPlainObject(artifact)) {
    return baseFail("unknown", ["Artifact must be a JSON object."]);
  }

  // Case 1: WORM audit segment (`header` + `export` + `segment_sha256` + `attestation`)
  if (isPlainObject(artifact.header) && artifact.header.format === WORM_SEGMENT_FORMAT) {
    const errors: string[] = [];
    const header = artifact.header;
    const auditExport = artifact.export;
    const declaredSegmentSha =
      typeof artifact.segment_sha256 === "string" ? artifact.segment_sha256 : null;

    if (!isPlainObject(auditExport)) {
      errors.push("WORM audit segment is missing an object 'export' payload.");
    }

    let computedExportSha: string | null = null;
    if (isPlainObject(auditExport)) {
      try {
        computedExportSha = await sha256Hex(canonicalJson(auditExport));
      } catch (err) {
        errors.push(
          err instanceof Error ? err.message : "Failed to canonicalize WORM export payload.",
        );
      }
      if (computedExportSha && header.export_sha256 !== computedExportSha) {
        errors.push("WORM header.export_sha256 does not match canonical SHA-256 of export.");
      }
    }

    let computedSegmentSha: string | null = null;
    try {
      computedSegmentSha = await sha256Hex(canonicalJson(header));
    } catch (err) {
      errors.push(err instanceof Error ? err.message : "Failed to canonicalize WORM header.");
    }

    if (!declaredSegmentSha || !SHA256_HEX_RE.test(declaredSegmentSha)) {
      errors.push("WORM segment is missing a valid 64-hex segment_sha256.");
    } else if (computedSegmentSha && declaredSegmentSha !== computedSegmentSha) {
      errors.push("WORM segment_sha256 does not match canonical SHA-256 of header.");
    }

    const attestations = collectAttestations(artifact);
    if (attestations.length === 0) {
      errors.push("WORM segment is missing an Ed25519 attestation.");
    }

    const signers: VerifiedSigner[] = [];
    const targetDigest = computedSegmentSha ?? declaredSegmentSha ?? "";
    for (const att of attestations) {
      const result = await verifyEd25519Attestation(targetDigest, att, trustBundle);
      signers.push(result);
      if (!result.verified && result.error) {
        errors.push(result.error);
      }
    }

    const details: Record<string, unknown> = {
      sequence: header.sequence ?? null,
      workspace_id: header.workspace_id ?? null,
      record_count: header.record_count ?? null,
      previous_segment_sha256: header.previous_segment_sha256 ?? null,
      export_sha256: computedExportSha,
    };

    if (errors.length > 0) {
      return baseFail(
        WORM_SEGMENT_FORMAT,
        errors,
        computedSegmentSha,
        declaredSegmentSha,
        signers,
        null,
        details,
      );
    }

    return {
      ok: true,
      artifact_type: WORM_SEGMENT_FORMAT,
      digest_sha256: computedSegmentSha,
      declared_sha256: declaredSegmentSha,
      signers,
      quorum_status: null,
      trust_status: summarizeTrustStatus(signers, trustBundle),
      institutional_acceptance: false,
      evidence_boundary: EVIDENCE_BOUNDARY,
      errors: [],
      details,
    };
  }

  // Case 2: Wave 2 Tabletop Rehearsal packet (`computecredit-tabletop-rehearsal/1`)
  if (artifact.format === TABLETOP_REHEARSAL_FORMAT) {
    const errors: string[] = [];
    const declaredSha = typeof artifact.artifact_sha256 === "string" ? artifact.artifact_sha256 : null;
    const body: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(artifact)) {
      if (k !== "artifact_sha256" && k !== "attestation") body[k] = v;
    }

    let computedSha: string | null = null;
    try {
      computedSha = await sha256Hex(canonicalJson(body));
    } catch (err) {
      errors.push(err instanceof Error ? err.message : "Failed to canonicalize tabletop rehearsal.");
    }

    if (!declaredSha || !SHA256_HEX_RE.test(declaredSha)) {
      errors.push("Tabletop rehearsal is missing a valid 64-hex artifact_sha256.");
    } else if (computedSha && declaredSha !== computedSha) {
      errors.push("Declared artifact_sha256 does not match canonical SHA-256 of rehearsal body.");
    }

    if (artifact.evidence_class !== "SYNTHETIC_TABLETOP_REHEARSAL") {
      errors.push("Tabletop rehearsal must declare evidence_class SYNTHETIC_TABLETOP_REHEARSAL.");
    }
    if (artifact.institutional_gate_status !== "OPEN_AWAITING_AUTHORIZED_EVIDENCE") {
      errors.push("Tabletop rehearsal must keep institutional_gate_status OPEN_AWAITING_AUTHORIZED_EVIDENCE.");
    }

    const outcomes = isPlainObject(artifact.outcomes) ? artifact.outcomes : null;
    const conservationPassed = outcomes?.conservation_check_passed === true;
    if (!conservationPassed) {
      errors.push("Tabletop rehearsal outcomes failed integer-cent conservation_check_passed.");
    }

    const attestations = collectAttestations(artifact);
    const signers: VerifiedSigner[] = [];
    const targetDigest = computedSha ?? declaredSha ?? "";
    for (const att of attestations) {
      const result = await verifyEd25519Attestation(targetDigest, att, trustBundle);
      signers.push(result);
      if (!result.verified && result.error) {
        errors.push(result.error);
      }
    }

    const details: Record<string, unknown> = {
      scenario_id: artifact.scenario_id ?? null,
      gate_target: artifact.gate_target ?? null,
      fundamental_limit: artifact.fundamental_limit ?? null,
      conservation_check_passed: conservationPassed,
      attestation_present: attestations.length > 0,
    };

    if (errors.length > 0) {
      return baseFail(
        TABLETOP_REHEARSAL_FORMAT,
        errors,
        computedSha,
        declaredSha,
        signers,
        null,
        details,
      );
    }

    return {
      ok: true,
      artifact_type: TABLETOP_REHEARSAL_FORMAT,
      digest_sha256: computedSha,
      declared_sha256: declaredSha,
      signers,
      quorum_status: null,
      trust_status:
        signers.length > 0
          ? summarizeTrustStatus(signers, trustBundle)
          : "UNSIGNED_SYNTHETIC_REHEARSAL_DIGEST_VERIFIED",
      institutional_acceptance: false,
      evidence_boundary: EVIDENCE_BOUNDARY,
      errors: [],
      details,
    };
  }

  // Case 3: Record-based sealed exports (`oracle-index/1`, `facility/1`, `abs-trustee/*`)
  const record = artifact.record;
  const format = isPlainObject(record) ? record.format : artifact.format;
  if (!isPlainObject(record) || !isSupportedRecordFormat(format)) {
    return baseFail(
      typeof format === "string" ? format : "unknown",
      [
        "Unsupported artifact format. Expected computecredit-oracle-index/1, " +
          "computecredit-worm-audit-segment/1, computecredit-tabletop-rehearsal/1, " +
          "computecredit-facility/1, or computecredit-abs-trustee/*.",
      ],
    );
  }

  const errors: string[] = [];
  const declaredSha = typeof artifact.sha256 === "string" ? artifact.sha256 : null;
  let computedSha: string | null = null;

  try {
    computedSha = await sha256Hex(canonicalJson(record));
  } catch (err) {
    errors.push(err instanceof Error ? err.message : "Failed to canonicalize artifact record.");
  }

  if (!declaredSha || !SHA256_HEX_RE.test(declaredSha)) {
    errors.push("Artifact is missing a valid 64-hex sha256 digest.");
  } else if (computedSha && declaredSha !== computedSha) {
    errors.push("Declared sha256 does not match canonical SHA-256 of record.");
  }

  const attestations = collectAttestations(artifact);
  if (attestations.length === 0) {
    errors.push("Artifact does not contain any Ed25519 attestations.");
  }

  const signers: VerifiedSigner[] = [];
  const seenRoles = new Set<string>();
  const seenKeyIds = new Set<string>();
  const targetDigest = computedSha ?? declaredSha ?? "";

  for (const att of attestations) {
    const result = await verifyEd25519Attestation(targetDigest, att, trustBundle);
    signers.push(result);
    if (!result.verified && result.error) {
      errors.push(result.error);
    } else {
      if (seenRoles.has(result.signer_role)) {
        errors.push(`Duplicate signer_role in attestations: ${result.signer_role}.`);
      }
      if (seenKeyIds.has(result.key_id)) {
        errors.push(`Duplicate signing key_id in attestations: ${result.key_id}.`);
      }
      seenRoles.add(result.signer_role);
      seenKeyIds.add(result.key_id);
    }
  }

  const quorumStatus = extractQuorumStatus(artifact);

  if (errors.length > 0) {
    return baseFail(format, errors, computedSha, declaredSha, signers, quorumStatus);
  }

  return {
    ok: true,
    artifact_type: format,
    digest_sha256: computedSha,
    declared_sha256: declaredSha,
    signers,
    quorum_status: quorumStatus,
    trust_status: summarizeTrustStatus(signers, trustBundle),
    institutional_acceptance: false,
    evidence_boundary: EVIDENCE_BOUNDARY,
    errors: [],
  };
}

/**
 * Verifies a hash-chained sequence of WORM audit segments (`1..N`) locally in the browser:
 * contiguous sequence numbers, `previous_segment_sha256` links, consistent `workspace_id`,
 * and every segment's export digest, header digest, and Ed25519 signature.
 */
export async function verifyWormChainLocal(
  segments: unknown[],
  trustBundle?: TrustBundle | null,
): Promise<WormChainVerificationResult> {
  if (!Array.isArray(segments) || segments.length === 0) {
    return {
      ok: false,
      format: WORM_CHAIN_VERIFICATION_FORMAT,
      workspace_id: null,
      segment_count: 0,
      total_records: 0,
      head_segment_sha256: null,
      trust_status: "NO_SEGMENTS",
      institutional_acceptance: false,
      evidence_boundary: EVIDENCE_BOUNDARY,
      errors: ["Provide at least one WORM audit segment to verify a chain."],
      segments: [],
    };
  }

  const errors: string[] = [];
  const results: ArtifactVerificationResult[] = [];
  let expectedPrevious: string | null = null;
  let workspaceId: string | null = null;
  let totalRecords = 0;
  let headSegmentSha: string | null = null;

  for (let index = 0; index < segments.length; index += 1) {
    const expectedSequence = index + 1;
    const prefix = `Segment ${expectedSequence}`;
    const rawSegment = segments[index];
    const verified = await verifyExportedArtifact(rawSegment, trustBundle);
    results.push(verified);

    if (verified.artifact_type !== WORM_SEGMENT_FORMAT) {
      errors.push(`${prefix} is not a ${WORM_SEGMENT_FORMAT} artifact.`);
      continue;
    }

    if (!verified.ok) {
      for (const err of verified.errors) {
        errors.push(`${prefix}: ${err}`);
      }
    }

    const header = isPlainObject(rawSegment) && isPlainObject(rawSegment.header)
      ? rawSegment.header
      : null;

    if (!header) {
      errors.push(`${prefix} is missing header.`);
      continue;
    }

    const sequence = header.sequence;
    if (typeof sequence !== "number" || !Number.isInteger(sequence) || sequence !== expectedSequence) {
      errors.push(
        `${prefix} sequence (${String(sequence)}) does not match expected contiguous position ${expectedSequence}.`,
      );
    }

    const prevSha = header.previous_segment_sha256 ?? null;
    if (prevSha !== expectedPrevious) {
      errors.push(
        `${prefix} previous_segment_sha256 does not match the prior segment's digest.`,
      );
    }

    const segWorkspace = header.workspace_id;
    if (typeof segWorkspace !== "string" || !segWorkspace) {
      errors.push(`${prefix} is missing a non-empty workspace_id.`);
    } else if (workspaceId === null) {
      workspaceId = segWorkspace;
    } else if (segWorkspace !== workspaceId) {
      errors.push(
        `${prefix} workspace_id (${segWorkspace}) differs from chain workspace_id (${workspaceId}).`,
      );
    }

    const recordCount = header.record_count;
    if (typeof recordCount === "number" && Number.isInteger(recordCount) && recordCount >= 0) {
      totalRecords += recordCount;
    } else {
      errors.push(`${prefix} has an invalid record_count.`);
    }

    expectedPrevious = verified.digest_sha256;
    headSegmentSha = verified.digest_sha256;
  }

  const allSigners = results.flatMap((item) => item.signers);
  const trustStatus = summarizeTrustStatus(allSigners, trustBundle);

  return {
    ok: errors.length === 0 && results.every((item) => item.ok),
    format: WORM_CHAIN_VERIFICATION_FORMAT,
    workspace_id: workspaceId,
    segment_count: segments.length,
    total_records: totalRecords,
    head_segment_sha256: headSegmentSha,
    trust_status: trustStatus,
    institutional_acceptance: false,
    evidence_boundary: EVIDENCE_BOUNDARY,
    errors,
    segments: results,
  };
}

export type LocalHandoffFile = {
  name: string;
  fileSha256: string;
  parsed: unknown;
};

export type InstitutionalHandoffVerificationResult = {
  ok: boolean;
  format: string;
  handoff_id: string | null;
  institution_ref: string | null;
  verified_section_count: number;
  wave2_tabletop_replays: ArtifactVerificationResult[];
  worm_audit_chain: WormChainVerificationResult | null;
  trust_status: string;
  handoff_report_sha256: string;
  institutional_acceptance: false;
  open_external_gates: readonly string[];
  evidence_boundary: string;
  errors: string[];
};

function isSafeRelativePath(relPath: unknown): relPath is string {
  if (typeof relPath !== "string" || !relPath.trim()) return false;
  if (relPath.startsWith("/") || relPath.startsWith("\\") || /^[a-zA-Z]:/.test(relPath)) {
    return false;
  }
  const parts = relPath.split(/[\\/]+/);
  return parts.every((part) => part !== "" && part !== "." && part !== "..");
}

function findLoadedFile(relPath: string, files: LocalHandoffFile[]): LocalHandoffFile | null {
  const normalized = relPath.replace(/\\/g, "/");
  const basename = normalized.split("/").pop() ?? normalized;
  return (
    files.find((f) => f.name.replace(/\\/g, "/") === normalized) ??
    files.find((f) => (f.name.replace(/\\/g, "/").split("/").pop() ?? f.name) === basename) ??
    null
  );
}

/**
 * Verifies a `computecredit-institutional-handoff-manifest/1` bundle locally in the
 * browser using WebCrypto SHA-256 and Ed25519 against co-selected files and an
 * optional pinned signing TrustBundle. Fails closed on path traversal, missing files,
 * file-byte SHA-256 mismatch, tampered cents, broken WORM chains, or invalid signatures.
 */
export async function verifyInstitutionalHandoffLocal(
  manifest: unknown,
  files: LocalHandoffFile[],
  trustBundle?: TrustBundle | null,
): Promise<InstitutionalHandoffVerificationResult> {
  const errors: string[] = [];
  const tabletopResults: ArtifactVerificationResult[] = [];
  let wormChain: WormChainVerificationResult | null = null;
  let verifiedSectionCount = 0;

  const isObj = isPlainObject(manifest);
  const handoffId = isObj && typeof manifest.handoff_id === "string" && manifest.handoff_id.trim()
    ? manifest.handoff_id.trim()
    : null;
  const institutionRef =
    isObj && typeof manifest.institution_ref === "string" && manifest.institution_ref.trim()
      ? manifest.institution_ref.trim()
      : null;

  if (!isObj || manifest.format !== HANDOFF_MANIFEST_FORMAT) {
    errors.push(`Unsupported handoff manifest format. Expected ${HANDOFF_MANIFEST_FORMAT}.`);
  }
  if (!handoffId) errors.push("Handoff manifest is missing a non-empty handoff_id.");
  if (!institutionRef) errors.push("Handoff manifest is missing a non-empty institution_ref.");

  if (isObj && errors.length === 0) {
    const rawTabletop = manifest.wave2_tabletop_replays;
    const rawWorm = manifest.worm_audit_segments;
    const rawRental = manifest.rental_oracle_replays;

    if (rawTabletop !== undefined && !Array.isArray(rawTabletop)) {
      errors.push("wave2_tabletop_replays must be an array when provided.");
    }
    if (rawWorm !== undefined && !Array.isArray(rawWorm)) {
      errors.push("worm_audit_segments must be an array when provided.");
    }
    if (Array.isArray(rawRental) && rawRental.length > 0) {
      errors.push(
        "rental_oracle_replays binary evidence directories require the offline Python CLI (packages.reviewer.institutional_handoff).",
      );
    }

    const tabletopEntries = Array.isArray(rawTabletop) ? rawTabletop : [];
    const wormEntries = Array.isArray(rawWorm) ? rawWorm : [];

    if (tabletopEntries.length === 0 && wormEntries.length === 0 && errors.length === 0) {
      errors.push(
        "Handoff manifest must include at least one non-empty wave2_tabletop_replays or worm_audit_segments section.",
      );
    }

    if (tabletopEntries.length > 0) {
      let sectionOk = true;
      for (let i = 0; i < tabletopEntries.length; i += 1) {
        const entry = tabletopEntries[i];
        const label = `wave2_tabletop_replays[${i}]`;
        if (!isPlainObject(entry)) {
          errors.push(`${label} must be an object with path and sha256.`);
          sectionOk = false;
          continue;
        }
        const relPath = entry.path;
        const expectedSha = entry.sha256;
        if (!isSafeRelativePath(relPath)) {
          errors.push(`${label} path is invalid or attempts path traversal: ${String(relPath)}.`);
          sectionOk = false;
          continue;
        }
        if (typeof expectedSha !== "string" || !SHA256_HEX_RE.test(expectedSha)) {
          errors.push(`${label} is missing a valid 64-hex sha256.`);
          sectionOk = false;
          continue;
        }
        const loaded = findLoadedFile(relPath, files);
        if (!loaded) {
          errors.push(`${label} referenced file not selected in browser: ${relPath}.`);
          sectionOk = false;
          continue;
        }
        if (loaded.fileSha256 !== expectedSha) {
          errors.push(
            `${label} file SHA-256 mismatch (${loaded.fileSha256} != ${expectedSha}).`,
          );
          sectionOk = false;
          continue;
        }
        const verified = await verifyExportedArtifact(loaded.parsed, trustBundle);
        tabletopResults.push(verified);
        if (verified.artifact_type !== TABLETOP_REHEARSAL_FORMAT) {
          errors.push(`${label} is not a ${TABLETOP_REHEARSAL_FORMAT} artifact.`);
          sectionOk = false;
        } else if (!verified.ok) {
          for (const err of verified.errors) errors.push(`${label}: ${err}`);
          sectionOk = false;
        }
      }
      if (sectionOk) verifiedSectionCount += 1;
    }

    if (wormEntries.length > 0) {
      const segments: unknown[] = [];
      let prepOk = true;
      for (let i = 0; i < wormEntries.length; i += 1) {
        const entry = wormEntries[i];
        const label = `worm_audit_segments[${i}]`;
        if (!isPlainObject(entry)) {
          errors.push(`${label} must be an object with path and sha256.`);
          prepOk = false;
          continue;
        }
        const relPath = entry.path;
        const expectedSha = entry.sha256;
        if (!isSafeRelativePath(relPath)) {
          errors.push(`${label} path is invalid or attempts path traversal: ${String(relPath)}.`);
          prepOk = false;
          continue;
        }
        if (typeof expectedSha !== "string" || !SHA256_HEX_RE.test(expectedSha)) {
          errors.push(`${label} is missing a valid 64-hex sha256.`);
          prepOk = false;
          continue;
        }
        const loaded = findLoadedFile(relPath, files);
        if (!loaded) {
          errors.push(`${label} referenced file not selected in browser: ${relPath}.`);
          prepOk = false;
          continue;
        }
        if (loaded.fileSha256 !== expectedSha) {
          errors.push(
            `${label} file SHA-256 mismatch (${loaded.fileSha256} != ${expectedSha}).`,
          );
          prepOk = false;
          continue;
        }
        segments.push(loaded.parsed);
      }
      if (prepOk && segments.length > 0) {
        wormChain = await verifyWormChainLocal(segments, trustBundle);
        if (wormChain.ok) {
          verifiedSectionCount += 1;
        } else {
          for (const err of wormChain.errors) errors.push(`worm_audit_segments: ${err}`);
        }
      }
    }
  }

  const allSigners = [
    ...tabletopResults.flatMap((r) => r.signers),
    ...(wormChain ? wormChain.segments.flatMap((s) => s.signers) : []),
  ];
  const trustStatus =
    errors.length > 0
      ? "VERIFICATION_FAILED"
      : allSigners.length > 0
        ? summarizeTrustStatus(allSigners, trustBundle)
        : "UNSIGNED_DIGEST_VERIFIED";

  const reportBody = {
    ok: errors.length === 0 && verifiedSectionCount > 0,
    format: HANDOFF_REPORT_FORMAT,
    handoff_id: handoffId,
    institution_ref: institutionRef,
    verified_section_count: verifiedSectionCount,
    wave2_tabletop_replays: tabletopResults,
    worm_audit_chain: wormChain,
    trust_status: trustStatus,
    institutional_acceptance: false as const,
    open_external_gates: OPEN_EXTERNAL_GATES,
    evidence_boundary: EVIDENCE_BOUNDARY,
    errors,
  };
  const handoffReportSha = await sha256Hex(canonicalJson(reportBody));
  return {
    ...reportBody,
    handoff_report_sha256: handoffReportSha,
  };
}
