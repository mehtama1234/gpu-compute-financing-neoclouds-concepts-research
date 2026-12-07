"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChartNoAxesCombined } from "lucide-react";
import { api, Deal, money } from "./api";
import { Metric, useError, RequestError } from "./shared";
import PrimaryNavigation from "./primary-navigation";
import { Room, Collateral } from "./underwriting";
import FacilityRecord from "./facility-record";
import { DrawReview } from "./draw-review";
import { Radar, Recovery, Oracle } from "./operations";
export default function Terminal({
  mode = "Portfolio",
  id = "",
}: {
  mode?: string;
  id?: string;
}) {
  const [ledgerRevision, setLedgerRevision] = useState(0);
  const [deals, set] = useState<Deal[]>([]),
    [selected, pick] = useState(""),
    [loaded, ready] = useState(false);
  const { error, run, retryPath, allowNewAttempt } = useError();
  const router = useRouter();
  const currentWorkspace =
    mode === "Portfolio" ? "Overview" :
    mode === "Radar" ? "Radar" :
    mode === "Deal room" ? "Deal room" :
    mode === "Draw review" ? "Draw review" :
    mode === "Collateral" ? "Collateral" :
    mode === "Recovery" ? "Recovery" : "Oracle";
  useEffect(() => {
    void run(async () => {
      const ds: Deal[] = await api("/deals");
      if (["Deal room","Draw review"].includes(mode) && !ds.some((x) => x.id === id)) {
        pick("");
        ready(false);
        throw Error("Deal not found");
      }
      set(ds);
      let active: Deal | undefined =
        ds.find((d) => d.id === id || d.case_id === id) ||
        ds.find((d) => d.id === sessionStorage.getItem("deal")) ||
        ds[0];
      if (mode === "Recovery" && id) {
        const c = await api("/recovery/" + id);
        active = ds.find((d) => d.id === c.deal_id);
      }
      if (active) sessionStorage.setItem("deal", active.id);
      pick(active?.id || "");
      ready(true);
    });
  }, [id, mode]);
  const d = deals.find((x) => x.id === selected);
  function choose(k: string) {
    sessionStorage.setItem("deal", k);
    const deal = deals.find((x) => x.id === k);
    if (mode === "Deal room") return router.push("/deals/" + k);
    if (mode === "Draw review") return router.push("/deals/" + k + "/draws");
    if (mode === "Recovery")
      return router.push(
        deal?.case_id ? "/recovery/" + deal.case_id : "/deals/" + k,
      );
    pick(k);
  }
  return (
    <>
      <header>
        <Link className="brand" href="/">
          <ChartNoAxesCombined size={26} />
          ComputeCredit <small>OS</small>
        </Link>
          <Link className="welcome-text-link terminal-about-link" href="/welcome">
            Product overview
          </Link>
        {d && (
          <label>
            Active deal &nbsp;
            <select
              aria-label="Active deal"
              value={selected}
              onChange={(e) => choose(e.target.value)}
            >
              {deals.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </header>
      <main className="shell">
        <PrimaryNavigation current={currentWorkspace} dealId={d?.id} caseId={d?.case_id} />
        <h1>
          {
            {
              Portfolio: "GPU credit clearinghouse",
              "Deal room": "Deal underwriting",
              "Draw review": "Draw decision",
              Collateral: "Collateral workbench",
              Radar: "Live credit radar",
              Recovery: "Recovery command center",
              Oracle: "Compute oracle",
            }[mode]
          }
        </h1>
        {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
        {error === "Workspace access required" && (
          <form
            className="panel"
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              sessionStorage.setItem(
                "credit.workspace",
                String(data.get("assertion")),
              );
              location.reload();
            }}
          >
            <label>
              Identity gateway assertion{" "}
              <input type="password" name="assertion" required />
            </label>{" "}
            <button className="button primary">Sign in</button>
          </form>
        )}
        {!loaded && !error && <p>Loading portfolio…</p>}
        {loaded && mode === "Portfolio" && (
          <details className="panel create-deal" id="create-deal">
            <summary>Create financing deal</summary>
            <form
              className="row"
              onSubmit={(e) => {
                e.preventDefault();
                const fields = new FormData(e.currentTarget);
                void run(async () => {
                  const deal = await api("/deals", {
                    name: fields.get("name"),
                    principal: Number(fields.get("principal")),
                    annual_revenue: Number(fields.get("revenue")),
                    tenor_months: Number(fields.get("tenor")),
                    rate: Number(fields.get("rate")) / 100,
                  });
                  router.push("/deals/" + deal.id);
                });
              }}
            >
              <label>
                Borrower / SPV <input name="name" required maxLength={160} />
              </label>
              <label>
                Principal ($){" "}
                <input
                  type="number"
                  name="principal"
                  min="0.01"
                  step="0.01"
                  required
                />
              </label>
              <label>
                Annual revenue ($){" "}
                <input
                  type="number"
                  name="revenue"
                  min="0.01"
                  step="0.01"
                  required
                />
              </label>
              <label>
                Tenor (months){" "}
                <input type="number" name="tenor" min="1" max="240" required />
              </label>
              <label>
                Annual rate (%){" "}
                <input
                  type="number"
                  name="rate"
                  min="0"
                  max="100"
                  step="0.01"
                  required
                />
              </label>
              <button className="button primary">Create deal</button>
            </form>
          </details>
        )}
        {loaded && mode === "Portfolio" && (
          <>
            <section className="overview-hero" aria-labelledby="overview-title">
              <div className="overview-copy">
                <p className="eyebrow">GPU infrastructure finance · evidence-linked operations</p>
                <h2 id="overview-title">Move a facility from diligence to capital markets.</h2>
                <p>
                  One workspace connects underwriting, rack-level draw decisions, servicing, collateral,
                  recovery, and ABS cash operations. Each stage carries its own source record and review status.
                </p>
                <div className="row">
                  {d ? (
                    <Link className="button primary" href={`/deals/${d.id}`}>
                      Continue with {d.name}
                    </Link>
                  ) : (
                    <a className="button primary" href="#create-deal">Create a financing deal</a>
                  )}
                  <Link className="button secondary" href="/portfolio/abs-pools">Open ABS pool ledger</Link>
                </div>
              </div>
              <div className="overview-aside" aria-label="Current workspace summary">
                <span className="eyebrow">Current workspace</span>
                <strong>{deals.length}</strong>
                <span>{deals.length === 1 ? "facility in the portfolio" : "facilities in the portfolio"}</span>
                {d && <p>Selected facility · <b>{d.name}</b></p>}
                <small>Evidence and cash-settlement claims remain separately identified.</small>
              </div>
            </section>
            <section className="workflow-section" aria-labelledby="workflow-title">
              <div className="row between">
                <div>
                  <p className="eyebrow">Operating lifecycle</p>
                  <h2 id="workflow-title">Choose the next workbench</h2>
                </div>
                <span className="pill">{d ? "FACILITY SELECTED" : "START WITH ORIGINATION"}</span>
              </div>
              <div className="workflow-grid">
                {[
                  {
                    number: "01",
                    title: "Origination & underwriting",
                    text: "Review facility terms, source evidence, conditions, and the current decision record.",
                    href: d ? `/deals/${d.id}` : "#create-deal",
                    action: d ? "Open deal room" : "Create a deal",
                    ready: Boolean(d),
                  },
                  {
                    number: "02",
                    title: "Draws & servicing",
                    text: "Evaluate rack-level advances, record release decisions, and reconcile repayment receipts.",
                    href: d ? `/deals/${d.id}/draws` : "#create-deal",
                    action: "Open draw review",
                    ready: Boolean(d),
                  },
                  {
                    number: "03",
                    title: "Collateral & monitoring",
                    text: "Inspect equipment, financing exposure, infrastructure signals, and time-sensitive holds.",
                    href: "/collateral",
                    action: "Open collateral",
                    ready: true,
                  },
                  {
                    number: "04",
                    title: "Recovery & disposition",
                    text: "Coordinate intervention, custody, collateral disposition, and reviewed proceeds.",
                    href: d?.case_id ? `/recovery/${d.case_id}` : d ? `/deals/${d.id}` : "#create-deal",
                    action: d?.case_id ? "Open recovery case" : "Open recovery workflow",
                    ready: Boolean(d),
                  },
                  {
                    number: "05",
                    title: "ABS collection & payout",
                    text: "Inspect pool inputs, collect remittances, plan distributions, and reconcile trustee statements.",
                    href: "/portfolio/abs-pools",
                    action: "Open ABS pool ledger",
                    ready: true,
                  },
                  {
                    number: "06",
                    title: "Market data & oracle",
                    text: "Review compute benchmarks, collateral resale observations, and their provenance status.",
                    href: "/oracle",
                    action: "Open compute oracle",
                    ready: true,
                  },
                ].map((workflow) => (
                  <article className="workflow-card" key={workflow.number}>
                    <div className="row between">
                      <span className="workflow-number">{workflow.number}</span>
                      <span className={`workflow-state ${workflow.ready ? "available" : "waiting"}`}>
                        {workflow.ready ? "AVAILABLE" : "NEEDS A FACILITY"}
                      </span>
                    </div>
                    <h3>{workflow.title}</h3>
                    <p>{workflow.text}</p>
                    <Link href={workflow.href}>{workflow.action} <span aria-hidden="true">→</span></Link>
                  </article>
                ))}
              </div>
            </section>
          </>
        )}
        {loaded && mode === "Portfolio" && !d && (
          <section className="panel empty-portfolio" aria-live="polite">
            <p className="eyebrow">No facilities recorded</p>
            <h2>Start the lifecycle with a financing deal.</h2>
            <p>The origination workspace will take you from terms and source evidence into a first facility review.</p>
            <a className="button primary" href="#create-deal">Create a financing deal</a>
          </section>
        )}
        {d && (
          <section key={d.id + id}>
            {mode === "Portfolio" ? (
              <>
                <div className="metrics">
                  <Metric
                    name="Portfolio principal"
                    value={money(deals.reduce((t, v) => t + v.principal, 0))}
                  />
                  <Metric name="Active deals" value={String(deals.length)} />
                  <Metric
                    name="Benchmark-linked deals"
                    value={String(deals.filter((x) => x.entry).length)}
                  />
                </div>
                <div className="panel">
                  <h2>Financing exposures</h2>
                  <table>
                    <thead>
                      <tr>
                        <th>Deal</th>
                        <th>Principal</th>
                        <th>Research benchmark</th>
                      </tr>
                    </thead>
                    <tbody>
                      {deals.map((x) => (
                        <tr key={x.id}>
                          <td>
                            <Link href={"/deals/" + x.id}>{x.name} ↗</Link>
                          </td>
                          <td>{money(x.principal)}</td>
                          <td>{x.benchmark}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : mode === "Deal room" ? (
              <>
                <Room d={d} />
                <details className="panel">
                  <summary>Open recovery case</summary>
                  <form
                    className="row"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const reason = new FormData(e.currentTarget).get(
                        "trigger",
                      );
                      void run(async () => {
                        const c = await api("/recovery/" + d.id + "/trigger", {
                          trigger: reason,
                        });
                        router.push("/recovery/" + c.case_id);
                      });
                    }}
                  >
                    <label>
                      Trigger{" "}
                      <select name="trigger">
                        <option value="borrower_default">
                          Borrower default
                        </option>
                        <option value="offtaker_default">
                          Offtaker default
                        </option>
                        <option value="hardware_damage">Hardware damage</option>
                      </select>
                    </label>
                    <button className="button primary">Open case</button>
                  </form>
                </details>
              </>
            ) : mode === "Draw review" ? (
              <><DrawReview deal={d} ledgerRevision={ledgerRevision}/><FacilityRecord key={d.id} deal={d.id} onCorrection={()=>setLedgerRevision(n=>n+1)}/></>
            ) : mode === "Collateral" ? (
              <Collateral d={d} />
            ) : mode === "Radar" ? (
              <Radar d={d} />
            ) : mode === "Recovery" ? (
              <Recovery id={id} />
            ) : (
              <Oracle d={d} />
            )}
          </section>
        )}
      </main>
    </>
  );
}
