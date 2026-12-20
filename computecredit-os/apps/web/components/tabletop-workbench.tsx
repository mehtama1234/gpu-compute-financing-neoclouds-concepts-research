"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "./api";
import {
  sha256Hex,
  verifyExportedArtifact,
  type ArtifactVerificationResult,
} from "./browser-verifier";
import { usd } from "./credit-money";
import PrimaryNavigation from "./primary-navigation";
import { ClaimKey, ClaimMark, FigureRow, StateBanner } from "./sd-finance/finance";
import type { Figure } from "./sd-finance/finance";

type ScenarioId =
  | "syndicate_waiver_rehearsal"
  | "ddtl_serial_gate_rehearsal"
  | "credit_tier_pricing_rehearsal"
  | "colo_step_in_tabletop";

type Preset = {
  scenario_id: ScenarioId;
  gate_target: string;
  title: string;
  fundamental_limit: string;
  defaults: Record<string, number>;
};

type RehearsalAttestation = {
  algorithm: string;
  key_id: string;
  public_key_hex: string;
  signer_role: string;
  signed_digest: string;
  signature_hex: string;
};

type RehearsalArtifact = {
  format: string;
  evidence_class: string;
  institutional_gate_status: string;
  scenario_id: ScenarioId;
  gate_target: string;
  title: string;
  fundamental_limit: string;
  inputs: Record<string, number>;
  outcomes: Record<string, number | boolean>;
  scope_boundary: string;
  artifact_sha256: string;
  attestation?: RehearsalAttestation;
};

const FALLBACK_PRESETS: Preset[] = [
  {
    scenario_id: "syndicate_waiver_rehearsal",
    gate_target: "Gate 1 · Waiver & Syndicate Voting Replay",
    title: "Syndicate Majority Waiver vs. Silent Sub-Participant",
    fundamental_limit: "incentive_or_proxy_gap",
    defaults: {
      facility_cents: 25_000_000_000,
      lead_vote_bps: 6000,
      sub_participant_share_bps: 3000,
      delay_extra_haircut_bps: 3700,
    },
  },
  {
    scenario_id: "ddtl_serial_gate_rehearsal",
    gate_target: "Gate 1 · Draw & Delay Replay",
    title: "Serial-Gated DDTL vs. Quote-Released Draw",
    fundamental_limit: "feedback_or_delay",
    defaults: {
      facility_cents: 72_500_000_000,
      all_in_rate_bps: 450,
      undrawn_fee_bps: 27,
      idle_days: 90,
      quote_tranche_bps: 3333,
    },
  },
  {
    scenario_id: "credit_tier_pricing_rehearsal",
    gate_target: "Underwriting Credit-Tier Pricing",
    title: "Investment-Grade vs. Weaker Offtaker Advance & Spread",
    fundamental_limit: "information",
    defaults: {
      cluster_cost_cents: 10_000_000_000,
      ig_rate_bps: 636,
      weak_rate_bps: 873,
      ig_advance_bps: 8000,
      weak_advance_bps: 5000,
    },
  },
  {
    scenario_id: "colo_step_in_tabletop",
    gate_target: "Gate 4 · Partner Recovery Tabletop",
    title: "Colocation Landlord Step-In vs. Forced Liquidation",
    fundamental_limit: "boundary_constraint",
    defaults: {
      loan_balance_cents: 10_000_000_000,
      step_in_recovery_bps: 8950,
      forced_liq_recovery_bps: 4500,
    },
  },
];

function formatOutcome(key: string, val: number | boolean): string {
  if (typeof val === "boolean") return val ? "YES" : "NO";
  if (key.endsWith("_cents")) return usd(val);
  if (key.endsWith("_bps")) return `${(val / 100).toFixed(2)}%`;
  return val.toLocaleString("en-US");
}

function labelForKey(key: string): string {
  return key
    .replace(/_cents$/, "")
    .replace(/_bps$/, " (%)")
    .replace(/_/g, " ");
}

export default function TabletopWorkbench() {
  const [presets, setPresets] = useState<Preset[]>(FALLBACK_PRESETS);
  const [selectedId, setSelectedId] = useState<ScenarioId>("colo_step_in_tabletop");
  const [params, setParams] = useState<Record<string, number>>(
    FALLBACK_PRESETS[3].defaults,
  );
  const [artifact, setArtifact] = useState<RehearsalArtifact | null>(null);
  const [localVerification, setLocalVerification] = useState<ArtifactVerificationResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api("/tabletop/presets")
      .then((res: { presets?: Preset[] }) => {
        if (active && Array.isArray(res?.presets) && res.presets.length > 0) {
          setPresets(res.presets);
        }
      })
      .catch(() => {
        // Fallback presets remain available if API is offline
      });
    return () => {
      active = false;
    };
  }, []);

  const currentPreset =
    presets.find((p) => p.scenario_id === selectedId) ?? presets[0];

  function selectScenario(id: ScenarioId) {
    setSelectedId(id);
    const hit = presets.find((p) => p.scenario_id === id);
    if (hit) setParams({ ...hit.defaults });
    setArtifact(null);
    setLocalVerification(null);
    setError(null);
  }

  async function runRehearsal() {
    setRunning(true);
    setError(null);
    setLocalVerification(null);
    try {
      const res = (await api("/tabletop/rehearse", {
        scenario_id: selectedId,
        params,
      })) as RehearsalArtifact;
      setArtifact(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not run tabletop rehearsal.",
      );
    } finally {
      setRunning(false);
    }
  }

  async function verifyInBrowser() {
    if (!artifact) return;
    const res = await verifyExportedArtifact(artifact);
    setLocalVerification(res);
  }

  function packetFilename(item: RehearsalArtifact): string {
    return `${item.scenario_id}-${item.artifact_sha256.slice(0, 12)}.json`;
  }

  function downloadSealedPacket() {
    if (!artifact) return;
    const raw = JSON.stringify(artifact, null, 2) + "\n";
    const blob = new Blob([raw], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = packetFilename(artifact);
    a.click();
    URL.revokeObjectURL(url);
  }

  async function downloadHandoffManifest() {
    if (!artifact) return;
    const raw = JSON.stringify(artifact, null, 2) + "\n";
    const fileSha256 = await sha256Hex(raw);
    const manifest = {
      format: "computecredit-institutional-handoff-manifest/1",
      handoff_id: `tabletop-${artifact.scenario_id}-${artifact.artifact_sha256.slice(0, 12)}`,
      institution_ref: "synthetic-tabletop-review",
      wave2_tabletop_replays: [
        {
          path: packetFilename(artifact),
          sha256: fileSha256,
        },
      ],
    };
    const blob = new Blob([JSON.stringify(manifest, null, 2) + "\n"], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `handoff-manifest-${artifact.artifact_sha256.slice(0, 12)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const outcomeFigures: Figure[] = artifact
    ? Object.entries(artifact.outcomes)
        .filter(([k]) => k !== "conservation_check_passed")
        .slice(0, 6)
        .map(([k, v]) => ({
          label: labelForKey(k),
          value: formatOutcome(k, v),
          hold: k.includes("loss") || k.includes("stranded") || k.includes("penalty"),
        }))
    : [];

  return (
    <main className="page-shell" style={{ maxWidth: "1200px", margin: "0 auto", padding: "20px 24px 64px" }}>
      <PrimaryNavigation current="Tabletop" />

      <section
        style={{
          marginTop: "18px",
          padding: "22px 24px",
          borderRadius: "12px",
          border: "1.5px solid var(--border, #d8cfc3)",
          borderTop: "4px solid #b54726",
          background: "var(--surface, #ffffff)",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "12px", flexWrap: "wrap" }}>
          <div>
            <p style={{ margin: 0, font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", letterSpacing: "0.08em", color: "#b54726" }}>
              Gate 1 &amp; Gate 4 Preparation · Integer-Cent Tabletop Simulator
            </p>
            <h1 style={{ margin: "6px 0 4px", fontFamily: "Georgia, serif", fontSize: "clamp(1.5rem, 2.5vw, 2.1rem)" }}>
              Institutional Tabletop &amp; Replay Studio
            </h1>
            <p style={{ margin: 0, opacity: 0.84, maxWidth: "70ch" }}>
              Run exact integer-cent Wave 2 draw, waiver, spread, and colocation step-in rehearsals and seal each run with a canonical SHA-256 digest for offline second-officer verification.
            </p>
          </div>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
            <ClaimMark claim="OBSERVED">Synthetic Rehearsal</ClaimMark>
            <Link href="/atlas" style={{ fontSize: "13px", fontWeight: 600 }}>
              Open Field Atlas ↗
            </Link>
            <Link href="/security/verify" style={{ fontSize: "13px", fontWeight: 600 }}>
              Verify Offline ↗
            </Link>
          </div>
        </div>

        <div style={{ marginTop: "14px" }}>
          <StateBanner
            label="External gates remain open"
            meaning="A SHA-256 rehearsal digest proves byte equality only, not institutional acceptance."
            head="Synthetic rehearsal output — cannot close external Gates 1 or 4"
            line="Use this workbench to prepare second-officer replay procedures and partner colocation tabletop walkthroughs. Real historical records and signed partner minutes remain required to close external gates."
            tone="hold"
          />
        </div>
      </section>

      <section style={{ marginTop: "18px", display: "grid", gridTemplateColumns: "minmax(250px, 310px) minmax(0, 1fr)", gap: "18px", alignItems: "start" }}>
        <aside aria-label="Wave 2 Tabletop Scenarios" style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
          {presets.map((p) => {
            const active = p.scenario_id === selectedId;
            return (
              <button
                key={p.scenario_id}
                type="button"
                onClick={() => selectScenario(p.scenario_id)}
                aria-current={active ? "true" : undefined}
                style={{
                  textAlign: "left",
                  padding: "12px 14px",
                  borderRadius: "10px",
                  border: active ? "2px solid #b54726" : "1px solid var(--border, #d8cfc3)",
                  background: active ? "rgba(181,71,38,0.08)" : "var(--surface, #ffffff)",
                  color: "inherit",
                  cursor: "pointer",
                }}
              >
                <div style={{ fontSize: "11px", fontFamily: "var(--font-mono, monospace)", color: "#b54726", textTransform: "uppercase" }}>
                  {p.gate_target}
                </div>
                <div style={{ marginTop: "4px", fontWeight: 600, fontSize: "0.94rem" }}>{p.title}</div>
                <div style={{ marginTop: "4px", fontSize: "11px", fontFamily: "var(--font-mono, monospace)", opacity: 0.7 }}>
                  Limit: {p.fundamental_limit.replace(/_/g, " ")}
                </div>
              </button>
            );
          })}
        </aside>

        <article
          style={{
            padding: "20px 22px",
            borderRadius: "12px",
            border: "1.5px solid var(--border, #d8cfc3)",
            background: "var(--surface, #ffffff)",
            display: "grid",
            gap: "16px",
          }}
        >
          <div>
            <p style={{ margin: 0, font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
              {currentPreset.gate_target} · Limit: {currentPreset.fundamental_limit.replace(/_/g, " ")}
            </p>
            <h2 style={{ margin: "4px 0 0", fontFamily: "Georgia, serif", fontSize: "1.4rem" }}>
              {currentPreset.title}
            </h2>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "12px" }}>
            {Object.entries(params).map(([key, value]) => (
              <label key={key} style={{ display: "grid", gap: "4px", fontSize: "12px", fontFamily: "var(--font-mono, monospace)" }}>
                <span>{labelForKey(key)}</span>
                <input
                  type="number"
                  value={value}
                  onChange={(e) =>
                    setParams((prev) => ({
                      ...prev,
                      [key]: Number.parseInt(e.target.value || "0", 10) || 0,
                    }))
                  }
                  style={{
                    padding: "8px 10px",
                    borderRadius: "8px",
                    border: "1.5px solid var(--border, #c8bbae)",
                    font: "inherit",
                  }}
                />
              </label>
            ))}
          </div>

          <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              onClick={() => void runRehearsal()}
              disabled={running}
              style={{
                padding: "9px 16px",
                borderRadius: "8px",
                border: "1.5px solid #2c221e",
                background: "#2c221e",
                color: "#faf7f2",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {running ? "Running integer-cent rehearsal..." : "Run Sealed Rehearsal"}
            </button>
            {artifact && (
              <>
                <button
                  type="button"
                  onClick={() => void verifyInBrowser()}
                  style={{
                    padding: "9px 14px",
                    borderRadius: "8px",
                    border: "1.5px solid #2c221e",
                    background: "transparent",
                    color: "inherit",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Verify Offline in Browser (WebCrypto)
                </button>
                <button
                  type="button"
                  onClick={downloadSealedPacket}
                  style={{
                    padding: "9px 14px",
                    borderRadius: "8px",
                    border: "1.5px solid #b54726",
                    background: "transparent",
                    color: "inherit",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Download SHA-256 Sealed Packet (.json)
                </button>
                <button
                  type="button"
                  onClick={() => void downloadHandoffManifest()}
                  style={{
                    padding: "9px 14px",
                    borderRadius: "8px",
                    border: "1.5px solid var(--border, #c8bbae)",
                    background: "transparent",
                    color: "inherit",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Download Handoff Manifest (.json)
                </button>
              </>
            )}
          </div>

          {error && (
            <p role="alert" style={{ margin: 0, color: "#b54726", fontWeight: 600 }}>
              {error}
            </p>
          )}

          {localVerification && (
            <StateBanner
              label={
                localVerification.ok
                  ? localVerification.signers.length > 0
                    ? "WebCrypto SHA-256 & Ed25519 Verified"
                    : "WebCrypto SHA-256 Verified"
                  : "WebCrypto Verification Failed"
              }
              meaning={localVerification.trust_status}
              head={
                localVerification.ok
                  ? localVerification.signers.length > 0
                    ? `Browser-local SHA-256 & Ed25519 signature matched (${localVerification.signers[0].signer_role} · key ${localVerification.signers[0].key_id})`
                    : `Browser-local SHA-256 matched (${localVerification.digest_sha256?.slice(0, 16)}...)`
                  : localVerification.errors.join(" ")
              }
              line={localVerification.evidence_boundary}
              tone={localVerification.ok ? "calm" : "hold"}
            />
          )}

          {artifact && (
            <div style={{ display: "grid", gap: "14px", paddingTop: "8px", borderTop: "1px solid var(--border, #e2d8cc)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                <div style={{ display: "grid", gap: "4px", fontSize: "12px", fontFamily: "var(--font-mono, monospace)" }}>
                  <span>
                    <strong>Artifact SHA-256:</strong> {artifact.artifact_sha256}
                  </span>
                  {artifact.attestation && (
                    <span>
                      <strong>Ed25519 Attestation:</strong> {artifact.attestation.signer_role} · key {artifact.attestation.key_id}
                    </span>
                  )}
                </div>
                <ClaimMark claim={artifact.outcomes.conservation_check_passed ? "VERIFIED" : "ABSTAINED"}>
                  {artifact.outcomes.conservation_check_passed ? "Cent conservation exact" : "Conservation failed"}
                </ClaimMark>
              </div>
              <FigureRow figures={outcomeFigures} />
              <p style={{ margin: 0, fontSize: "0.88rem", opacity: 0.8 }}>{artifact.scope_boundary}</p>
            </div>
          )}

          <ClaimKey />
        </article>
      </section>
    </main>
  );
}
