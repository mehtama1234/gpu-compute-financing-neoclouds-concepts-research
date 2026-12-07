"use client";
import { FormEvent, useEffect, useState } from "react";
import { usd } from "./credit-money";
import { api, clearPendingIdempotencyKey, retryPathForError } from "./api";
import { RequestError } from "./shared";

type Assignment = { rack: string; owner: string; condition: string };
type Plan = { deadline: string; assignments: Assignment[] };

export default function HoldPlan({
  route,
  racks,
  encumbered,
  onReview,
}: {
  route: string;
  racks: string[];
  encumbered: string[];
  onReview: (id: string, rack?: string) => Promise<void>;
}) {
  const [outcome, setOutcome] = useState<{
    closed: boolean;
    held_cents: number;
    booked_cents: number;
    available_cents: number;
    racks: { rack: string; review_id: string }[];
  } | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [retryPath, setRetryPath] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    api(route + "/hold-plan")
      .then((p) => {
        if (active) setPlan(p);
      })
      .catch((e) => {
        if (active) setError(String(e));
      });
    return () => {
      active = false;
    };
  }, [route]);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setRetryPath(null);
    setNotice("");
    try {
      await fn();
    } catch (e) {
      setError(String(e));
      setRetryPath(retryPathForError(e));
    } finally {
      setBusy(false);
    }
  }
  async function allowNewAttempt() {
    if (retryPath) await clearPendingIdempotencyKey(retryPath);
    setRetryPath(null);
    setError("");
  }
  function assign(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    void run(async () =>
      setPlan(
        await api(route + "/hold-plan", {
          deadline: new Date(String(f.get("deadline"))).toISOString(),
          assignments: racks.map((rack, i) => ({
            rack,
            owner: f.get("owner" + i),
            condition: f.get("condition" + i),
          })),
        }),
      ),
    );
  }
  function release(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    void run(async () => {
      const result = await api(
        route + "/opening-release",
        Object.fromEntries(f),
      );
      setNotice(
        "Opening release recorded for " +
          result.rack +
          " · " +
          result.reference +
          ". Facility dollars are unchanged.",
      );
    });
  }
  return (
    <section aria-label="Hold resolution">
      <h3>Resolve held racks</h3>
      {error && (
        <RequestError
          error={error}
          retryPath={retryPath}
          allowNewAttempt={allowNewAttempt}
        />
      )}
      {notice && <p role="status">{notice}</p>}
      {plan ? (
        <>
          <p>
            Funding deadline <time>{plan.deadline}</time>
          </p>
          <button
            disabled={busy}
            onClick={() =>
              void run(async () =>
                setOutcome(await api(route + "/hold-outcome")),
              )
            }
          >
            Check deadline outcome
          </button>
          {outcome && (
            <p>
              {outcome.closed ? "At deadline" : "So far"} · Booked{" "}
              {usd(outcome.booked_cents)} · Held {usd(outcome.held_cents)} ·
              Available {usd(outcome.available_cents)}{" "}
              {outcome.racks.map((r) => (
                <button
                  key={r.rack}
                  onClick={() => void run(() => onReview(r.review_id, r.rack))}
                >
                  Inspect {r.rack} decision
                </button>
              ))}
            </p>
          )}
          {plan.assignments.map((a) => (
            <p key={a.rack}>
              <strong>{a.rack}</strong> · {a.owner} · {a.condition}
            </p>
          ))}
          <button
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const child = await api(route + "/redecision", {});
                await onReview(child.id);
              })
            }
          >
            Review held racks against current evidence
          </button>
        </>
      ) : (
        <form onSubmit={assign}>
          <label>
            Funding deadline (local time)
            <input required type="datetime-local" name="deadline" />
          </label>
          {racks.map((rack, i) => (
            <fieldset key={rack}>
              <legend>{rack}</legend>
              <label>
                Owner for {rack}
                <input required name={"owner" + i} maxLength={100} />
              </label>
              <label>
                Release condition for {rack}
                <input required name={"condition" + i} maxLength={2000} />
              </label>
            </fieldset>
          ))}
          <button disabled={busy}>Save hold plan</button>
        </form>
      )}
      {encumbered.length > 0 && (
        <details>
          <summary>Record a release of an opening encumbrance</summary>
          <form onSubmit={release}>
            <label>
              Opening rack
              <select name="rack">
                {encumbered.map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            </label>
            <label>
              Release reference
              <input required name="reference" maxLength={100} />
            </label>
            <label>
              Releasing issuer
              <input required name="issuer" maxLength={100} />
            </label>
            <label>
              Release evidence
              <textarea required name="text" maxLength={2000} />
            </label>
            <button disabled={busy}>Record opening release</button>
          </form>
        </details>
      )}
    </section>
  );
}
