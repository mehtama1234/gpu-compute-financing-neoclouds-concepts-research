"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { usd } from "./credit-money";
import { Pill, RequestError, useError } from "./shared";
import { Button } from "./ui/button";

type Member = { deal_id: string; name: string; contribution_cents: number };
type Tranche = { name: string; share_pct: number; principal_cents: number; loss_cents: number; recovery_pct: number };
type Pool = {
  id: string; reference: string; members: Member[]; total_pool_cents: number;
  rvi_floor_cents: number; gross_stress_loss_cents: number; rvi_payout_cents: number;
  net_loss_after_rvi_cents: number; tranches: Tranche[]; rating_flags: string[];
  indicative_senior_tier: string; pool_sha256: string; created_at: string;
  contagion_alerts: { vector: string; entity: string; severity: string; reason: string }[];
};
type Source = {
  deal_id: string; source_type: string; reference?: string; amount_cents: number;
  receipt_status?: string; evidence_sha256?: string; posting_reference?: string;
  disposition_reference?: string; receipt_settled_at?: string;
};
type Remittance = {
  id: string; period_ref: string; period_index: number; opening_balance_cents: number;
  collections_cents: number; servicing_fee_cents: number; senior_interest_cents: number;
  senior_principal_cents: number; mezzanine_interest_cents: number;
  mezzanine_principal_cents: number; equity_residual_cents: number;
  closing_balance_cents: number; remittance_sha256: string; cash_sources: Source[];
  trigger_reasons?: string[];
};
type Verification = { verified: boolean; pool_sha256?: string; head_sha256?: string; periods_verified?: number; error?: string };

export default function AbsPoolTerminal({ id }: { id: string }) {
  const [pool, setPool] = useState<Pool | null>(null);
  const [remittances, setRemittances] = useState<Remittance[]>([]);
  const [verification, setVerification] = useState<Verification | null>(null);
  const [chainVerification, setChainVerification] = useState<Verification | null>(null);
  const { run, error, retryPath, allowNewAttempt } = useError();
  const refresh = useCallback(async () => {
    const [p, r] = await Promise.all([
      api(`/portfolio/abs-pools/${encodeURIComponent(id)}`),
      api(`/portfolio/abs-pools/${encodeURIComponent(id)}/remittances`),
    ]);
    setPool(p); setRemittances(r);
  }, [id]);

  useEffect(() => { void run(refresh); }, [refresh]);

  async function verifyPool() {
    const result = await api(`/portfolio/abs-pools/${encodeURIComponent(id)}/verify`, {});
    setVerification(result);
  }
  async function verifyChain() {
    const result = await api(`/portfolio/abs-pools/${encodeURIComponent(id)}/remittances/verify`, {});
    setChainVerification(result);
  }
  async function collect() {
    const period_ref = `operator-${new Date().toISOString().replace(/[-:.TZ]/g, "").slice(0, 14)}`;
    await api(`/portfolio/abs-pools/${encodeURIComponent(id)}/remittances/collect`, { period_ref });
    await refresh();
    setChainVerification(null);
  }

  return <main className="container" style={{ padding: "24px 0" }}>
    <p><a href="/radar">← Portfolio and controls</a></p>
    {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
    {!pool ? <p className="muted">Loading pool ledger…</p> : <>
      <div className="row between"><div><p className="muted">GPU asset backed pool</p><h1>{pool.reference}</h1></div><Pill value={pool.indicative_senior_tier.startsWith("Review") ? "REVIEW" : "MODELED"} /></div>
      <p className="muted">Created {pool.created_at} · Pool ID {pool.id}</p>
      <div className="panel">
        <h2>Sealed pool and replay</h2>
        <p>Pool {usd(pool.total_pool_cents)} · RVI floor {usd(pool.rvi_floor_cents)} · Gross stress loss {usd(pool.gross_stress_loss_cents)} · modeled RVI payout {usd(pool.rvi_payout_cents)} · net loss {usd(pool.net_loss_after_rvi_cents)}</p>
        <p className="muted">Pool digest (SHA-256): <code>{pool.pool_sha256}</code></p>
        <Button variant="secondary" onClick={() => void run(verifyPool)}>Replay sealed pool</Button>
        {verification && <p role="status">{verification.verified ? "Replay verified" : "Replay failed"} · {verification.pool_sha256 ?? verification.error}</p>}
        {pool.rating_flags?.length > 0 && <ul>{pool.rating_flags.map((flag) => <li key={flag}>{flag}</li>)}</ul>}
      </div>
      <div className="panel"><h2>Facility members</h2>{pool.members.map((m) => <p key={m.deal_id}><a href={`/deals/${encodeURIComponent(m.deal_id)}`}>{m.name} · {m.deal_id}</a> — {usd(m.contribution_cents)}</p>)}</div>
      <div className="panel"><h2>Modeled tranche stress allocation</h2>{pool.tranches.map((t) => <p key={t.name}>{t.name} ({t.share_pct}%): principal {usd(t.principal_cents)} · modeled loss {usd(t.loss_cents)} · recovery {t.recovery_pct}%</p>)}</div>
      <div className="panel"><h2>Contagion context</h2>{pool.contagion_alerts.length ? pool.contagion_alerts.map((a, i) => <p key={i}><Pill value={a.severity} /> {a.vector} · {a.entity}: {a.reason}</p>) : <p className="muted">No active contagion alerts were sealed into this pool.</p>}</div>
      <div className="panel">
        <div className="row between"><h2>Servicing remittance ledger</h2><div className="row" style={{ gap: 8 }}><Button variant="secondary" onClick={() => void run(verifyChain)}>Verify remittance chain</Button><Button variant="secondary" onClick={() => void run(collect)}>Collect eligible ledger receipts</Button></div></div>
        <p className="muted">Collection records eligible reconciled sources for trustee review. A modeled waterfall, reviewer attestation, or collection request does not establish settled cash or institutional acceptance.</p>
        {chainVerification && <p role="status">{chainVerification.verified ? `Chain verified · ${chainVerification.periods_verified ?? 0} periods` : `Chain verification failed · ${chainVerification.error ?? "digest mismatch"}`}{chainVerification.head_sha256 ? ` · Head ${chainVerification.head_sha256}` : ""}</p>}
        {!remittances.length ? <p className="muted">No remittance periods recorded.</p> : remittances.map((r) => <section key={r.id} style={{ borderTop: "1px solid var(--border, #ddd)", paddingTop: 12, marginTop: 12 }}>
          <h3>Period {r.period_index}: {r.period_ref}</h3><p>Opening {usd(r.opening_balance_cents)} · Collections {usd(r.collections_cents)} · Servicing fee {usd(r.servicing_fee_cents)} · Closing {usd(r.closing_balance_cents)}</p>
          <p>Super-senior interest {usd(r.senior_interest_cents)} · principal {usd(r.senior_principal_cents)} · Mezzanine interest {usd(r.mezzanine_interest_cents)} · principal {usd(r.mezzanine_principal_cents)} · Equity residual {usd(r.equity_residual_cents)}</p>
          <p className="muted">Remittance SHA-256: <code>{r.remittance_sha256}</code></p>
          {r.trigger_reasons?.map((reason, i) => <p key={i}>Trigger: {reason}</p>)}
          <h4>Source evidence</h4>{r.cash_sources.length ? <ul>{r.cash_sources.map((s, i) => <li key={`${s.deal_id}:${s.reference}:${i}`}><a href={`/deals/${encodeURIComponent(s.deal_id)}`}>{s.deal_id}</a> · {s.source_type} · {s.reference ?? s.posting_reference ?? s.disposition_reference} · {usd(s.amount_cents)} · {s.receipt_status ?? "status unavailable"}{s.receipt_settled_at ? ` · settled ${s.receipt_settled_at}` : ""}{s.evidence_sha256 ? <> · evidence <code>{s.evidence_sha256}</code></> : ""}</li>)}</ul> : <p className="muted">No eligible cash source receipts in this period.</p>}
        </section>)}
      </div>
      <p className="muted">Synthetic rehearsals and internal model results are not external evidence, settlement confirmation, or acceptance.</p>
    </>}
  </main>;
}
