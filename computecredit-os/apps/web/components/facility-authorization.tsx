"use client";
import { FormEvent, useEffect, useState } from "react";
import { api } from "./api";

type Position = {
  as_of: string;
  commitment_cents: number;
  outstanding_cents: number;
  external_reserved_cents: number;
  source: string;
  encumbered_racks: string[];
};
type Line = {
  rack: string;
  approved_cents: number;
  held_cents: number;
  reason: string;
};
type Decision = {
  status: "preview" | "recorded";
  opening: Position;
  prior_reserved_cents: number;
  available_before_cents: number;
  available_after_cents: number;
  approved_cents: number;
  held_cents: number;
  racks: Line[];
  preview_hash: string;
  officer?: string;
  recorded_at?: string;
  instruction?: { rationale: string; hold_all: boolean };
};
type Result = Decision | { status: "unconfigured" };
const usd = (c: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    c / 100,
  );
function readCents(form: FormData, k: string) {
  const value = String(form.get(k));
  if (!/^\d+(\.\d{1,2})?$/.test(value))
    throw Error("Enter USD amounts with up to two decimal places.");
  const [whole, frac = ""] = value.split(".");
  const cents = Number(whole) * 100 + Number(frac.padEnd(2, "0"));
  if (!Number.isSafeInteger(cents))
    throw Error("Amount exceeds supported precision.");
  return cents;
}
export default function FacilityAuthorization({
  deal,
  review,
}: {
  deal: string;
  review: string;
}) {
  const base = "/deals/" + deal,
    route = base + "/draws/" + review + "/authorization";
  const [position, setResult] = useState<Result | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [rationale, setRationale] = useState(""),
    [hold, setHold] = useState(false);
  useEffect(() => {
    let active = true;
    api(route)
      .then((r) => {
        if (active) setResult(r);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [route]);
  async function run(f: () => Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await f();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  function opening(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    void run(async () => {
      await api(base + "/facility-opening", {
        as_of: f.get("as_of"),
        commitment_cents: readCents(f, "commitment"),
        outstanding_cents: readCents(f, "outstanding"),
        external_reserved_cents: readCents(f, "reserved"),
        encumbered_racks: String(f.get("racks"))
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean),
        source: f.get("source"),
      });
      setResult(await api(route));
    });
  }
  const result =
    position?.status === "preview" && hold
      ? {
          ...position,
          approved_cents: 0,
          held_cents: position.held_cents + position.approved_cents,
          available_after_cents: position.available_before_cents,
          racks: position.racks.map((line) =>
            line.approved_cents
              ? {
                  ...line,
                  approved_cents: 0,
                  held_cents: line.approved_cents,
                  reason: "Officer hold selected.",
                }
              : line,
          ),
        }
      : position;
  return (
    <section className="panel">
      <h2>Facility authorization</h2>
      {error && <p role="alert">{error}</p>}
      {!result && !error && <p>Loading facility position…</p>}
      {result?.status === "unconfigured" && (
        <form onSubmit={opening}>
          <h3>Record opening position</h3>
          <p>
            Reconcile the balances and encumbered racks to your servicing
            statement. Saving fixes the opening position for this facility.
          </p>
          <div className="row">
            {[
              ["commitment", "Draw commitment USD"],
              ["outstanding", "Outstanding advances USD"],
              ["reserved", "Other reservations USD"],
            ].map(([k, l]) => (
              <label key={k}>
                {l}
                <input required name={k} inputMode="decimal" />
              </label>
            ))}
          </div>
          <label>
            Statement date
            <input type="date" name="as_of" required />
          </label>
          <label>
            Statement reference
            <input required name="source" maxLength={1000} />
          </label>
          <label>
            Previously encumbered racks, comma-separated
            <input name="racks" />
          </label>
          <button disabled={busy}>Save opening position</button>
        </form>
      )}
      {result && result.status !== "unconfigured" && (
        <>
          <p>
            Opening position as of {result.opening.as_of} ·{" "}
            {result.opening.source}
          </p>
          <h3>
            {result.status === "preview"
              ? "Proposed allocation"
              : "Saved allocation"}
          </h3>
          <table>
            <tbody>
              {[
                ["Draw commitment", result.opening.commitment_cents],
                ["Outstanding advances", result.opening.outstanding_cents],
                [
                  "Opening reservations",
                  result.opening.external_reserved_cents,
                ],
                [
                  "Previously authorized in this ledger",
                  result.prior_reserved_cents,
                ],
                ["Available before decision", result.available_before_cents],
                ["Reserved by this decision", result.approved_cents],
                ["Held by this decision", result.held_cents],
                ["Available after decision", result.available_after_cents],
              ].map(([k, v]) => (
                <tr key={k}>
                  <th scope="row">{k}</th>
                  <td>{usd(Number(v))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>
            Whole racks are evaluated in draw order. A reservation consumes
            facility availability.
          </p>
          <table>
            <thead>
              <tr>
                <th>Rack</th>
                <th>Reserve</th>
                <th>Hold</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {result.racks.map((x) => (
                <tr key={x.rack}>
                  <th scope="row">{x.rack}</th>
                  <td>{usd(x.approved_cents)}</td>
                  <td>{usd(x.held_cents)}</td>
                  <td>{x.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {result.status === "recorded" ? (
            <>
              <h3>Recorded authorization</h3>
              <p>
                {result.officer} · {result.recorded_at}
              </p>
              <p>{result.instruction?.rationale}</p>
            </>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () =>
                  setResult(
                    await api(route, {
                      preview_hash: result.preview_hash,
                      hold_all: hold,
                      rationale,
                    }),
                  ),
                );
              }}
            >
              <label>
                Officer decision
                <select
                  value={hold ? "hold" : "reserve"}
                  onChange={(e) => setHold(e.target.value === "hold")}
                >
                  <option value="reserve">
                    Reserve qualifying amounts shown
                  </option>
                  <option value="hold">Hold the entire draw</option>
                </select>
              </label>
              <label>
                Decision rationale
                <textarea
                  required
                  value={rationale}
                  maxLength={2000}
                  onChange={(e) => setRationale(e.target.value)}
                />
              </label>
              {hold && (
                <p>
                  Recording this hold reserves $0.00 and preserves{" "}
                  {usd(result.available_before_cents)} in availability.
                </p>
              )}
              <button className="button primary" disabled={busy}>
                Record authorization
              </button>
            </form>
          )}
        </>
      )}
      {result?.status !== "recorded" && (
        <button
          disabled={busy}
          onClick={() => void run(async () => setResult(await api(route)))}
        >
          Refresh facility position
        </button>
      )}
    </section>
  );
}
