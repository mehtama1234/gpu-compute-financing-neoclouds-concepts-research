"use client";
import { useEffect, useState } from "react";
import { api, Deal } from "./api";
import { usd } from "./credit-money";
import { Pill, useError, RequestError } from "./shared";
import { Button } from "./ui/button";

type BreachNotice = {
  id: string;
  reference: string;
  source_status?: "SYNTHETIC_SIMULATION" | "UNVERIFIED_LEGACY_SOURCE";
  status: "CURE_WINDOW_OPEN" | "CURED" | "ESCALATED_TO_DEFAULT" | "COMPLIANT";
  cure_deadline?: string;
  cure_shortfall_cents: number;
  cured_amount_cents: number;
  remaining_shortfall_cents: number;
  triggers: { code: string; detail: string }[];
  recovery_case_id?: string | null;
  recovery_waterfall?: {
    total_recovery_cents: number;
    facility_loss_cents: number;
    facility_recovery_pct: number;
    abs_tranche_impacts?: {
      pool_reference: string;
      tranches: { name: string; loss_cents: number; recovery_pct: number }[];
    }[];
  } | null;
};

type StressPreset = {
  id: string;
  scenario_name: string;
  description: string;
  spot_rate_shock_pct: number;
  utilization_shock_pct: number;
  pue_delta: number;
  power_cost_cents_per_kwh: number;
  annual_depreciation_pct: number;
  horizon_months: number;
  ltv_limit_pct: number;
};

type StressResult = {
  scenario_name: string;
  total_principal_cents: number;
  total_mtm_collateral_cents: number;
  portfolio_stressed_ltv_pct: number;
  total_projected_loss_cents: number;
  breached_facility_count: number;
  turbo_triggered_pool_count: number;
  abs_pools: {
    pool_id: string;
    reference: string;
    turbo_amortization_triggered: boolean;
    pool_loss_cents: number;
    tranches: {
      name: string;
      stressed_loss_cents: number;
      stressed_recovery_pct: number;
    }[];
  }[];
};

type SealedFileMeta = {
  id: string;
  sha256: string;
  sealed_at: string;
  quorum_status?: string;
};

type RoleKey = {
  role?: string;
  key_id: string;
  algorithm: string;
};

type StepInReadiness = {
  readiness_score_pct: number;
  ready_rails: number;
  total_rails: number;
  closing_gate: "PASS" | "HOLD";
  abs_eligible: boolean;
  rails: { rail: string; label: string; status: string; detail: string }[];
};

export function InstitutionalControls({ d }: { d: Deal }) {
  const [breaches, setBreaches] = useState<BreachNotice[]>([]);
  const [presets, setPresets] = useState<StressPreset[]>([]);
  const [stress, setStress] = useState<StressResult | null>(null);
  const [files, setFiles] = useState<SealedFileMeta[]>([]);
  const [keys, setKeys] = useState<RoleKey[]>([]);
  const [stepIn, setStepIn] = useState<StepInReadiness | null>(null);
  const [cosignStatus, setCosignStatus] = useState<Record<string, string>>({});
  const { run, error, retryPath, allowNewAttempt } = useError();

  async function refresh() {
    const [b, p, f, k, si] = await Promise.all([
      api(`/deals/${d.id}/covenants/breaches`),
      api(`/portfolio/stress-test/presets`),
      api(`/deals/${d.id}/facility-files`),
      api(`/attestations/public-keys`),
      api(`/deals/${d.id}/step-in/readiness`),
    ]);
    setBreaches(b);
    setPresets(p);
    setFiles(f);
    setKeys(k.keys ?? []);
    setStepIn(si);
  }

  useEffect(() => {
    void run(refresh);
  }, [d.id]);

  return (
    <div className="grid" style={{ marginTop: 16 }}>
      <div className="panel sd-card">
        <div className="row between">
          <h2>Prototype Ed25519 co-signing quorum</h2>
          <span className="sd-badge sd-badge--status pill WARN">
            {keys.length >= 3
              ? "CONFIGURED · NOT REVIEWED"
              : "KEYS INSUFFICIENT"}
          </span>
        </div>
        {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
        <p className="muted">
          Configured role keys:{" "}
          {keys.length > 0
            ? keys.map((k) => `${k.role ?? "signer"} (${k.key_id})`).join(" · ")
            : "Loading keys..."}
        </p>
        <p className="muted">
          Key count and a cryptographic quorum do not establish institutional key
          custody, signer authority, distinct human identities, or control review.
        </p>
        {files.length === 0 ? (
          <p className="muted">
            Seal a facility file first to exercise this prototype 2-of-3 Ed25519
            credit committee / trustee signing quorum.
          </p>
        ) : (
          files.slice(0, 3).map((f) => {
            const status = cosignStatus[f.id] ?? f.quorum_status ?? "PENDING_COSIGN";
            return (
              <div key={f.id} style={{ marginBottom: 10 }}>
                <div className="row between">
                  <strong>{f.sha256.slice(0, 16)}…</strong>
                  <Pill
                    value={status === "ATTESTED_FINAL" ? "PASS" : "WARNING"}
                  />
                </div>
                <p className="muted">
                  Status: {status} · Sealed {f.sealed_at.slice(0, 19)}
                </p>
                {status !== "ATTESTED_FINAL" && (
                  <div className="row" style={{ gap: 8, marginTop: 6 }}>
                    <Button
                      variant="secondary"
                      onClick={() =>
                        void run(async () => {
                          const res = await api(
                            `/deals/${d.id}/facility-files/${f.id}/cosign`,
                            {
                              role: "collateral_agent",
                            },
                          );
                          setCosignStatus((prev) => ({
                            ...prev,
                            [f.id]: res.quorum_status,
                          }));
                        })
                      }
                    >
                      Co-sign (Collateral Agent)
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() =>
                        void run(async () => {
                          const res = await api(
                            `/deals/${d.id}/facility-files/${f.id}/cosign`,
                            {
                              role: "trustee",
                            },
                          );
                          setCosignStatus((prev) => ({
                            ...prev,
                            [f.id]: res.quorum_status,
                          }));
                        })
                      }
                    >
                      Co-sign (Trustee)
                    </Button>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      <div className="panel sd-card">
        <div className="row between">
          <h2>Covenant breach &amp; cure simulator</h2>
          <Button
            variant="secondary"
            onClick={() =>
              void run(async () => {
                await api(`/deals/${d.id}/covenants/simulate-breach`, {
                  reference: `breach-${crypto.randomUUID()}`,
                  utilization_pct: 62.0,
                  dscr: 0.92,
                  ltv_pct: 84.0,
                  ltv_limit_pct: 75.0,
                  lessee_revenue_shortfall_cents: 25_000_000,
                  cure_window_days: 15,
                });
                await refresh();
              })
            }
          >
            Simulate telemetry breach
          </Button>
        </div>
        <p className="muted">
          This panel writes synthetic telemetry, cure, and remarketing scenarios.
          Scenario amounts are not payment receipts or realized recovery proceeds.
        </p>
        {breaches.length === 0 ? (
          <p className="muted">
            No covenant breach notices active. Trigger a telemetry or revenue
            shock to test automated cure windows and default recovery waterfalls.
          </p>
        ) : (
          breaches.slice(0, 3).map((b) => (
            <div key={b.id} style={{ marginBottom: 10 }}>
              <div className="row between">
                <strong>{b.reference}</strong>
                <Pill
                  value={
                    b.status === "CURED"
                      ? "PASS"
                      : b.status === "ESCALATED_TO_DEFAULT"
                        ? "BLOCKER"
                        : "WARNING"
                  }
                />
              </div>
              <p className="muted">
                {b.source_status === "SYNTHETIC_SIMULATION"
                  ? "SYNTHETIC SCENARIO"
                  : "UNVERIFIED SOURCE"} · {b.status} · Shortfall{" "}
                {usd(b.remaining_shortfall_cents)} /{" "}
                {usd(b.cure_shortfall_cents)}
              </p>
              {b.status === "CURE_WINDOW_OPEN" && (
                <div className="row" style={{ gap: 8, marginTop: 6 }}>
                  <Button
                    variant="secondary"
                    onClick={() =>
                      void run(async () => {
                        await api(
                          `/deals/${d.id}/covenants/breaches/${b.id}/cure`,
                          {
                            cure_payment_cents: Math.max(
                              100,
                              b.remaining_shortfall_cents,
                            ),
                            evidence:
                              "SYNTHETIC SCENARIO: illustrative cure amount; no payment receipt attached",
                          },
                        );
                        await refresh();
                      })
                    }
                  >
                    Record full cure (synthetic scenario)
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() =>
                      void run(async () => {
                        await api(
                          `/deals/${d.id}/covenants/breaches/${b.id}/escalate-default`,
                          {
                            trigger: "borrower_default",
                            gross_remarketing_proceeds_cents: 120_000_000,
                            remarketing_fee_bps: 300,
                            colo_cure_cents: 5_000_000,
                            rvi_payout_cents: 30_000_000,
                            rationale:
                              "SYNTHETIC SCENARIO: illustrative uncured breach escalated to remarketing",
                          },
                        );
                        await refresh();
                      })
                    }
                  >
                    Escalate to default recovery (synthetic scenario)
                  </Button>
                </div>
              )}
              {b.recovery_waterfall && (
                <p className="muted">
                  Recovery {usd(b.recovery_waterfall.total_recovery_cents)} (
                  {b.recovery_waterfall.facility_recovery_pct}%) · Loss{" "}
                  {usd(b.recovery_waterfall.facility_loss_cents)}
                </p>
              )}
            </div>
          ))
        )}
      </div>

      <div className="panel sd-card">
        <div className="row between">
          <h2>Portfolio stress &amp; MTM residual curve</h2>
          {stress && (
            <Pill
              value={stress.breached_facility_count > 0 ? "BLOCKER" : "PASS"}
            />
          )}
        </div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
          {presets.map((p) => (
            <Button
              key={p.id}
              variant="secondary"
              onClick={() =>
                void run(async () => {
                  const res = await api(`/portfolio/stress-test`, {
                    scenario_name: p.scenario_name,
                    spot_rate_shock_pct: p.spot_rate_shock_pct,
                    utilization_shock_pct: p.utilization_shock_pct,
                    pue_delta: p.pue_delta,
                    power_cost_cents_per_kwh: p.power_cost_cents_per_kwh,
                    annual_depreciation_pct: p.annual_depreciation_pct,
                    horizon_months: p.horizon_months,
                    ltv_limit_pct: p.ltv_limit_pct,
                  });
                  setStress(res);
                })
              }
            >
              {p.scenario_name}
            </Button>
          ))}
        </div>
        {!stress ? (
          <p className="muted">
            Select a stress preset to shock H100/H200/B200 spot rates, cluster
            utilization, and PUE across all facilities and ABS pools.
          </p>
        ) : (
          <div>
            <p>
              <strong>{stress.scenario_name}</strong> · Portfolio LTV{" "}
              {stress.portfolio_stressed_ltv_pct}% · Projected loss{" "}
              {usd(stress.total_projected_loss_cents)}
            </p>
            <p className="muted">
              Principal {usd(stress.total_principal_cents)} vs MTM collateral{" "}
              {usd(stress.total_mtm_collateral_cents)} · Breached facilities:{" "}
              {stress.breached_facility_count} · Turbo-triggered ABS pools:{" "}
              {stress.turbo_triggered_pool_count}
            </p>
            {stress.abs_pools.map((pool) => (
              <div key={pool.pool_id} style={{ marginTop: 8 }}>
                <div className="row between">
                  <strong>ABS {pool.reference}</strong>
                  <Pill
                    value={
                      pool.turbo_amortization_triggered ? "BLOCKER" : "PASS"
                    }
                  />
                </div>
                {pool.tranches.map((t) => (
                  <p key={t.name} className="muted">
                    {t.name}: Loss {usd(t.stressed_loss_cents)} (
                    {t.stressed_recovery_pct}% recovery)
                  </p>
                ))}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel sd-card">
        <div className="row between">
          <h2>72-hour step-in &amp; risk-transfer desk</h2>
          {stepIn && (
            <Pill value={stepIn.abs_eligible ? "PASS" : "BLOCKER"} />
          )}
        </div>
        {stepIn ? (
          <>
            <p className="muted">
              Readiness: {stepIn.ready_rails}/{stepIn.total_rails} rails (
              {stepIn.readiness_score_pct}%) · Closing gate:{" "}
              <strong>{stepIn.closing_gate}</strong>
            </p>
            {stepIn.rails.map((r) => (
              <div
                key={r.rail}
                className="row between"
                style={{ marginBottom: 4 }}
              >
                <span className="muted">{r.label}</span>
                <Pill value={r.status === "READY" ? "PASS" : "WARNING"} />
              </div>
            ))}
            <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
              <Button
                variant="secondary"
                onClick={() =>
                  void run(async () => {
                    await api(`/deals/${d.id}/step-in/backup-operator`, {
                      operator_name: "Apex Cluster Ops",
                      takeover_window_hours: 48,
                      sla_days: 45,
                      monthly_standby_fee_cents: 3_500_000,
                      bis_nist_cleared: true,
                      evidence_reference: `SLA-${new Date().toISOString().slice(0, 10)}`,
                    });
                    await refresh();
                  })
                }
              >
                Register 48h backup operator
              </Button>
              <Button
                variant="secondary"
                onClick={() =>
                  void run(async () => {
                    await api(`/deals/${d.id}/step-in/bind-policy`, {
                      product: "RVI",
                      insurer_name: "Zurich Specialty RVI",
                      insurer_rating: "AA-",
                      vendor_affiliated: false,
                      attachment_cents: 0,
                      limit_cents: 1_500_000_000,
                      insured_value_cents: 4_000_000_000,
                      annual_premium_bps: 185,
                      tria_included: true,
                      policy_reference: `RVI-${new Date().toISOString().slice(0, 19)}`,
                    });
                    await refresh();
                  })
                }
              >
                Bind non-captive RVI
              </Button>
            </div>
          </>
        ) : (
          <p className="muted">Loading step-in readiness rails...</p>
        )}
      </div>
    </div>
  );
}
