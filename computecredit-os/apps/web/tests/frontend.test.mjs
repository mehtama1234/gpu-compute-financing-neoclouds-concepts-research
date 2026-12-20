import test from "node:test";
import assert from "node:assert/strict";

import { usd, parseCents } from "../components/credit-money.ts";

const { subtle } = globalThis.crypto;
const encoder = new TextEncoder();

/**
 * Browser-local canonical JSON serializer with recursive lexicographical key sorting.
 * Matches deterministic digest pre-images used for offline cryptographic verification.
 */
function canonicalJson(value) {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return "[" + value.map((item) => canonicalJson(item)).join(",") + "]";
  }
  const keys = Object.keys(value)
    .filter((k) => value[k] !== undefined)
    .sort();
  return (
    "{" +
    keys
      .map((k) => `${JSON.stringify(k)}:${canonicalJson(value[k])}`)
      .join(",") +
    "}"
  );
}

/**
 * Compute lowercase hex SHA-256 digest via native WebCrypto.
 */
async function sha256Hex(input) {
  const bytes = typeof input === "string" ? encoder.encode(input) : input;
  const digest = await subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

/**
 * Sign `${role}:${digestHex}` with native WebCrypto Ed25519.
 */
async function signRoleDigest(privateKey, role, digestHex) {
  const payload = encoder.encode(`${role}:${digestHex}`);
  const sig = await subtle.sign("Ed25519", privateKey, payload);
  return new Uint8Array(sig);
}

/**
 * Verify `${role}:${digestHex}` signature with native WebCrypto Ed25519.
 */
async function verifyRoleDigest(publicKey, role, digestHex, signature) {
  const payload = encoder.encode(`${role}:${digestHex}`);
  return subtle.verify("Ed25519", publicKey, signature, payload);
}

const GENESIS_HASH = "0".repeat(64);

/**
 * Verify a linked WORM hash chain of signed segments.
 */
async function verifyWormChain(segments, publicKey, role = "worm_segment") {
  if (!Array.isArray(segments) || segments.length === 0) {
    return { ok: false, reason: "empty_chain" };
  }
  let expectedPrev = GENESIS_HASH;
  for (let i = 0; i < segments.length; i += 1) {
    const seg = segments[i];
    if (seg.body.seq !== i + 1) {
      return { ok: false, reason: `sequence_gap_at_${i}` };
    }
    if (seg.body.prev_hash !== expectedPrev) {
      return { ok: false, reason: `prev_hash_mismatch_at_${i}` };
    }
    const recomputed = await sha256Hex(canonicalJson(seg.body));
    if (recomputed !== seg.digest_hex) {
      return { ok: false, reason: `digest_mismatch_at_${i}` };
    }
    const sigOk = await verifyRoleDigest(
      publicKey,
      role,
      seg.digest_hex,
      seg.signature,
    );
    if (!sigOk) {
      return { ok: false, reason: `signature_invalid_at_${i}` };
    }
    expectedPrev = seg.digest_hex;
  }
  return { ok: true, count: segments.length, head: expectedPrev };
}

test("money: parseCents accepts valid exact-cent USD strings", () => {
  assert.equal(parseCents("0"), 0);
  assert.equal(parseCents("0.00"), 0);
  assert.equal(parseCents("0.05"), 5);
  assert.equal(parseCents("1250.5"), 125050);
  assert.equal(parseCents("1250.50"), 125050);
  assert.equal(parseCents("9999999.99"), 999999999);
});

test("money: usd formatting and parseCents round-trip parity", () => {
  assert.equal(usd(0), "$0.00");
  assert.equal(usd(parseCents("0")), "$0.00");
  assert.equal(usd(parseCents("1250.5")), "$1,250.50");
  assert.equal(usd(parseCents("1250.50")), "$1,250.50");
  assert.equal(usd(parseCents("1000000")), "$1,000,000.00");
  assert.equal(usd(-125050), "-$1,250.50");
});

test("money: parseCents rejects malformed strings and unsafe integers", () => {
  for (const invalid of ["12.345", "-10", "abc", "", "12.", ".50", "1,250.00"]) {
    assert.throws(
      () => parseCents(invalid),
      /Enter USD amounts with up to two decimal places\./,
      `expected parseCents(${JSON.stringify(invalid)}) to throw`,
    );
  }

  // Number.MAX_SAFE_INTEGER is 9007199254740991 (~$90.07T in cents)
  assert.throws(
    () => parseCents("90071992547410.00"),
    /Amount exceeds supported precision\./,
  );
  assert.throws(
    () => parseCents("99999999999999999"),
    /Amount exceeds supported precision\./,
  );
});

test("crypto: canonical JSON recursive key sorting and SHA-256 hex digest", async () => {
  assert.equal(
    await sha256Hex(""),
    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  );
  assert.equal(
    await sha256Hex("abc"),
    "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
  );

  const docA = {
    z: 1,
    a: { d: true, b: [3, { y: "two", x: "one" }] },
    m: "hello",
    ignored: undefined,
  };
  const docB = {
    m: "hello",
    a: { b: [3, { x: "one", y: "two" }], d: true },
    z: 1,
  };

  const canonA = canonicalJson(docA);
  const canonB = canonicalJson(docB);
  assert.equal(
    canonA,
    '{"a":{"b":[3,{"x":"one","y":"two"}],"d":true},"m":"hello","z":1}',
  );
  assert.equal(canonA, canonB);
  assert.equal(await sha256Hex(canonA), await sha256Hex(canonB));

  // Array order must be preserved (not sorted)
  const arrOrderA = canonicalJson({ items: ["b", "a"] });
  const arrOrderB = canonicalJson({ items: ["a", "b"] });
  assert.notEqual(arrOrderA, arrOrderB);
});

test("crypto: WebCrypto Ed25519 sign/verify over role:digestHex and tamper rejection", async () => {
  const keyPair = await subtle.generateKey({ name: "Ed25519" }, true, [
    "sign",
    "verify",
  ]);
  const otherKeyPair = await subtle.generateKey({ name: "Ed25519" }, true, [
    "sign",
    "verify",
  ]);

  const artifact = {
    pool_id: "pool-h100-01",
    amount_cents: parseCents("400000.00"),
    epoch: 42,
  };
  const digestHex = await sha256Hex(canonicalJson(artifact));
  const role = "custody_bundle_reviewer";
  const signature = await signRoleDigest(keyPair.privateKey, role, digestHex);

  // Round-trip SPKI public key export/import (offline verifier flow)
  const spki = await subtle.exportKey("spki", keyPair.publicKey);
  const importedPub = await subtle.importKey(
    "spki",
    spki,
    { name: "Ed25519" },
    true,
    ["verify"],
  );

  assert.equal(
    await verifyRoleDigest(importedPub, role, digestHex, signature),
    true,
  );

  // Tamper 1: mutated digest
  const flippedChar = digestHex[0] === "a" ? "b" : "a";
  const mutatedDigest = flippedChar + digestHex.slice(1);
  assert.equal(
    await verifyRoleDigest(importedPub, role, mutatedDigest, signature),
    false,
  );

  // Tamper 2: wrong role domain separator
  assert.equal(
    await verifyRoleDigest(importedPub, "wrong_role", digestHex, signature),
    false,
  );

  // Tamper 3: forged signature (bit flip)
  const forgedSig = new Uint8Array(signature);
  forgedSig[0] ^= 0xff;
  assert.equal(
    await verifyRoleDigest(importedPub, role, digestHex, forgedSig),
    false,
  );

  // Tamper 4: signature from wrong keypair
  const wrongKeySig = await signRoleDigest(
    otherKeyPair.privateKey,
    role,
    digestHex,
  );
  assert.equal(
    await verifyRoleDigest(importedPub, role, digestHex, wrongKeySig),
    false,
  );
});

test("crypto: 2-segment WORM hash-chain verification and tamper detection", async () => {
  const keyPair = await subtle.generateKey({ name: "Ed25519" }, true, [
    "sign",
    "verify",
  ]);
  const role = "worm_segment";

  const body1 = {
    seq: 1,
    prev_hash: GENESIS_HASH,
    event: "REMITTANCE_RECEIVED",
    amount_cents: parseCents("1250.50"),
  };
  const digest1 = await sha256Hex(canonicalJson(body1));
  const sig1 = await signRoleDigest(keyPair.privateKey, role, digest1);

  const body2 = {
    seq: 2,
    prev_hash: digest1,
    event: "WATERFALL_DISTRIBUTED",
    amount_cents: parseCents("1250.50"),
  };
  const digest2 = await sha256Hex(canonicalJson(body2));
  const sig2 = await signRoleDigest(keyPair.privateKey, role, digest2);

  const chain = [
    { body: body1, digest_hex: digest1, signature: sig1 },
    { body: body2, digest_hex: digest2, signature: sig2 },
  ];

  const valid = await verifyWormChain(chain, keyPair.publicKey, role);
  assert.deepEqual(valid, { ok: true, count: 2, head: digest2 });

  // Tamper with segment 1 payload (breaks digest_hex)
  const tamperedPayload = [
    {
      body: { ...body1, amount_cents: parseCents("9999.99") },
      digest_hex: digest1,
      signature: sig1,
    },
    chain[1],
  ];
  const res1 = await verifyWormChain(tamperedPayload, keyPair.publicKey, role);
  assert.equal(res1.ok, false);
  assert.equal(res1.reason, "digest_mismatch_at_0");

  // Re-hash and re-sign segment 1 with altered payload without updating segment 2 prev_hash (breaks chain linkage)
  const forgedBody1 = { ...body1, amount_cents: parseCents("9999.99") };
  const forgedDigest1 = await sha256Hex(canonicalJson(forgedBody1));
  const forgedSig1 = await signRoleDigest(
    keyPair.privateKey,
    role,
    forgedDigest1,
  );
  const brokenLinkChain = [
    { body: forgedBody1, digest_hex: forgedDigest1, signature: forgedSig1 },
    chain[1],
  ];
  const res2 = await verifyWormChain(brokenLinkChain, keyPair.publicKey, role);
  assert.equal(res2.ok, false);
  assert.equal(res2.reason, "prev_hash_mismatch_at_1");

  // Tamper with segment 2 signature
  const badSig2 = new Uint8Array(sig2);
  badSig2[badSig2.length - 1] ^= 0x01;
  const badSigChain = [
    chain[0],
    { body: body2, digest_hex: digest2, signature: badSig2 },
  ];
  const res3 = await verifyWormChain(badSigChain, keyPair.publicKey, role);
  assert.equal(res3.ok, false);
  assert.equal(res3.reason, "signature_invalid_at_1");
});

test("browser-verifier: verifies computecredit-tabletop-rehearsal/1 and rejects tampered cents", async () => {
  const { TABLETOP_REHEARSAL_FORMAT, verifyExportedArtifact } = await import(
    "../components/browser-verifier.ts"
  );
  const body = {
    format: TABLETOP_REHEARSAL_FORMAT,
    evidence_class: "SYNTHETIC_TABLETOP_REHEARSAL",
    institutional_gate_status: "OPEN_AWAITING_AUTHORIZED_EVIDENCE",
    scenario_id: "colo_step_in_tabletop",
    gate_target: "Gate 4 · Partner Recovery Tabletop",
    title: "Colocation Landlord Step-In vs. Forced Liquidation",
    fundamental_limit: "boundary_constraint",
    inputs: {
      loan_balance_cents: 10_000_000_000,
      step_in_recovery_bps: 8950,
      forced_liq_recovery_bps: 4500,
    },
    outcomes: {
      loan_balance_cents: 10_000_000_000,
      step_in_net_recovery_cents: 8_950_000_000,
      forced_liq_net_recovery_cents: 4_500_000_000,
      recovery_advantage_cents: 4_450_000_000,
      step_in_principal_loss_cents: 1_050_000_000,
      forced_liq_principal_loss_cents: 5_500_000_000,
      conservation_check_passed: true,
    },
    scope_boundary:
      "Deterministic integer-cent rehearsal for second-officer and partner tabletop review.",
  };
  const digest = await sha256Hex(canonicalJson(body));
  const validPacket = { ...body, artifact_sha256: digest };

  const okRes = await verifyExportedArtifact(validPacket);
  assert.equal(okRes.ok, true);
  assert.equal(okRes.artifact_type, TABLETOP_REHEARSAL_FORMAT);
  assert.equal(okRes.digest_sha256, digest);
  assert.equal(okRes.institutional_acceptance, false);

  const tampered = {
    ...validPacket,
    outcomes: {
      ...validPacket.outcomes,
      step_in_net_recovery_cents: 8_950_000_001,
    },
  };
  const badRes = await verifyExportedArtifact(tampered);
  assert.equal(badRes.ok, false);
  assert.equal(badRes.institutional_acceptance, false);
  assert.ok(badRes.errors.some((e) => e.includes("does not match canonical SHA-256")));

  // Sign with WebCrypto Ed25519 and verify against a pinned TrustBundle
  const kp = await subtle.generateKey({ name: "Ed25519" }, true, ["sign", "verify"]);
  const pubRaw = new Uint8Array(await subtle.exportKey("raw", kp.publicKey));
  const pubHex = Array.from(pubRaw, (b) => b.toString(16).padStart(2, "0")).join("");
  const keyId = (await sha256Hex(pubRaw)).slice(0, 16);
  const sigBytes = await signRoleDigest(kp.privateKey, "credit_officer", digest);
  const sigHex = Array.from(sigBytes, (b) => b.toString(16).padStart(2, "0")).join("");

  const signedPacket = {
    ...validPacket,
    attestation: {
      algorithm: "Ed25519",
      key_id: keyId,
      public_key_hex: pubHex,
      signer_role: "credit_officer",
      signed_digest: digest,
      signature_hex: sigHex,
    },
  };
  const trustBundle = {
    format: "computecredit-signing-trust-bundle/1",
    keys: [
      {
        role: "credit_officer",
        algorithm: "Ed25519",
        key_id: keyId,
        public_key_hex: pubHex,
        status: "active",
      },
    ],
  };

  const signedOk = await verifyExportedArtifact(signedPacket, trustBundle);
  assert.equal(signedOk.ok, true);
  assert.equal(signedOk.signers.length, 1);
  assert.equal(signedOk.signers[0].verified, true);
  assert.equal(signedOk.signers[0].key_id, keyId);
  assert.equal(signedOk.institutional_acceptance, false);

  const badSigPacket = {
    ...signedPacket,
    attestation: {
      ...signedPacket.attestation,
      signature_hex: (sigHex[0] === "0" ? "1" : "0") + sigHex.slice(1),
    },
  };
  const signedBad = await verifyExportedArtifact(badSigPacket, trustBundle);
  assert.equal(signedBad.ok, false);
});

test("browser-verifier: verifyInstitutionalHandoffLocal verifies signed manifests and fails closed on traversal or mismatch", async () => {
  const {
    HANDOFF_MANIFEST_FORMAT,
    HANDOFF_REPORT_FORMAT,
    TABLETOP_REHEARSAL_FORMAT,
    verifyInstitutionalHandoffLocal,
  } = await import("../components/browser-verifier.ts");

  const kp = await subtle.generateKey({ name: "Ed25519" }, true, ["sign", "verify"]);
  const pubRaw = new Uint8Array(await subtle.exportKey("raw", kp.publicKey));
  const pubHex = Array.from(pubRaw, (b) => b.toString(16).padStart(2, "0")).join("");
  const keyId = (await sha256Hex(pubRaw)).slice(0, 16);

  const body = {
    format: TABLETOP_REHEARSAL_FORMAT,
    evidence_class: "SYNTHETIC_TABLETOP_REHEARSAL",
    institutional_gate_status: "OPEN_AWAITING_AUTHORIZED_EVIDENCE",
    scenario_id: "colo_step_in_tabletop",
    gate_target: "Gate 4 · Partner Recovery Tabletop",
    title: "Colocation Landlord Step-In vs. Forced Liquidation",
    fundamental_limit: "boundary_constraint",
    inputs: {
      loan_balance_cents: 10_000_000_000,
      step_in_recovery_bps: 8950,
      forced_liq_recovery_bps: 4500,
    },
    outcomes: {
      loan_balance_cents: 10_000_000_000,
      step_in_net_recovery_cents: 8_950_000_000,
      forced_liq_net_recovery_cents: 4_500_000_000,
      recovery_advantage_cents: 4_450_000_000,
      step_in_principal_loss_cents: 1_050_000_000,
      forced_liq_principal_loss_cents: 5_500_000_000,
      conservation_check_passed: true,
    },
    scope_boundary: "Deterministic integer-cent rehearsal.",
  };
  const digest = await sha256Hex(canonicalJson(body));
  const sigBytes = await signRoleDigest(kp.privateKey, "credit_officer", digest);
  const sigHex = Array.from(sigBytes, (b) => b.toString(16).padStart(2, "0")).join("");

  const signedPacket = {
    ...body,
    artifact_sha256: digest,
    attestation: {
      algorithm: "Ed25519",
      key_id: keyId,
      public_key_hex: pubHex,
      signer_role: "credit_officer",
      signed_digest: digest,
      signature_hex: sigHex,
    },
  };
  const fileRaw = JSON.stringify(signedPacket, null, 2) + "\n";
  const fileSha = await sha256Hex(fileRaw);
  const trustBundle = {
    format: "computecredit-signing-trust-bundle/1",
    keys: [
      {
        role: "credit_officer",
        algorithm: "Ed25519",
        key_id: keyId,
        public_key_hex: pubHex,
        status: "active",
      },
    ],
  };

  const manifest = {
    format: HANDOFF_MANIFEST_FORMAT,
    handoff_id: "handoff-browser-01",
    institution_ref: "synthetic-lender-beta",
    wave2_tabletop_replays: [
      { path: "tabletop/colo_step_in.json", sha256: fileSha },
    ],
  };

  const okReport = await verifyInstitutionalHandoffLocal(
    manifest,
    [{ name: "colo_step_in.json", fileSha256: fileSha, parsed: signedPacket }],
    trustBundle,
  );
  assert.equal(okReport.ok, true);
  assert.equal(okReport.format, HANDOFF_REPORT_FORMAT);
  assert.equal(okReport.verified_section_count, 1);
  assert.equal(okReport.institutional_acceptance, false);
  assert.equal(okReport.handoff_report_sha256.length, 64);

  // Missing referenced file -> fails closed
  const missingReport = await verifyInstitutionalHandoffLocal(manifest, [], trustBundle);
  assert.equal(missingReport.ok, false);
  assert.ok(missingReport.errors.some((e) => e.includes("not selected in browser")));

  // Path traversal -> fails closed
  const traversalManifest = {
    ...manifest,
    wave2_tabletop_replays: [{ path: "../escape.json", sha256: fileSha }],
  };
  const traversalReport = await verifyInstitutionalHandoffLocal(
    traversalManifest,
    [{ name: "escape.json", fileSha256: fileSha, parsed: signedPacket }],
    trustBundle,
  );
  assert.equal(traversalReport.ok, false);
  assert.ok(traversalReport.errors.some((e) => e.includes("path traversal")));

  // File byte SHA-256 mismatch -> fails closed
  const mismatchReport = await verifyInstitutionalHandoffLocal(
    manifest,
    [{ name: "colo_step_in.json", fileSha256: "0".repeat(64), parsed: signedPacket }],
    trustBundle,
  );
  assert.equal(mismatchReport.ok, false);
  assert.ok(mismatchReport.errors.some((e) => e.includes("file SHA-256 mismatch")));
});
