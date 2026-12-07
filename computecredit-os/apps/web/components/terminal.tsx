"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  Boxes,
  ChartNoAxesCombined,
  FileText,
  Layers3,
  Landmark,
  RadioTower,
  ShieldCheck,
} from "lucide-react";
import { api, Deal, money } from "./api";
import { Metric, useError, RequestError } from "./shared";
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
  const links = [
    ["Portfolio", "/", Layers3],
    ["Deal room", "/deals/" + (d?.id || ""), FileText],
    ["Draw review", "/deals/" + (d?.id || "") + "/draws", Layers3],
    ["Collateral", "/collateral", Boxes],
    ["Radar", "/radar", Activity],
    ["Recovery", "/recovery/" + (d?.case_id || ""), ShieldCheck],
    ["ABS pools", "/portfolio/abs-pools", Landmark],
    ["Oracle", "/oracle", RadioTower],
  ] as const;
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
        <nav>
          {links
            .filter(([n]) =>
              n === "Recovery"
                ? Boolean(d?.case_id)
                : Boolean(d) || !["Deal room","Draw review"].includes(n),
            )
            .map(([n, url, Icon]) => (
              <Link className={mode === n ? "active" : ""} key={n} href={url}>
                <Icon size={16} />
                {n}
              </Link>
            ))}
        </nav>
        <h1>
          {
            {
              Portfolio: "Credit portfolio",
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
          <details className="panel">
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
