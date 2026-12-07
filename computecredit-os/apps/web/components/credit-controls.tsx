"use client";
import { useEffect, useState } from "react";
import { api, Deal } from "./api";
import { usd } from "./credit-money";
import { Pill, useError, RequestError } from "./shared";
import { Button } from "./ui/button";
import { InstitutionalControls } from "./institutional-controls";

type Remark = {
  id: string;
  reference: string;
  sku: string;
  oracle_day: string;
  economic_ltv_pct: number;
  ltv_limit_pct: number;
  covenant_breached: boolean;
  cure_shortfall_cents: number;
  rvi_claim: {
    rvi_payout_cents: number;
    unprotected_lender_loss_cents: number;
    rvi_protected_lender_loss_cents: number;
    edp_property_payout_cents: number;
    vendor_backstop_resale_payout_cents: number;
  } | null;
};

type Gate = {
  id: string;
  reference: string;
  gate_call: "PASS" | "HOLD";
  reasons: string[];
  utilization_pct: number | null;
  monitoring: {
    telemetry_freshness?: { status: string; age_seconds: number | null };
  };
  days_late: number;
  recorded_at: string;
};

type Exposure = {
  shared_colocation_hosts: { host: string; facility_count: number }[];
  shared_offtakers: { offtaker: string; facility_count: number }[];
  contagion_alerts: {
    vector: string;
    entity: string;
    severity: string;
    reason: string;
  }[];
};

type AbsPool = {
  id: string;
  reference: string;
  total_pool_cents: number;
  rvi_floor_cents: number;
  super_senior_loss_cents: number;
  indicative_senior_tier: string;
  tranches: {
    name: string;
    share_pct: number;
    principal_cents: number;
    loss_cents: number;
    recovery_pct: number;
  }[];
};

export function CreditControls({ d }: { d: Deal }) {
  const [remarks, setRemarks] = useState<Remark[]>([]);
  const [gates, setGates] = useState<Gate[]>([]);
  const [exposure, setExposure] = useState<Exposure | null>(null);
  const [pools, setPools] = useState<AbsPool[]>([]);
  const { run, error, retryPath, allowNewAttempt } = useError();

  async function refresh() {
    const [r, g, e, p] = await Promise.all([
      api(`/deals/${d.id}/collateral-remarks`),
      api(`/radar/${d.id}/draw-gates`),
      api(`/deals/${d.id}/exposure`),
      api(`/portfolio/abs-pools`),
    ]);
    setRemarks(r);
    setGates(g);
    setExposure(e);
    setPools(p);
  }

  useEffect(() => {
    void run(refresh);
  }, [d.id]);

  return (
    <>
    <div className="grid" style={{ marginTop: 16 }}>
      <div className="panel sd-card">
        <div className="row between">
          <h2>Delayed-draw telemetry gate</h2>
          <Button
            variant="secondary"
            onClick={() =>
              void run(async () => {
                await api(`/radar/${d.id}/evaluate-draw-gate`, {
                  reference: `gate-${new Date().toISOString().slice(0, 19)}`,
                });
                await refresh();
              })
            }
          >
            Snapshot draw gate
          </Button>
        </div>
        {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
        {gates.length === 0 ? (
          <p className="muted">
            No draw gate snapshot recorded. Capturing one binds pre-RFS schedule
            and live 69.79% utilization cliff checks into facility previews.
            Missing, stale, or invalidly timed telemetry holds the gate.
          </p>
        ) : (
          gates.slice(0, 3).map((g) => (
            <div key={g.id} style={{ marginBottom: 10 }}>
              <div className="row between">
                <strong>{g.reference}</strong>
                <Pill value={g.gate_call === "HOLD" ? "BLOCKER" : "PASS"} />
              </div>
              <p className="muted">
                Telemetry freshness {g.monitoring.telemetry_freshness?.status ?? "LEGACY UNKNOWN"}
                {g.monitoring.telemetry_freshness?.age_seconds != null
                  ? ` · ${g.monitoring.telemetry_freshness.age_seconds}s old`
                  : ""}
              </p>
              {g.reasons.length > 0 ? (
                <ul>
                  {g.reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              ) : (
                <p className="muted">All pre-RFS and utilization gates passed.</p>
              )}
            </div>
          ))
        )}
      </div>

      <div className="panel sd-card">
        <h2>Collateral re-marks &amp; RVI claims</h2>
        {remarks.length === 0 ? (
          <p className="muted">
            No oracle-pinned resale_ltv re-marks recorded yet.
          </p>
        ) : (
          remarks.map((rm) => (
            <div key={rm.id} style={{ marginBottom: 10 }}>
              <div className="row between">
                <strong>
                  {rm.reference} ({rm.sku} · {rm.oracle_day})
                </strong>
                <Pill value={rm.covenant_breached ? "BLOCKER" : "PASS"} />
              </div>
              <p className="muted">
                Economic LTV {rm.economic_ltv_pct}% vs {rm.ltv_limit_pct}% limit
                {rm.cure_shortfall_cents > 0
                  ? ` · Cure shortfall ${usd(rm.cure_shortfall_cents)}`
                  : ""}
              </p>
              {rm.rvi_claim && (
                <p className="muted">
                  Calculated RVI claim {usd(rm.rvi_claim.rvi_payout_cents)}
                  (not received) · EDP/Vendor payout $0 · Loss{" "}
                  {usd(rm.rvi_claim.unprotected_lender_loss_cents)} -&gt;{" "}
                  {usd(rm.rvi_claim.rvi_protected_lender_loss_cents)}
                </p>
              )}
            </div>
          ))
        )}
      </div>

      <div className="panel sd-card">
        <h2>Cross-facility exposure &amp; contagion</h2>
        {!exposure ||
        (exposure.contagion_alerts.length === 0 &&
          exposure.shared_colocation_hosts.length === 0 &&
          exposure.shared_offtakers.length === 0) ? (
          <p className="muted">
            No shared colocation host or offtaker contagion detected across
            facilities.
          </p>
        ) : (
          <>
            {exposure.contagion_alerts.map((a, i) => (
              <div key={i} style={{ marginBottom: 8 }}>
                <Pill value={a.severity} /> <strong>{a.entity}</strong>:{" "}
                {a.reason}
              </div>
            ))}
            {exposure.shared_colocation_hosts.map((h) => (
              <p key={h.host} className="muted">
                Shared host: {h.host} ({h.facility_count} facilities)
              </p>
            ))}
            {exposure.shared_offtakers.map((o) => (
              <p key={o.offtaker} className="muted">
                Shared offtaker: {o.offtaker} ({o.facility_count} facilities)
              </p>
            ))}
          </>
        )}
      </div>

      <div className="panel sd-card">
        <h2>Multi-facility GPU ABS waterfall</h2>
        {pools.length === 0 ? (
          <p className="muted">
            No securitized GPU ABS pools recorded yet. Pool 2+ facilities via
            /api/v1/portfolio/abs-pools to model an RVI-floored super-senior
            tranche.
          </p>
        ) : (
          pools.map((p) => (
            <div key={p.id} style={{ marginBottom: 10 }}>
              <div className="row between">
                <strong><a href={`/portfolio/abs-pools/${encodeURIComponent(p.id)}`}>{p.reference}</a></strong>
                <Pill
                  value={p.super_senior_loss_cents === 0 ? "PASS" : "BLOCKER"}
                />
              </div>
              <p className="muted">
                Pool {usd(p.total_pool_cents)} · RVI floor{" "}
                {usd(p.rvi_floor_cents)} · {p.indicative_senior_tier}
              </p>
              {p.tranches.map((t) => (
                <p key={t.name} className="muted">
                  {t.name} ({t.share_pct}%): {usd(t.principal_cents)} · Loss{" "}
                  {usd(t.loss_cents)} ({t.recovery_pct}% recovery)
                </p>
              ))}
              <div className="row" style={{ gap: 8, marginTop: 6 }}>
                <Button
                  variant="secondary"
                  onClick={() =>
                    void run(async () => {
                      await api(
                        `/portfolio/abs-pools/${p.id}/remittances/collect`,
                        {
                          period_ref: `remit-${new Date().toISOString().slice(0, 19)}`,
                        },
                      );
                      await refresh();
                    })
                  }
                >
                  Collect ledger remittance
                </Button>
                <Button
                  variant="secondary"
                  onClick={() =>
                    void run(async () => {
                      const pkg = await api(
                        `/portfolio/abs-pools/${p.id}/remittances/investor-package`,
                      );
                      const url = URL.createObjectURL(
                        new Blob([JSON.stringify(pkg, null, 2)], {
                          type: "application/json",
                        }),
                      );
                      const a = document.createElement("a");
                      a.href = url;
                      a.download = `abs-investor-package-${p.reference}.json`;
                      a.click();
                      setTimeout(() => URL.revokeObjectURL(url), 1000);
                    })
                  }
                >
                  Download investor package
                </Button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
    <InstitutionalControls d={d} />
    </>
  );
}
