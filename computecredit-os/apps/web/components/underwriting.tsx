"use client";
import { useEffect, useState } from "react";
import { api, Deal, money } from "./api";
import { Chart, Metric, Pill, useError, RequestError } from "./shared";
import { Button } from "./ui/button";
type Finding = {
  title: string;
  status: string;
  span?: [number, number];
  redline?: string;
  markup_pct?: number;
};
type Doc = { digest: string; kind: string; text: string; findings: Finding[] };
export function Room({ d }: { d: Deal }) {
  const [docs, set] = useState<Doc[]>([]),
    [index, select] = useState(0),
    [focus, mark] = useState<Finding>(),
    [kind, type] = useState("colocation"),
    [floor, setFloor] = useState(4500000);
  const [rows, stack] = useState<
    {
      structure: string;
      annual_service: number;
      dscr: number;
      cancelled_dscr: number;
      residual_guarantee: number;
    }[]
  >([]);
  const { run, error, retryPath, allowNewAttempt } = useError();
  const base = "/deals/" + d.id;
  const doc = docs[index];
  const simulate = async () =>
    stack(await api(base + "/simulate-structure", { rvi_floor: floor }));
  useEffect(() => {
    void run(async () => {
      set(await api(base + "/red-flags"));
      await simulate();
    });
  }, [base]);
  return (
    <>
      <div className="metrics">
        <Metric name="Principal" value={money(d.principal)} />
        <Metric name="Tenor" value={d.tenor_months + " mo"} />
        <Metric name="Annual rate" value={(100 * d.rate).toFixed(2) + "%"} />
      </div>
      {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
      <div className="grid">
        <section className="panel sd-card">
          <h2>Source document</h2>
          <div className="row">
            <select
              aria-label="Document"
              value={index}
              onChange={(e) => {
                select(+e.target.value);
                mark(undefined);
              }}
            >
              {docs.map((v, i) => (
                <option key={v.digest + v.kind} value={i}>
                  {v.kind} · {v.digest.slice(0, 8)}
                </option>
              ))}
            </select>
          </div>
          {doc && (
            <article>
              {focus?.span ? (
                <>
                  {doc.text.slice(0, focus.span[0])}
                  <mark>{doc.text.slice(...focus.span)}</mark>
                  {doc.text.slice(focus.span[1])}
                </>
              ) : (
                doc.text
              )}
            </article>
          )}
          <h3>Ingest document</h3>
          <select
            aria-label="Document type"
            value={kind}
            onChange={(e) => type(e.target.value)}
          >
            {["colocation", "offtake", "bom"].map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          <input
            aria-label="Upload document"
            type="file"
            accept=".pdf,.txt,.json"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f)
                void run(async () => {
                  const data = new FormData();
                  data.append("kind", kind);
                  data.append("file", f);
                  const v: Doc = await api(base + "/ingest-documents", data);
                  const next: Doc[] = await api(base + "/red-flags");
                  set(next);
                  select(
                    next.findIndex(
                      (x) => x.digest === v.digest && x.kind === v.kind,
                    ),
                  );
                  mark(undefined);
                });
            }}
          />
          {kind === "bom" && (
            <p>
              BOM JSON fields per line: item, invoice, fair,
              warranty_transferable.
            </p>
          )}
        </section>
        <section className="panel sd-card">
          <h2>Clause & BOM audit</h2>
          <div className="scroll">
            {doc?.findings.map((v, i) => (
              <div key={i} className="row between">
                <button onClick={() => mark(v)}>{v.title}</button>
                <Pill value={v.status} />
              </div>
            ))}
          </div>
          {focus && (
            <p>
              {focus.redline ||
                (focus.markup_pct === undefined
                  ? "Evidence located."
                  : "Invoice markup " + focus.markup_pct + "%")}
            </p>
          )}
        </section>
      </div>
      <section className="panel sd-card">
        <h2>Capital stack simulator</h2>
        <div className="row">
          <label>
            RVI floor ($){" "}
            <input
              type="number"
              value={floor}
              onChange={(e) => setFloor(+e.target.value)}
            />
          </label>
          <Button onClick={() => void run(simulate)}>Recalculate</Button>
        </div>
        <table>
          <thead>
            <tr>
              <th>Structure</th>
              <th>Annual service</th>
              <th>DSCR</th>
              <th>Cancellation</th>
              <th>RVI floor</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.structure}>
                <td>{r.structure}</td>
                <td>{money(r.annual_service)}</td>
                <td>{r.dscr}×</td>
                <td>{r.cancelled_dscr}×</td>
                <td>{money(r.residual_guarantee)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
const shocks = [
  "NVIDIA margin cut",
  "Enterprise utilization",
  "Bullwhip unwind",
  "Hyperscaler refresh",
  "Cooling catch-up",
];
export function Collateral({ d }: { d: Deal }) {
  const [comparables, setComparables] = useState<unknown[] | null>(null);
  const [sku, setSku] = useState("H100");
  const [tier, setTier] = useState("tier1");
  const [rack, setRack] = useState(40);
  const [balloon, setBalloon] = useState(4500000);
  const [firstShipment, setFirstShipment] = useState("2024-01-01");
  const [cuts, setCuts] = useState([29, 0, 0, 0, 0]),
    [rows, setRows] = useState<Record<string, number>[]>([]),
    [floor, setFloor] = useState(4500000),
    [age, setAge] = useState(0),
    [stress, setStress] = useState<{ shock: string; value: number }[]>([]);
  const { run, error, retryPath, allowNewAttempt } = useError();
  useEffect(() => {
    let current = true;
    void run(async () => {
      // Lab02 illustrative resale trajectory. Dispersion inputs are synthetic and labeled in the UI.
      const comps = Array.from({ length: 21 }, (_, q) =>
        [0.85, 1, 1.15].map((factor) => ({
          sku: "H100",
          oem_tier: "tier1",
          rack_kw: 40,
          technology_months: q * 3,
          cleared_usd: 10000000 * Math.pow(0.67, q / 4) * factor,
          source: "synthetic lab02 scenario",
        })),
      ).flat();
      const v = await api("/collateral/residual-bands", {
        first_shipment: firstShipment,
        as_of: new Date(
          Date.UTC(
            Number(firstShipment.slice(0, 4)),
            Number(firstShipment.slice(5, 7)) - 1 + age,
            Number(firstShipment.slice(8, 10)),
          ),
        )
          .toISOString()
          .slice(0, 10),
        principal: comparables ? d.principal : 7000000,
        sku,
        oem_tier: tier,
        rack_kw: rack,
        comps: comparables || comps,
      });
      const shocks = v.rows[0].moderate
        ? await api("/collateral/stress-test", {
            collateral_usd: v.rows[0].moderate,
            haircuts_pct: cuts,
          })
        : [];
      if (current) {
        setRows(v.rows);
        setStress(shocks);
      }
    });
    return () => {
      current = false;
    };
  }, [
    cuts,
    age,
    d.id,
    d.principal,
    sku,
    tier,
    rack,
    comparables,
    firstShipment,
  ]);
  return (
    <>
      <p>
        {comparables
          ? d.name + " · imported comparable sales"
          : "Lab 02 scenario · $10M H100 fleet · simulated comparable sales"}
      </p>
      <div className="row">
        <label>
          First shipment{" "}
          <input
            type="date"
            value={firstShipment}
            onChange={(e) => e.target.value && setFirstShipment(e.target.value)}
          />
        </label>
        <label>
          SKU <input value={sku} onChange={(e) => setSku(e.target.value)} />
        </label>
        <label>
          OEM tier{" "}
          <select value={tier} onChange={(e) => setTier(e.target.value)}>
            <option>tier1</option>
            <option>custom</option>
          </select>
        </label>
        <label>
          Rack kW{" "}
          <input
            type="number"
            min="1"
            value={rack}
            onChange={(e) => setRack(+e.target.value)}
          />
        </label>
        <label>
          Import comparable sales (JSON){" "}
          <input
            type="file"
            accept=".json"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f)
                void run(async () => {
                  const v: unknown = JSON.parse(await f.text());
                  if (!Array.isArray(v))
                    throw Error("Expected an array of comparable sales");
                  setComparables(v);
                });
            }}
          />
        </label>
      </div>
      {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
      <div className="grid">
        <section className="panel sd-card">
          <h2>Residual bands & loan balance</h2>
          {rows.length > 0 && !rows[0].moderate && (
            <p>
              Insufficient comparable sales for this age, SKU, OEM tier and
              cooling class.
            </p>
          )}
          <Chart
            rows={rows.map((r) => ({ ...r, "RVI floor": floor }))}
            keys={[
              "conservative",
              "moderate",
              "dangerous",
              "balance",
              "RVI floor",
            ]}
            x="quarter"
          />
          <label>
            Technology age from first shipment · {age} months
            <input
              type="range"
              min="0"
              max="24"
              step="3"
              value={age}
              onChange={(e) => setAge(+e.target.value)}
            />
          </label>
          <div className="row">
            <label>
              Loan balloon ($){" "}
              <input
                type="number"
                min="0"
                value={balloon}
                onChange={(e) => setBalloon(+e.target.value)}
              />
            </label>
            <Button
              variant="secondary"
              disabled={!rows[0]?.conservative}
              onClick={() =>
                void run(async () => {
                  const v = await api("/collateral/size-rvi", {
                    balloon,
                    conservative: rows[0].conservative,
                  });
                  setFloor(v.floor);
                })
              }
            >
              Size RVI floor
            </Button>
          </div>
          <label>
            RVI floor ($){" "}
            <input
              type="number"
              min="0"
              value={floor}
              onChange={(e) => setFloor(+e.target.value)}
            />
          </label>
        </section>
        <section className="panel sd-card">
          <h2>Adverse scenarios</h2>
          {shocks.map((s, i) => (
            <label key={s}>
              {s} · {cuts[i]}% haircut
              <input
                type="range"
                value={cuts[i]}
                min="0"
                max="100"
                onChange={(e) =>
                  setCuts(cuts.map((x, j) => (j === i ? +e.target.value : x)))
                }
              />
            </label>
          ))}
          <h3>Ranked stressed values</h3>
          {stress.map((s) => (
            <div key={s.shock} className="row between">
              <span>{s.shock}</span>
              <output>{money(s.value)}</output>
            </div>
          ))}
        </section>
      </div>
      <div className="panel sd-card">
        <h2>Loan to conservative resale value (%)</h2>
        <Chart rows={rows} keys={["ltv"]} x="quarter" />
      </div>
    </>
  );
}
