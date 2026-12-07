"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { parseCents, usd } from "./credit-money";
import PrimaryNavigation from "./primary-navigation";
import { Pill, RequestError, useError } from "./shared";
import { Button } from "./ui/button";
import CashCorrectionWorkbench from "./cash-correction-workbench";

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
  waterfall: Record<string, number>;
};
type Verification = { verified: boolean; pool_sha256?: string; head_sha256?: string; periods_verified?: number; error?: string };
type DistributionComponent = "servicing_fee" | "super_senior_interest" | "mezzanine_interest" | "super_senior_principal" | "mezzanine_principal" | "equity_distribution";
type Payment = { payment_reference: string; component: DistributionComponent; beneficiary_reference: string; amount_cents: number };
type PaymentDraft = { key: string; component: DistributionComponent; payment_reference: string; beneficiary_reference: string; amount: string };
type DistributionPlan = {
  id: string; revision: number; plan_reference: string; recorded_by: string;
  plan_sha256: string; settlement_status: string; payments: Payment[];
  payment_statuses: { payment_reference: string; status: string }[];
  receipt_reviews: { payment_reference: string; receipt_reference: string; source_identity: string; source_authority: string; evidence_sha256: string; settled_at: string; verified_by: string }[];
  distribution_evidence_summary?: {
    payment_count: number;
    receipt_reviewed_count: number;
    statement_observation_count: number;
    statement_exception_count: number;
    unplanned_statement_payment_count: number;
    payments: {
      remittance_id?: string;
      period_index?: number;
      period_ref?: string;
      remittance_collected_cash_cents?: number;
      remittance_cash_sources?: {
        deal_id?: string;
        source_type?: string;
        receipt_reference?: string;
        facility_event_reference?: string;
        amount_cents?: number;
        receipt_status?: string;
        evidence_sha256?: string;
        facility_link_status?: string;
      }[];
      payment_reference: string;
      evidence_status: string;
      statement_observations: { statement_reference: string; line_reference: string; status: string }[];
    }[];
  };
};
type DistributionStatement = {
  id: string; statement_reference: string; source_identity: string; source_authority: string;
  source_sha256: string; recorded_by: string; recorded_at: string;
  reconciliation: {
    status_counts: Record<string, number>; matched_statement_cents: number; exception_cents: number; scope: string;
    lines: { line_reference: string; payment_reference: string; beneficiary_reference: string; amount_cents: number; status: string; expected_payment?: Payment | null }[];
  };
};
const DISTRIBUTIONS: { component: DistributionComponent; label: string; waterfall: string }[] = [
  { component: "servicing_fee", label: "Servicing fee", waterfall: "servicing_fee_paid_cents" },
  { component: "super_senior_interest", label: "Super-senior interest", waterfall: "super_senior_interest_paid_cents" },
  { component: "mezzanine_interest", label: "Mezzanine interest", waterfall: "mezzanine_interest_paid_cents" },
  { component: "super_senior_principal", label: "Super-senior principal", waterfall: "super_senior_principal_paid_cents" },
  { component: "mezzanine_principal", label: "Mezzanine principal", waterfall: "mezzanine_principal_paid_cents" },
  { component: "equity_distribution", label: "Equity distribution", waterfall: "equity_distribution_paid_cents" },
];
function centsInput(cents: number) {
  return `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
}

export default function AbsPoolTerminal({ id }: { id: string }) {
  const [pool, setPool] = useState<Pool | null>(null);
  const [remittances, setRemittances] = useState<Remittance[]>([]);
  const [verification, setVerification] = useState<Verification | null>(null);
  const [chainVerification, setChainVerification] = useState<Verification | null>(null);
  const [plans, setPlans] = useState<Record<number, DistributionPlan | null>>({});
  const [statements, setStatements] = useState<Record<number, DistributionStatement[]>>({});
  const { run, error, retryPath, allowNewAttempt } = useError();
  const refresh = useCallback(async () => {
    const [p, r] = await Promise.all([
      api(`/portfolio/abs-pools/${encodeURIComponent(id)}`),
      api(`/portfolio/abs-pools/${encodeURIComponent(id)}/remittances`),
    ]);
    setPool(p); setRemittances(r);
    const planResults = await Promise.all(r.map(async (item: Remittance) => {
      try {
        return [item.period_index, await api(`/portfolio/abs-pools/${encodeURIComponent(id)}/remittances/${item.period_index}/distribution-plan`)] as const;
      } catch (error) {
        // A period with no plan yet is a normal first-use state. Preserve the
        // plans already loaded for earlier periods instead of failing the
        // entire page refresh on the API's precise 404 detail message.
        if (
          !(error instanceof Error) ||
          (!error.message.includes("(404)") &&
            !error.message.toLowerCase().includes("distribution plan not found"))
        ) throw error;
        return [item.period_index, null] as const;
      }
    }));
    setPlans(Object.fromEntries(planResults));
    const statementResults = await Promise.all(r.map(async (item: Remittance) => [item.period_index, await api(`/portfolio/abs-pools/${encodeURIComponent(id)}/remittances/${item.period_index}/distribution-statements`)] as const));
    setStatements(Object.fromEntries(statementResults));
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

  return <>
    <header>
      <a className="brand" href="/">ComputeCredit <small>OS</small></a>
      <a href="/portfolio/abs-pools">All pools</a>
    </header>
    <main className="shell">
    <PrimaryNavigation current="ABS pools" dealId={pool?.members[0]?.deal_id} />
    {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
    {!pool ? <p className="muted">Loading pool ledger…</p> : <>
      <div className="row between"><div><p className="muted">GPU asset backed pool</p><h1>{pool.reference}</h1></div><Pill value={pool.indicative_senior_tier.startsWith("Review") ? "REVIEW" : "MODELED"} /></div>
      <p className="muted">Created {pool.created_at} · Pool ID {pool.id}</p>
      <div className="panel sd-card">
        <h2>Sealed pool and replay</h2>
        <p>Pool {usd(pool.total_pool_cents)} · RVI floor {usd(pool.rvi_floor_cents)} · Gross stress loss {usd(pool.gross_stress_loss_cents)} · modeled RVI payout {usd(pool.rvi_payout_cents)} · net loss {usd(pool.net_loss_after_rvi_cents)}</p>
        <p className="muted">Pool digest (SHA-256): <code>{pool.pool_sha256}</code></p>
        <Button variant="secondary" onClick={() => void run(verifyPool)}>Replay sealed pool</Button>
        {verification && <p role="status">{verification.verified ? "Replay verified" : "Replay failed"} · {verification.pool_sha256 ?? verification.error}</p>}
        {pool.rating_flags?.length > 0 && <ul>{pool.rating_flags.map((flag) => <li key={flag}>{flag}</li>)}</ul>}
      </div>
      <div className="panel sd-card"><h2>Facility members</h2>{pool.members.map((m) => <p key={m.deal_id}><a href={`/deals/${encodeURIComponent(m.deal_id)}`}>{m.name} · {m.deal_id}</a> — {usd(m.contribution_cents)}</p>)}</div>
      <div className="panel sd-card"><h2>Modeled tranche stress allocation</h2>{pool.tranches.map((t) => <p key={t.name}>{t.name} ({t.share_pct}%): principal {usd(t.principal_cents)} · modeled loss {usd(t.loss_cents)} · recovery {t.recovery_pct}%</p>)}</div>
      <div className="panel sd-card"><h2>Contagion context</h2>{pool.contagion_alerts.length ? pool.contagion_alerts.map((a, i) => <p key={i}><Pill value={a.severity} /> {a.vector} · {a.entity}: {a.reason}</p>) : <p className="muted">No active contagion alerts were sealed into this pool.</p>}</div>
      <div className="panel sd-card">
        <div className="row between"><h2>Servicing remittance ledger</h2><div className="row" style={{ gap: 8 }}><Button variant="secondary" onClick={() => void run(verifyChain)}>Verify remittance chain</Button><Button variant="secondary" onClick={() => void run(collect)}>Collect eligible ledger receipts</Button></div></div>
        <p className="muted">Collection records eligible reconciled sources for trustee review. A modeled waterfall, reviewer attestation, or collection request does not establish settled cash or institutional acceptance.</p>
        {chainVerification && <p role="status">{chainVerification.verified ? `Chain verified · ${chainVerification.periods_verified ?? 0} periods` : `Chain verification failed · ${chainVerification.error ?? "digest mismatch"}`}{chainVerification.head_sha256 ? ` · Head ${chainVerification.head_sha256}` : ""}</p>}
        {!remittances.length ? <p className="muted">No remittance periods recorded.</p> : remittances.map((r) => <section key={r.id} style={{ borderTop: "1px solid var(--line)", paddingTop: 12, marginTop: 12 }}>
          <h3>Period {r.period_index}: {r.period_ref}</h3><p>Opening {usd(r.opening_balance_cents)} · Collections {usd(r.collections_cents)} · Servicing fee {usd(r.servicing_fee_cents)} · Closing {usd(r.closing_balance_cents)}</p>
          <p>Super-senior interest {usd(r.senior_interest_cents)} · principal {usd(r.senior_principal_cents)} · Mezzanine interest {usd(r.mezzanine_interest_cents)} · principal {usd(r.mezzanine_principal_cents)} · Equity residual {usd(r.equity_residual_cents)}</p>
          <p className="muted">Remittance SHA-256: <code>{r.remittance_sha256}</code></p>
          {r.trigger_reasons?.map((reason, i) => <p key={i}>Trigger: {reason}</p>)}
          <h4>Source evidence</h4>{r.cash_sources.length ? <ul>{r.cash_sources.map((s, i) => <li key={`${s.deal_id}:${s.reference}:${i}`}><a href={`/deals/${encodeURIComponent(s.deal_id)}`}>{s.deal_id}</a> · {s.source_type} · {s.reference ?? s.posting_reference ?? s.disposition_reference} · {usd(s.amount_cents)} · {s.receipt_status ?? "status unavailable"}{s.receipt_settled_at ? ` · settled ${s.receipt_settled_at}` : ""}{s.evidence_sha256 ? <> · evidence <code>{s.evidence_sha256}</code></> : ""}</li>)}</ul> : <p className="muted">No eligible cash source receipts in this period.</p>}
          <DistributionSettlement poolId={id} remittance={r} plan={plans[r.period_index] ?? null} statements={statements[r.period_index] ?? []} onSaved={refresh} run={run} />
        </section>)}
      </div>
      <CashCorrectionWorkbench poolId={id} />
      <p className="muted">Synthetic rehearsals and internal model results are not external evidence, settlement confirmation, or acceptance.</p>
    </>}
    </main>
  </>;
}

function DistributionSettlement({ poolId, remittance, plan, statements, onSaved, run }: {
  poolId: string; remittance: Remittance; plan: DistributionPlan | null;
  statements: DistributionStatement[];
  onSaved: () => Promise<void>; run: (action: () => Promise<unknown>) => Promise<void>;
}) {
  const [editing, setEditing] = useState(!plan);
  const [planReference, setPlanReference] = useState("");
  const [draftPayments, setDraftPayments] = useState<PaymentDraft[] | null>(null);
  const [review, setReview] = useState<Record<string, { receipt_reference: string; source_identity: string; source_authority: string; evidence_sha256: string; settled_at: string }>>({});
  const [notice, setNotice] = useState("");
  const [statementReference, setStatementReference] = useState("");
  const [sourceIdentity, setSourceIdentity] = useState("");
  const [sourceAuthority, setSourceAuthority] = useState("");
  const [statementCsv, setStatementCsv] = useState("line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n");
  const base = `/portfolio/abs-pools/${encodeURIComponent(poolId)}/remittances/${remittance.period_index}/distribution-plan`;
  const components = DISTRIBUTIONS.map((item) => ({ ...item, amount: remittance.waterfall?.[item.waterfall] ?? 0 })).filter((item) => item.amount > 0);
  useEffect(() => { setEditing(!plan); }, [plan?.id]);
  const reviewed = new Set((plan?.receipt_reviews ?? []).map((item) => item.payment_reference));
  const defaultDrafts = () => components.map((item) => ({
    key: item.component,
    component: item.component,
    payment_reference: `period-${remittance.period_index}-${item.component}`,
    beneficiary_reference: "",
    amount: centsInput(item.amount),
  }));
  const activeDrafts = draftPayments ?? defaultDrafts();
  const centsByDraft = (draft: PaymentDraft) => {
    try { return parseCents(draft.amount); } catch { return 0; }
  };
  const payments: Payment[] = activeDrafts.map((draft) => ({
    payment_reference: draft.payment_reference.trim(),
    component: draft.component,
    beneficiary_reference: draft.beneficiary_reference.trim(),
    amount_cents: centsByDraft(draft),
  }));
  const canCreate = payments.length > 0
    && payments.every((payment) => payment.payment_reference && payment.beneficiary_reference && payment.amount_cents > 0)
    && new Set(payments.map((payment) => payment.payment_reference)).size === payments.length
    && components.every((component) => payments.filter((payment) => payment.component === component.component).reduce((total, payment) => total + payment.amount_cents, 0) === component.amount);
  function updateDraft(key: string, changes: Partial<PaymentDraft>) {
    setDraftPayments((current) => (current ?? defaultDrafts()).map((item) => item.key === key ? { ...item, ...changes } : item));
  }
  async function createPlan(event: FormEvent) {
    event.preventDefault();
    if (!canCreate || !planReference.trim()) return;
    await run(async () => {
      const body: Record<string, unknown> = { plan_reference: planReference.trim(), payments };
      if (plan) body.supersedes_plan_id = plan.id;
      await api(base, body);
      setEditing(false); setNotice("Distribution plan recorded."); await onSaved();
    });
  }
  async function submitReceipt(event: FormEvent, payment: Payment) {
    event.preventDefault();
    const form = review[payment.payment_reference];
    if (!form) return;
    await run(async () => {
      await api(`${base}/${encodeURIComponent(payment.payment_reference)}/verify-receipt`, {
        ...form, evidence_sha256: form.evidence_sha256.trim().toLowerCase(),
        settled_at: new Date(form.settled_at).toISOString(), amount_cents: payment.amount_cents,
      });
      setNotice(`Receipt review recorded for ${payment.payment_reference}.`); await onSaved();
    });
  }
  return <div className="panel sd-card" style={{ marginTop: 16 }}>
    <h4>Tranche distribution and receipt review</h4>
    <p className="muted">Plan each positive waterfall obligation exactly. Receipt review records an officer attestation and digest; it does not verify source authority or prove settlement.</p>
    {plan && <>
      <p>Plan {plan.plan_reference} · revision {plan.revision} · {plan.settlement_status} · digest <code>{plan.plan_sha256}</code></p>
      {plan.distribution_evidence_summary && <section aria-label="Combined payout evidence" style={{ borderLeft: "2px solid var(--line)", paddingLeft: 12, marginBottom: 12 }}>
        <strong>Payout evidence roll-up</strong>
        <p className="muted">{plan.distribution_evidence_summary.receipt_reviewed_count}/{plan.distribution_evidence_summary.payment_count} plan payments have a declared receipt review · {plan.distribution_evidence_summary.statement_observation_count} statement rows linked · {plan.distribution_evidence_summary.statement_exception_count} statement exceptions · {plan.distribution_evidence_summary.unplanned_statement_payment_count} unplanned payment rows.</p>
        <p className="muted">Joined plan, receipt-review, and statement references are for reconciliation only; they do not prove source authority or cash settlement.</p>
        {plan.distribution_evidence_summary.payments[0]?.remittance_cash_sources && <>
          <strong>Remittance input evidence</strong>
          <p className="muted">These facility source records contribute to the remittance period as a pool. They are not allocated one-to-one to any beneficiary payout.</p>
          <ul>{plan.distribution_evidence_summary.payments[0].remittance_cash_sources.map((source, index) => <li key={`${source.deal_id}-${source.source_type}-${source.receipt_reference}-${index}`}>
            {source.deal_id} · {source.source_type?.replaceAll("_", " ")} · {source.facility_event_reference || source.receipt_reference || "unreferenced"} · {source.amount_cents != null ? usd(source.amount_cents) : "amount unavailable"} · receipt {source.receipt_status || "status unavailable"} · facility link {source.facility_link_status || "not supplied"} · SHA-256 <code>{source.evidence_sha256 || "not supplied"}</code>
          </li>)}</ul>
        </>}
      </section>}
      <ul>{plan.payments.map((payment) => {
        const receipt = plan.receipt_reviews.find((item) => item.payment_reference === payment.payment_reference);
        const joined = plan.distribution_evidence_summary?.payments.find((item) => item.payment_reference === payment.payment_reference);
        return <li key={payment.payment_reference}>
          <strong>{payment.component.replaceAll("_", " ")}</strong> · {payment.beneficiary_reference} · {usd(payment.amount_cents)} · {payment.payment_reference}
          {joined && <p className="muted">Combined evidence: {joined.evidence_status}{joined.statement_observations.map((observation) => ` · ${observation.statement_reference}/${observation.line_reference}: ${observation.status}`)}</p>}
          {receipt ? <p className="muted">Receipt {receipt.receipt_reference} · source {receipt.source_identity} · reviewed by {receipt.verified_by} · settled {receipt.settled_at} · SHA-256 <code>{receipt.evidence_sha256}</code></p> : <ReceiptReviewForm payment={payment} value={review[payment.payment_reference]} onChange={(value) => setReview((current) => ({ ...current, [payment.payment_reference]: value }))} onSubmit={(event) => void submitReceipt(event, payment)} disabled={reviewed.has(payment.payment_reference)} />}
        </li>;
      })}</ul>
      {!editing && plan.receipt_reviews.length === 0 && <Button variant="secondary" onClick={() => { setPlanReference(`${plan.plan_reference}-rev${plan.revision + 1}`); setDraftPayments(plan.payments.map((payment) => ({ key: payment.payment_reference, ...payment, amount: centsInput(payment.amount_cents) }))); setEditing(true); }}>Prepare revised plan</Button>}
    </>}
    {notice && <p role="status">{notice}</p>}
    {plan && <section style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
      <h4>Reconcile trustee or bank statement</h4>
      <p className="muted">Import the exact CSV header below. The system records a digest and matches payment references, beneficiaries, and cents; this does not establish settlement or source authority.</p>
      <form onSubmit={(event) => { event.preventDefault(); void run(async () => {
        await api(`/portfolio/abs-pools/${encodeURIComponent(poolId)}/remittances/${remittance.period_index}/distribution-statements`, { statement_reference: statementReference.trim(), source_identity: sourceIdentity.trim(), source_authority: sourceAuthority.trim(), csv_text: statementCsv });
        setNotice("Statement reconciliation recorded. Exceptions remain visible for investigation."); await onSaved();
      }); }}>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <label>Statement reference <input required value={statementReference} onChange={(event) => setStatementReference(event.target.value)} /></label>
          <label>Source identity <input required value={sourceIdentity} onChange={(event) => setSourceIdentity(event.target.value)} /></label>
          <label>Authority basis <input required value={sourceAuthority} onChange={(event) => setSourceAuthority(event.target.value)} /></label>
        </div>
        <p><label>Statement CSV (amounts in integer cents) <textarea required rows={5} style={{ width: "100%", fontFamily: "monospace" }} value={statementCsv} onChange={(event) => setStatementCsv(event.target.value)} /></label></p>
        <Button type="submit">Record statement and reconcile</Button>
      </form>
      {statements.map((statement) => <article key={statement.id} style={{ borderTop: "1px solid var(--line)", marginTop: 12, paddingTop: 8 }}>
        <strong>{statement.statement_reference}</strong> · {statement.recorded_at} · Recorded by {statement.recorded_by}
        <p>Matched {usd(statement.reconciliation.matched_statement_cents)} · Exceptions {usd(statement.reconciliation.exception_cents)} · {Object.entries(statement.reconciliation.status_counts).map(([status, count]) => `${status}: ${count}`).join(" · ")}</p>
        {statement.reconciliation.lines.some((line) => line.status !== "MATCHED_UNVERIFIED") && <ul aria-label="Statement exceptions">{statement.reconciliation.lines.filter((line) => line.status !== "MATCHED_UNVERIFIED").map((line) => <li key={line.line_reference}><Pill value={line.status} /> {line.line_reference} · payment {line.payment_reference} · beneficiary {line.beneficiary_reference} · statement {usd(line.amount_cents)}{line.expected_payment ? ` · planned ${usd(line.expected_payment.amount_cents)}` : ""}</li>)}</ul>}
        <p className="muted">Source {statement.source_identity} · Authority declared: {statement.source_authority} · CSV SHA-256 <code>{statement.source_sha256}</code></p>
        <p className="muted">{statement.reconciliation.scope}</p>
      </article>)}
    </section>}
    {editing && <form onSubmit={(event) => void createPlan(event)}>
      <p><label>Plan reference <input required value={planReference} onChange={(event) => setPlanReference(event.target.value)} placeholder={`period-${remittance.period_index}-distribution`} /></label></p>
      {components.length === 0 ? <p className="muted">This waterfall period has no payable obligations.</p> : components.map((item) => {
        const rows = activeDrafts.filter((draft) => draft.component === item.component);
        const allocated = rows.reduce((total, draft) => total + centsByDraft(draft), 0);
        return <div key={item.component} style={{ borderTop: "1px solid var(--line)", padding: "8px 0" }}>
          <strong>{item.label}</strong> · Obligation {usd(item.amount)} · Allocated {usd(allocated)}
          {rows.map((row) => <div className="row" key={row.key} style={{ gap: 8, flexWrap: "wrap" }}>
            <label>Payment reference <input required value={row.payment_reference} onChange={(event) => updateDraft(row.key, { payment_reference: event.target.value })} /></label>
            <label>Beneficiary reference <input required value={row.beneficiary_reference} onChange={(event) => updateDraft(row.key, { beneficiary_reference: event.target.value })} /></label>
            <label>Payment amount USD <input required inputMode="decimal" value={row.amount} onChange={(event) => updateDraft(row.key, { amount: event.target.value })} /></label>
            {rows.length > 1 && <Button type="button" variant="secondary" onClick={() => setDraftPayments(activeDrafts.filter((draft) => draft.key !== row.key))}>Remove split</Button>}
          </div>)}
          <Button type="button" variant="secondary" onClick={() => setDraftPayments([...activeDrafts, { key: `${item.component}-${globalThis.crypto.randomUUID()}`, component: item.component, payment_reference: `period-${remittance.period_index}-${item.component}-${rows.length + 1}`, beneficiary_reference: "", amount: "" }])}>Add beneficiary split</Button>
        </div>;
      })}
      {components.length > 0 && !canCreate && <p className="muted" role="status">Use distinct payment references and allocate each component to its exact obligation amount.</p>}
      {components.length > 0 && <Button type="submit" disabled={!canCreate}>{plan ? "Record revised plan" : "Record distribution plan"}</Button>}
      {plan && <Button type="button" variant="secondary" onClick={() => setEditing(false)}>Cancel revision</Button>}
    </form>}
    {!plan && components.length === 0 && <p className="muted">No payable waterfall amounts; no distribution plan is needed.</p>}
  </div>;
}

function ReceiptReviewForm({ payment, value, onChange, onSubmit, disabled }: {
  payment: Payment; value?: { receipt_reference: string; source_identity: string; source_authority: string; evidence_sha256: string; settled_at: string };
  onChange: (value: { receipt_reference: string; source_identity: string; source_authority: string; evidence_sha256: string; settled_at: string }) => void;
  onSubmit: (event: FormEvent) => void; disabled: boolean;
}) {
  const current = value ?? { receipt_reference: "", source_identity: "", source_authority: "", evidence_sha256: "", settled_at: "" };
  return <form onSubmit={onSubmit} style={{ borderLeft: "2px solid var(--line)", padding: 12, margin: "8px 0" }}>
    <p>Receipt review · {usd(payment.amount_cents)} · the signed-in officer must be independent of the plan preparer</p>
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      {([ ["receipt_reference", "Receipt reference"], ["source_identity", "Source identity"], ["source_authority", "Authority basis"], ["evidence_sha256", "Evidence SHA-256"] ] as const).map(([key, label]) => <label key={key}>{label} <input required value={current[key]} onChange={(event) => onChange({ ...current, [key]: event.target.value })} /></label>)}
      <label>Settlement time <input required type="datetime-local" step={1} value={current.settled_at} onChange={(event) => onChange({ ...current, settled_at: event.target.value })} /></label>
    </div>
    <Button type="submit" disabled={disabled}>Record independent receipt review</Button>
  </form>;
}
