"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, Deal, money } from "./api";
import { usd } from "./credit-money";
import PrimaryNavigation from "./primary-navigation";
import { RequestError, useError } from "./shared";
import {
  CheckList,
  ClaimKey,
  ClaimMark,
  CloseFlow,
  FigureRow,
  MatchTable,
  SignOffLadder,
  StateBanner,
} from "./sd-finance/finance";
import type {
  CheckLine,
  Figure,
  FlowStage,
  LadderStep,
  MatchDoc,
  MatchRow,
} from "./sd-finance/finance";

type PoolSummary = {
  id: string;
  reference: string;
  total_pool_cents: number;
  rvi_floor_cents: number;
  super_senior_loss_cents: number;
  indicative_senior_tier: string;
  members: { deal_id: string; name: string; contribution_cents: number }[];
};

type PublicKeyInfo = {
  key_id?: string;
  role?: string;
};

type PublicKeyResponse = {
  keys?: PublicKeyInfo[];
};

const OPEN_INSTITUTIONAL_GATES: CheckLine[] = [
  {
    claim: "ABSTAINED",
    what: "Gate 1 · Six historical draw, delay, and waiver replays",
    detail:
      "Requires authorized historical records across two institutions; synthetic fixtures cannot close this gate.",
    src: "External institution",
  },
  {
    claim: "ABSTAINED",
    what: "Gate 2 · Lender-approved live shadow workflow",
    detail:
      "Requires live shadow adoption and repeat institutional usage or payment evidence.",
    src: "External institution",
  },
  {
    claim: "ABSTAINED",
    what: "Gate 3 · Production security, key custody, and retention sign-off",
    detail:
      "OIDC PKCE, WORM audit export, and PostgreSQL restore rehearsal exist in code, awaiting written institution acceptance.",
    src: "External institution",
  },
  {
    claim: "ABSTAINED",
    what: "Gate 4 · Partner recovery tabletop",
    detail:
      "Requires named participants, real datacenter operating procedures, and signed tabletop minutes.",
    src: "External partner",
  },
  {
    claim: "ABSTAINED",
    what: "Gate 5 · Permissioned arm's-length resale & rental oracle",
    detail:
      "Offline permission-history verification is implemented, awaiting institution-used permissioned sales data.",
    src: "External market source",
  },
];

const QUORUM_LADDER: LadderStep[] = [
  {
    step: "1 · Credit officer",
    what: "Pins source evidence, runs rack draw review, and prepares authorization packet.",
    state: "done",
  },
  {
    step: "2 · Collateral agent",
    what: "Verifies serial-level UCC-1 inventory, resale/rental oracle permissions, and recovery controls.",
    state: "done",
  },
  {
    step: "3 · Independent trustee",
    what: "Co-signs facility and ABS pool bundles with Ed25519 quorum key; reconciles cash receipts.",
    state: "now",
  },
  {
    step: "4 · Offline reviewer",
    what: "Replays SHA-256 digests, WORM audit chain, and Ed25519 signatures locally with zero server trust.",
  },
];

export default function CreditBoards() {
  const [deals, setDeals] = useState<Deal[]>([]);
  const [pools, setPools] = useState<PoolSummary[]>([]);
  const [keyCount, setKeyCount] = useState<number>(0);
  const [loaded, setLoaded] = useState(false);
  const { run, error, retryPath, allowNewAttempt } = useError();

  async function refresh() {
    const [nextDeals, nextPools, nextKeys] = await Promise.all([
      api("/deals") as Promise<Deal[]>,
      api("/portfolio/abs-pools") as Promise<PoolSummary[]>,
      api("/attestations/public-keys") as Promise<PublicKeyResponse>,
    ]);
    setDeals(Array.isArray(nextDeals) ? nextDeals : []);
    setPools(Array.isArray(nextPools) ? nextPools : []);
    setKeyCount(Array.isArray(nextKeys?.keys) ? nextKeys.keys.length : 0);
    setLoaded(true);
  }

  useEffect(() => {
    void run(refresh);
  }, []);

  const totalPrincipalUsd = deals.reduce(
    (sum, deal) => sum + (Number.isFinite(deal.principal) ? deal.principal : 0),
    0,
  );
  const totalPoolCents = pools.reduce(
    (sum, pool) =>
      sum + (Number.isFinite(pool.total_pool_cents) ? pool.total_pool_cents : 0),
    0,
  );
  const recoveryCount = deals.filter((deal) => Boolean(deal.case_id)).length;

  const lifecycleStages: FlowStage[] = [
    {
      name: "Origination",
      what: `${deals.length} active ${deals.length === 1 ? "facility" : "facilities"}`,
      word: deals.length > 0 ? "Observed" : "Empty",
      tone: deals.length > 0 ? "good" : "open",
    },
    {
      name: "Draw & servicing",
      what: "Rack hold/fund replay & integer-cent ledger",
      word: "Software ready",
      tone: "good",
    },
    {
      name: "Oracle & collateral",
      what: "Permission-history resale & rental marks",
      word: "Synthetic / local",
      tone: "open",
    },
    {
      name: "Recovery",
      what: `${recoveryCount} linked recovery ${recoveryCount === 1 ? "case" : "cases"}`,
      word: recoveryCount > 0 ? "Active cases" : "No cases",
      tone: "open",
    },
    {
      name: "ABS waterfall",
      what: `${pools.length} recorded ${pools.length === 1 ? "pool" : "pools"}`,
      word: pools.length > 0 ? usd(totalPoolCents) : "Modeled only",
      tone: "open",
    },
    {
      name: "Institutional gates",
      what: "5 external authorization & tabletop gates",
      word: "Open · Blocked",
      tone: "bad",
    },
  ];

  const headlineFigures: Figure[] = [
    {
      label: "Active facilities",
      value: loaded ? String(deals.length) : "…",
    },
    {
      label: "Committed principal",
      value: loaded ? money(totalPrincipalUsd) : "…",
    },
    {
      label: "Recorded ABS pools",
      value: loaded ? `${pools.length} (${usd(totalPoolCents)})` : "…",
    },
    {
      label: "Published Ed25519 keys",
      value: loaded ? String(keyCount) : "…",
    },
    {
      label: "External institutional gates",
      value: "5 open",
      hold: true,
    },
  ];

  const matchDocs: MatchDoc[] = [
    { kind: "Principal", ref: "Facility terms" },
    { kind: "Tenor & rate", ref: "Schedule" },
    { kind: "Recovery link", ref: "UCC-1 / case" },
  ];

  const matchRows: MatchRow[] =
    deals.length > 0
      ? deals.slice(0, 6).map((deal) => ({
          row: deal.name,
          values: [
            money(deal.principal),
            `${deal.tenor_months} mo · ${(deal.rate * 100).toFixed(2)}%`,
            deal.case_id ? `Case ${deal.case_id}` : "No active case",
          ],
          result: deal.case_id ? "Recovery linked" : "Performing / fixture",
          differs: Boolean(deal.case_id),
          figures: true,
        }))
      : [
          {
            row: loaded ? "No facilities recorded" : "Loading facilities…",
            values: ["—", "—", "—"],
            result: loaded ? "Empty ledger" : "Reading",
          },
        ];

  return (
    <>
      <header>
        <Link className="brand" href="/">
          ComputeCredit <small>OS</small>
        </Link>
        <span className="sd-badge sd-badge--status pill">
          Signal Desk UI · finance@0.4.0
        </span>
      </header>

      <main className="shell">
        <PrimaryNavigation current="Credit boards" />

        <div
          className="row between"
          style={{ alignItems: "center", flexWrap: "wrap", gap: "12px" }}
        >
          <div>
            <p className="eyebrow">
              Signal Desk finance boards · Evidence continuity &amp; quorum
            </p>
            <h1>Institutional credit boards</h1>
          </div>
          <div className="row" style={{ gap: "8px", flexWrap: "wrap" }}>
            <ClaimMark claim="OBSERVED">Workspace telemetry</ClaimMark>
            <ClaimMark claim="ABSTAINED">Institutional acceptance</ClaimMark>
          </div>
        </div>

        <p>
          Unified credit committee and close-readiness boards powered by the
          SHA-256-pinned <code>@mehtama1234/signal-desk-ui@0.4.0</code> finance
          module. Live API figures remain strictly separated from institutional
          sign-off.
        </p>

        {error && (
          <RequestError
            error={error}
            retryPath={retryPath}
            allowNewAttempt={allowNewAttempt}
          />
        )}

        <section className="panel sd-card" aria-label="Evidence boundary">
          <StateBanner
            label="Evidence boundary"
            meaning="Digest verification proves byte equality, not institutional acceptance."
            head="Five external institutional gates remain open"
            line="Software workflows, integer-cent conservation checks, and local WebCrypto verification are active. External historical replays, shadow production, security sign-off, recovery tabletop, and permissioned market oracle gates remain open until written partner evidence is supplied."
            tone="hold"
            action={{
              label: "Refresh board data",
              onClick: () => void run(refresh),
            }}
          />
        </section>

        <section className="panel sd-card" aria-label="Portfolio figures">
          <div className="row between" style={{ alignItems: "baseline" }}>
            <h2>Portfolio &amp; control figures</h2>
            <span className="muted">
              Live API snapshot · integer-cent pool balances
            </span>
          </div>
          <FigureRow figures={headlineFigures} />
        </section>

        <section className="panel sd-card" aria-label="Lifecycle close flow">
          <div className="row between" style={{ alignItems: "baseline" }}>
            <h2>Evidence-continuity lifecycle flow</h2>
            <div className="row" style={{ gap: "12px" }}>
              <Link href="/atlas">Open Field Atlas (SOTA) ↗</Link>
              <Link href="/security/verify">Open offline verifier ↗</Link>
            </div>
          </div>
          <CloseFlow
            stages={lifecycleStages}
            label="ComputeCredit OS evidence-continuity lifecycle stages"
          />
        </section>

        <section
          className="panel sd-card"
          aria-label="Facility reconciliation board"
        >
          <div className="row between" style={{ alignItems: "baseline" }}>
            <h2>Facility &amp; recovery cross-check</h2>
            <Link href="/">Open portfolio command ↗</Link>
          </div>
          <MatchTable
            docs={matchDocs}
            rows={matchRows}
            caption="Active facilities compared across principal, schedule, and recovery link"
          />
        </section>

        <section className="panel sd-card" aria-label="Quorum sign-off ladder">
          <div className="row between" style={{ alignItems: "baseline" }}>
            <h2>Four-eyes &amp; offline verification ladder</h2>
            <Link href="/security/access-audit">Open access audit ↗</Link>
          </div>
          <SignOffLadder
            steps={QUORUM_LADDER}
            label="Maker, collateral, trustee, and offline reviewer separation"
          />
        </section>

        <section
          className="panel sd-card"
          aria-label="External institutional readiness gates"
        >
          <CheckList
            title="External institutional readiness gates"
            aside="Cannot be closed by synthetic fixtures or CI"
            checks={OPEN_INSTITUTIONAL_GATES}
          />
        </section>

        <ClaimKey
          title="Signal Desk evidence claim grammar"
          note="Every board cell and offline verifier result uses one of these six explicit evidence states."
        />
      </main>
    </>
  );
}
