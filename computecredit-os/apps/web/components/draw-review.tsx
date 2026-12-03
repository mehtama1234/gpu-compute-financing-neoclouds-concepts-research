"use client";
import { useEffect, useState, FormEvent } from "react";
import { SourceConflicts, type Conflict } from "./source-conflicts";
import { api, Deal } from "./api";
import FacilityAuthorization from "./facility-authorization";
import { Metric } from "./shared";

type Line = { rack: string; order: string; requested_cents: number };
type Check = {
  name: string;
  passed: boolean;
  reason: string;
  evidence_ids: string[];
};
type Rack = Line & {
  call: "FUND" | "HOLD";
  checks: Check[];
  conflicts?: Conflict[];
};
type Summary = {
  id: string;
  reference: string;
  as_of: string;
  policy: string;
  fund_cents: number;
  hold_cents: number;
  requested_cents: number;
  recorded_at: string;
  prepared_by: string;
  packet_sha256: string;
};
type Evidence = {
  id: string;
  rack: string;
  order: string;
  kind: string;
  title: string;
  issuer: string;
  issued_on: string;
  available_on: string;
  fact_date: string;
  text: string;
  excerpt: string;
  source_sha256: string;
  recorded_by: string;
};
type Packet = Summary & {
  follow_up?: { parent_review_id: string; deadline: string };
  racks: Rack[];
  evidence: Evidence[];
};
type DraftLine = { rack: string; order: string; amount: string };
const kinds: Record<string, string> = {
  signed_order: "Executed order",
  signed_extension: "Executed extension",
  extension_email: "Extension correspondence",
  borrower_schedule_free: "Borrower schedule reporting rack free",
  shipment: "OEM shipment receipt",
  site_schedule: "Site ready-for-service forecast",
  acceptance: "Customer acceptance",
};
const dollars = (n: number) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: n % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(n / 100);
const blankLine = (): DraftLine => ({ rack: "", order: "", amount: "" });
const today = () => new Date().toISOString().slice(0, 10);

function cents(value: string) {
  if (!/^\d+(\.\d{1,2})?$/.test(value))
    throw Error(
      "Enter a positive dollar amount with up to two decimal places.",
    );
  const [whole, part = ""] = value.split(".");
  const result = Number(whole) * 100 + Number(part.padEnd(2, "0"));
  if (!Number.isSafeInteger(result) || result <= 0)
    throw Error("Amount is outside the supported range.");
  return result;
}

function Source({ doc }: { doc: Evidence }) {
  const start = doc.text.indexOf(doc.excerpt);
  return (
    <details className="source">
      <summary>
        {doc.title} · {doc.issuer}
      </summary>
      <p>
        {kinds[doc.kind]} · {doc.rack} · {doc.order}
      </p>
      <p>
        Issued {doc.issued_on} · Available {doc.available_on} · Recorded by{" "}
        {doc.recorded_by}
      </p>
      <pre>
        {doc.text.slice(0, start)}
        <mark>{doc.excerpt}</mark>
        {doc.text.slice(start + doc.excerpt.length)}
      </pre>
      <small>
        Source text SHA-256 <code>{doc.source_sha256}</code>
      </small>
    </details>
  );
}
function exportPacket(packet: Packet) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(packet, null, 2)], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "draw-" + packet.id + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function DrawReview({
  deal,
  ledgerRevision,
}: {
  deal: Deal;
  ledgerRevision: number;
}) {
  const base = "/deals/" + deal.id;
  const [history, setHistory] = useState<Summary[]>([]),
    [packet, setPacket] = useState<Packet | null>(null),
    [selected, setSelected] = useState("");
  const [view, setView] = useState<"review" | "draw" | "evidence">("review"),
    [lines, setLines] = useState<DraftLine[]>([blankLine()]);
  const [reference, setReference] = useState(""),
    [asOf, setAsOf] = useState(today),
    [kind, setKind] = useState("signed_order");
  const [scope, setScope] = useState({ rack: "", order: "" }),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  function show(p: Packet) {
    setPacket(p);
    setSelected((p.racks.find((x) => x.call === "HOLD") || p.racks[0]).rack);
  }
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const list: Summary[] = await api(base + "/draws");
        const saved = list.length
          ? await api(base + "/draws/" + list[0].id)
          : null;
        if (active) {
          setHistory(list);
          if (saved) show(saved);
        }
      } catch (e) {
        if (active) setError(String(e));
      }
    })();
    return () => {
      active = false;
    };
  }, [base]);
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  const row = packet?.racks.find((x) => x.rack === selected);
  function prepare(reuse: boolean) {
    setNotice("");
    setError("");
    setLines(
      reuse && packet
        ? packet.racks.map((l) => ({
            rack: l.rack,
            order: l.order,
            amount: (l.requested_cents / 100).toFixed(2),
          }))
        : [blankLine()],
    );
    setReference(reuse && packet ? packet.reference : "");
    setAsOf(today());
    setView("draw");
  }
  function saveDraw(e: FormEvent) {
    e.preventDefault();
    void act(async () => {
      const p: Packet = await api(base + "/draws", {
        reference,
        as_of: asOf,
        racks: lines.map((l) => ({
          rack: l.rack.trim(),
          order: l.order.trim(),
          requested_cents: cents(l.amount),
        })),
      });
      show(p);
      setHistory(await api(base + "/draws"));
      setView("review");
    });
  }
  function saveEvidence(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    void act(async () => {
      await api(base + "/draw-evidence", {
        ...Object.fromEntries(form),
        kind,
        milestone: kind === "signed_order" ? form.get("milestone") : null,
      });
      setView("review");
      setNotice("Evidence saved. Prepare a new review to apply it.");
    });
  }
  return (
    <div className="draw-workspace">
      <div className="row between">
        <p>{deal.name} · USD</p>
        <div className="actions">
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => {
              setScope({ rack: row?.rack || "", order: row?.order || "" });
              setError("");
              setView("evidence");
            }}
          >
            Add evidence
          </button>
          <button
            type="button"
            className="button primary"
            disabled={busy}
            onClick={() => prepare(false)}
          >
            New draw
          </button>
        </div>
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {view === "draw" && (
        <form className="panel" onSubmit={saveDraw}>
          <h2>Prepare draw review</h2>
          <div className="row">
            <label>
              Draw reference{" "}
              <input
                required
                maxLength={100}
                value={reference}
                onChange={(e) => setReference(e.target.value)}
              />
            </label>
            <label>
              Decision date{" "}
              <input
                required
                type="date"
                max={today()}
                value={asOf}
                onChange={(e) => setAsOf(e.target.value)}
              />
            </label>
          </div>
          {lines.map((line, i) => (
            <div className="row" key={i}>
              {(["rack", "order", "amount"] as const).map((k) => (
                <label key={k}>
                  {
                    {
                      rack: "Rack ID",
                      order: "Order reference",
                      amount: "Requested USD",
                    }[k]
                  }{" "}
                  <input
                    required
                    inputMode={k === "amount" ? "decimal" : "text"}
                    maxLength={100}
                    value={line[k]}
                    onChange={(e) =>
                      setLines(
                        lines.map((v, j) =>
                          j === i ? { ...v, [k]: e.target.value } : v,
                        ),
                      )
                    }
                  />
                </label>
              ))}
              {lines.length > 1 && (
                <button
                  type="button"
                  onClick={() => setLines(lines.filter((_, j) => j !== i))}
                >
                  Remove rack
                </button>
              )}
            </div>
          ))}
          <div className="actions">
            <button
              className="button secondary"
              type="button"
              onClick={() => setLines([...lines, blankLine()])}
            >
              Add rack
            </button>
            <button disabled={busy} className="button primary">
              Evaluate and save
            </button>
            <button type="button" onClick={() => setView("review")}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {view === "evidence" && (
        <form className="panel" onSubmit={saveEvidence}>
          <h2>Record source evidence</h2>
          <p>
            Verify the source and its rack, order and dates. An executed
            amendment requires a signed document.
          </p>
          <div className="row">
            <label>
              Rack ID <input required name="rack" defaultValue={scope.rack} />
            </label>
            <label>
              Order reference{" "}
              <input required name="order" defaultValue={scope.order} />
            </label>
            <label>
              Document type{" "}
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                {Object.entries(kinds).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="row">
            <label>
              Document title <input required name="title" />
            </label>
            <label>
              Issuer <input required name="issuer" />
            </label>
            {kind === "signed_order" && (
              <label>
                Required milestone{" "}
                <select name="milestone">
                  <option value="shipment">Shipment</option>
                  <option value="acceptance">Customer acceptance</option>
                </select>
              </label>
            )}
          </div>
          <div className="row">
            {[
              ["issued_on", "Issued on"],
              ["available_on", "Available to lender on"],
              [
                "fact_date",
                (
                  {
                    signed_order: "Signed cutoff",
                    signed_extension: "Amended cutoff",
                    extension_email: "Proposed cutoff",
                    borrower_schedule_free: "Borrower status date",
                    shipment: "Actual shipment date",
                    site_schedule: "Forecast RFS date",
                    acceptance: "Actual acceptance date",
                  } as Record<string, string>
                )[kind] || "Event date",
              ],
            ].map(([k, v]) => (
              <label key={k}>
                {v} <input type="date" required name={k} />
              </label>
            ))}
          </div>
          <label>
            Source text
            <textarea required name="text" maxLength={60000} rows={4} />
          </label>
          <label>
            Exact supporting excerpt
            <textarea required name="excerpt" maxLength={4000} rows={2} />
          </label>
          <div className="actions">
            <button className="button primary" disabled={busy}>
              Save evidence
            </button>
            <button type="button" onClick={() => setView("review")}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {view === "review" &&
        (!packet ? (
          <p>
            No saved draw review. Add the evidence on file, then enter the
            requested rack amounts.
          </p>
        ) : (
          <>
            <div className="row between">
              <label>
                Saved review{" "}
                <select
                  disabled={busy}
                  value={packet.id}
                  onChange={(e) => {
                    const id = e.target.value;
                    void act(async () =>
                      show(await api(base + "/draws/" + id)),
                    );
                  }}
                >
                  {history.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.reference} · {p.as_of} · {p.id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </label>
              <button onClick={() => exportPacket(packet)}>
                Export evidence packet
              </button>
            </div>
            <div className="metrics">
              <Metric
                name="Requested"
                value={dollars(packet.requested_cents)}
              />
              <Metric
                name="Recommend funding"
                value={dollars(packet.fund_cents)}
              />
              <Metric name="Hold" value={dollars(packet.hold_cents)} />
            </div>
            <section className="panel">
              <h2>Rack decisions</h2>
              <table>
                <thead>
                  <tr>
                    <th>Rack / order</th>
                    <th>Requested</th>
                    <th>Call</th>
                    <th>Basis</th>
                  </tr>
                </thead>
                <tbody>
                  {packet.racks.map((r) => (
                    <tr key={r.rack}>
                      <td>
                        <button
                          aria-pressed={r.rack === selected}
                          onClick={() => setSelected(r.rack)}
                        >
                          {r.rack}
                        </button>
                        <br />
                        <small>{r.order}</small>
                      </td>
                      <td>{dollars(r.requested_cents)}</td>
                      <td>
                        <span
                          className={
                            "pill " + (r.call === "HOLD" ? "BLOCKER" : "PASS")
                          }
                        >
                          {r.call}
                        </span>
                      </td>
                      <td>
                        {!!r.conflicts?.length && (
                          <strong>Conflicting sources · </strong>
                        )}
                        {r.checks.find((c) => !c.passed)?.reason ||
                          "Applicable funding conditions evidenced."}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
            {row && (
              <section className="panel">
                <div className="row between">
                  <h2>Evidence for {row.rack}</h2>
                  <span className="mono">
                    {dollars(row.requested_cents)} · {row.call}
                  </span>
                </div>
                <SourceConflicts items={row.conflicts} />
                {row.checks.map((c, i) => (
                  <div className="draw-check" key={i}>
                    <h3>{c.name}</h3>
                    <p>{c.reason}</p>
                    {c.evidence_ids.map((id) => {
                      const doc = packet.evidence.find((d) => d.id === id);
                      return doc ? <Source doc={doc} key={id} /> : null;
                    })}
                  </div>
                ))}
              </section>
            )}
            <div className="row between">
              <small>
                Policy {packet.policy} · As of {packet.as_of} · Prepared by{" "}
                {packet.prepared_by}
              </small>
              <button
                className="button secondary"
                onClick={() => prepare(true)}
              >
                Re-evaluate these racks
              </button>
            </div>
            {packet.follow_up && (
              <p>
                Funding deadline {packet.follow_up.deadline} ·{" "}
                <button
                  onClick={() =>
                    void act(async () =>
                      show(
                        await api(
                          base + "/draws/" + packet.follow_up!.parent_review_id,
                        ),
                      ),
                    )
                  }
                >
                  Open original hold
                </button>
              </p>
            )}
            <FacilityAuthorization
              key={packet.id}
              deal={deal.id}
              review={packet.id}
              ledgerRevision={ledgerRevision}
              onReview={async (id, rack) => {
                show(await api(base + "/draws/" + id));
                if (rack) setSelected(rack);
                setHistory(await api(base + "/draws"));
              }}
            />
          </>
        ))}
    </div>
  );
}
