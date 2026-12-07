"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "./api";
import { usd } from "./credit-money";
import { Pill, RequestError, useError } from "./shared";
import { Button } from "./ui/button";

type Tranche = {
  name: string;
  share_pct: number;
  principal_cents: number;
  loss_cents: number;
  recovery_pct: number;
};

type Pool = {
  id: string;
  reference: string;
  total_pool_cents: number;
  rvi_floor_cents: number;
  super_senior_loss_cents: number;
  indicative_senior_tier: string;
  pool_sha256: string;
  created_at: string;
  members: { deal_id: string; name: string; contribution_cents: number }[];
  tranches: Tranche[];
};

export default function AbsPoolIndex() {
  const [pools, setPools] = useState<Pool[]>([]);
  const { run, error, retryPath, allowNewAttempt } = useError();

  async function refresh() {
    setPools(await api("/portfolio/abs-pools"));
  }

  useEffect(() => {
    void run(refresh);
  }, []);

  return (
    <>
      <header>
        <Link className="brand" href="/">ComputeCredit <small>OS</small></Link>
        <Link href="/">Portfolio overview</Link>
      </header>
      <main className="shell">
        <nav aria-label="Primary workspaces">
          <Link href="/">Portfolio</Link>
          <Link href="/collateral">Collateral</Link>
          <Link href="/radar">Radar</Link>
          <Link href="/oracle">Oracle</Link>
          <Link href="/portfolio/abs-pools" className="active" aria-current="page">ABS pools</Link>
        </nav>
        <p className="eyebrow">Capital markets · servicing and reconciliation</p>
        <h1>ABS pool ledger</h1>
        <p>
          Review each pool&apos;s sealed inputs, collection periods, allocation plan, investor statements,
          receipt reviews, and corrections. Modeled allocations remain separate from verified cash receipts.
        </p>
        {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
        <div className="row between">
          <p>{pools.length} recorded {pools.length === 1 ? "pool" : "pools"}</p>
          <Button variant="secondary" onClick={() => void run(refresh)}>Refresh ledger</Button>
        </div>
        {pools.length === 0 ? (
          <section className="panel" aria-live="polite">
            <h2>No ABS pools recorded</h2>
            <p>
              Pools appear here after they are assembled from eligible facility records. A modeled pool or waterfall
              is not a payment receipt, settled cash, or investor acceptance.
            </p>
          </section>
        ) : (
          <div className="grid">
            {pools.map((pool) => (
              <article className="panel" key={pool.id}>
                <div className="row between">
                  <div>
                    <p className="eyebrow">Pool reference</p>
                    <h2><Link href={`/portfolio/abs-pools/${encodeURIComponent(pool.id)}`}>{pool.reference} ↗</Link></h2>
                  </div>
                  <Pill value={pool.indicative_senior_tier.startsWith("Review") ? "REVIEW" : "MODELED"} />
                </div>
                <dl className="pool-summary">
                  <div><dt>Pool balance</dt><dd>{usd(pool.total_pool_cents)}</dd></div>
                  <div><dt>RVI floor</dt><dd>{usd(pool.rvi_floor_cents)}</dd></div>
                  <div><dt>Senior modeled loss</dt><dd>{usd(pool.super_senior_loss_cents)}</dd></div>
                  <div><dt>Created</dt><dd>{new Date(pool.created_at).toLocaleString()}</dd></div>
                </dl>
                <p>{pool.members.length} facilities · {pool.indicative_senior_tier}</p>
                <div className="pool-members">
                  {pool.members.map((member) => (
                    <p key={member.deal_id}>
                      <Link href={`/deals/${encodeURIComponent(member.deal_id)}`}>{member.name}</Link>
                      <span> · {usd(member.contribution_cents)}</span>
                    </p>
                  ))}
                </div>
                <div className="pool-tranches">
                  <h3>Modeled tranche allocation</h3>
                  {pool.tranches.map((tranche) => (
                    <p key={tranche.name}>
                      {tranche.name} ({tranche.share_pct}%) · principal {usd(tranche.principal_cents)} ·
                      modeled loss {usd(tranche.loss_cents)} · recovery {tranche.recovery_pct}%
                    </p>
                  ))}
                </div>
                <p className="digest">Pool SHA-256: <code>{pool.pool_sha256}</code></p>
                <Link className="button primary pool-open" href={`/portfolio/abs-pools/${encodeURIComponent(pool.id)}`}>
                  Open servicing and payout ledger
                </Link>
              </article>
            ))}
          </div>
        )}
      </main>
    </>
  );
}
