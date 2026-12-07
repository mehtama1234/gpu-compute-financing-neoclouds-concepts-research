"use client";
import { useEffect, useState, FormEvent } from "react";
import { SourceConflicts, type Conflict } from "./source-conflicts";
import {
  api,
  clearPendingIdempotencyKey,
  Deal,
  retryPathForError,
} from "./api";
import FacilityAuthorization from "./facility-authorization";
import { Metric, RequestError } from "./shared";

type Line = {
  rack: string;
  order: string;
  requested_cents: number;
  preparer_rationale?: string;
};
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
  synthetic?: boolean;
  recorded_by?: string;
};
type Packet = Summary & {
  deadline_at?: string | null;
  follow_up?: { parent_review_id: string; deadline: string };
  racks: Rack[];
  evidence: Evidence[];
};
type DraftLine = { rack: string; order: string; amount: string; rationale: string };
type ReplayInput = { rack: string; order: string; requested_cents: number };
type ReplayPacket = {
  review_id: string;
  deal_id: string;
  reference: string;
  as_of: string;
  policy: string;
  deadline_at?: string | null;
  deadline_source_status?: string;
  source_status: string;
  racks: ReplayInput[];
  evidence: Evidence[];
};
type ReplaySession = { started_at: string; deadline_at?: string | null };
type ReplayResult = {
  id?: string;
  recorded?: boolean;
  matches_original?: boolean;
  differences?: { rack?: string; field: string }[];
  racks?: {
    rack: string;
    call: string;
    rationale?: string;
    required_actions: string[];
    cited_evidence_ids: string[];
  }[];
  preparer_rationales?: Record<string, string>;
  fund_cents?: number;
  hold_cents?: number;
  session_started_at?: string | null;
  elapsed_seconds?: number | null;
  deadline_at?: string | null;
  completed_before_deadline?: boolean | null;
};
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
const blankLine = (): DraftLine => ({
  rack: "",
  order: "",
  amount: "",
  rationale: "",
});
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
        Issued {doc.issued_on} · Reported availability {doc.available_on} (unverified)
        {doc.recorded_by ? " · Recorded by " + doc.recorded_by : ""}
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

function independentReviewerHref(reviewId: string) {
  const url = new URL(window.location.href);
  url.searchParams.set("mode", "independent");
  url.searchParams.set("review_id", reviewId);
  url.hash = "";
  return url.toString();
}

const REQUIRED_ACTIONS = [
  "Governing order",
  "Shipment",
  "Customer acceptance",
  "Milestone sequence",
  "Delivery cutoff",
  "Unconfirmed past milestone",
  "Conflicting evidence",
];

function IndependentReplay({
  dealId,
  packet,
  session,
  saved,
}: {
  dealId: string;
  packet: ReplayPacket;
  session: ReplaySession | null;
  saved: ReplayResult | null;
}) {
  const [calls, setCalls] = useState<Record<string, string>>(() =>
    Object.fromEntries((saved?.racks || []).map((row) => [row.rack, row.call])),
  );
  const [actions, setActions] = useState<Record<string, string[]>>(() =>
    Object.fromEntries(
      (saved?.racks || []).map((row) => [row.rack, row.required_actions]),
    ),
  );
  const [rationales, setRationales] = useState<Record<string, string>>(() =>
    Object.fromEntries((saved?.racks || []).map((row) => [row.rack, row.rationale || ""])),
  );
  const [citations, setCitations] = useState<Record<string, string[]>>(() =>
    Object.fromEntries(
      (saved?.racks || []).map((row) => [row.rack, row.cited_evidence_ids]),
    ),
  );
  const [result, setResult] = useState<ReplayResult | null>(saved);
  const [error, setError] = useState("");
  const [retryPath, setRetryPath] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const base = "/deals/" + dealId + "/draws/" + packet.review_id;
  const sourceStatusLabels: Record<string, string> = {
    synthetic_fixture: "Synthetic fixture",
    mixed_synthetic_and_unverified: "Mixed synthetic and unverified sources",
    provenance_unverified: "Source provenance unverified",
    no_source_evidence: "No source evidence in packet",
  };
  const sourceStatus =
    sourceStatusLabels[packet.source_status] || packet.source_status;
  const fundCents = packet.racks.reduce(
    (sum, rack) => sum + (calls[rack.rack] === "FUND" ? rack.requested_cents : 0),
    0,
  );
  const totalCents = packet.racks.reduce(
    (sum, rack) => sum + rack.requested_cents,
    0,
  );
  const complete = packet.racks.every(
    (rack) =>
      !!calls[rack.rack] &&
      !!(rationales[rack.rack] || "").trim() &&
      (!packet.evidence.some((doc) => doc.rack === rack.rack) ||
        (citations[rack.rack] || []).length > 0),
  );
  async function submit() {
    setBusy(true);
    setError("");
    setRetryPath(null);
    try {
      const response: ReplayResult = await api(base + "/independent-review", {
        racks: packet.racks.map((rack) => ({
          rack: rack.rack,
          call: calls[rack.rack],
          rationale: rationales[rack.rack] || "",
          required_actions: actions[rack.rack] || [],
          cited_evidence_ids: citations[rack.rack] || [],
        })),
        fund_cents: fundCents,
        hold_cents: totalCents - fundCents,
      });
      setResult(response);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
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
  return (
    <section className="panel sd-card">
      <h2>Independent draw replay</h2>
      <p>
        Frozen packet · {packet.reference} · decision date {packet.as_of} ·{" "}
        {sourceStatus}
      </p>
      <p>
        Review each rack from the dated sources. Record your call, required
        actions, and supporting citations before the system compares your result.
        A source not marked synthetic is not thereby verified. Availability dates
        are operator-reported and are not authenticated by this application.
      </p>
      {packet.racks.map((rack) => {
        const documents = packet.evidence.filter((doc) => doc.rack === rack.rack);
        return (
          <fieldset className="panel sd-card" key={rack.rack}>
            <legend>
              {rack.rack} · {rack.order} · requested {dollars(rack.requested_cents)}
            </legend>
            <label>
              Your call{" "}
              <select
                value={calls[rack.rack] || ""}
                disabled={!!result || busy}
                onChange={(event) =>
                  setCalls({ ...calls, [rack.rack]: event.target.value })
                }
              >
                <option value="">Choose FUND or HOLD</option>
                <option value="FUND">FUND</option>
                <option value="HOLD">HOLD</option>
              </select>
            </label>
            <label>
              Your rationale
              <textarea
                value={rationales[rack.rack] || ""}
                maxLength={4000}
                rows={3}
                disabled={!!result || busy}
                onChange={(event) =>
                  setRationales({ ...rationales, [rack.rack]: event.target.value })
                }
              />
            </label>
            <p>Open checks and required actions</p>
            <div className="row">
              {REQUIRED_ACTIONS.map((action) => (
                <label key={action}>
                  <input
                    type="checkbox"
                    disabled={!!result || busy}
                    checked={(actions[rack.rack] || []).includes(action)}
                    onChange={(event) => {
                      const current = actions[rack.rack] || [];
                      setActions({
                        ...actions,
                        [rack.rack]: event.target.checked
                          ? [...current, action]
                          : current.filter((item) => item !== action),
                      });
                    }}
                  />{" "}
                  {action}
                </label>
              ))}
            </div>
            {documents.length > 0 && (
              <div>
                <p>Supporting source passages</p>
                {documents.map((doc) => (
                  <div className="source" key={doc.id}>
                    <label>
                      <input
                        type="checkbox"
                        disabled={!!result || busy}
                        checked={(citations[rack.rack] || []).includes(doc.id)}
                        onChange={(event) => {
                          const current = citations[rack.rack] || [];
                          setCitations({
                            ...citations,
                            [rack.rack]: event.target.checked
                              ? [...current, doc.id]
                              : current.filter((item) => item !== doc.id),
                          });
                        }}
                      />{" "}
                      {doc.title} · {doc.issuer} · {doc.issued_on} · reported available {doc.available_on} (unverified)
                    </label>
                    <blockquote>{doc.excerpt}</blockquote>
                    <small>{doc.synthetic ? "Synthetic source" : "Unverified source"}</small>
                    <details>
                      <summary>Inspect full recorded source text</summary>
                      <pre>{doc.text}</pre>
                      <small>SHA-256 <code>{doc.source_sha256}</code></small>
                    </details>
                  </div>
                ))}
              </div>
            )}
          </fieldset>
        );
      })}
      <div className="metrics">
        <Metric name="Your fund amount" value={dollars(fundCents)} />
        <Metric name="Your hold amount" value={dollars(totalCents - fundCents)} />
      </div>
      {error && (
        <RequestError
          error={error}
          retryPath={retryPath}
          allowNewAttempt={allowNewAttempt}
        />
      )}
      <p>
        Server-recorded replay start: {session?.started_at || "not recorded"} ·
        decision deadline: {packet.deadline_at
          ? `${packet.deadline_at} (operator supplied; unverified)`
          : "not provided"}
      </p>
      {result ? (
        <div role="status">
          <h3>{result.matches_original ? "Replay matches" : "Replay differs"}</h3>
          <p>
            Recorded as an independent replay. Agreement is a reproducibility
            measure, not an endorsement of the original credit decision.
          </p>
          <p>
            Server-recorded review time: {result.elapsed_seconds == null
              ? "not available"
              : `${result.elapsed_seconds.toFixed(1)} seconds`} · deadline: {result.completed_before_deadline === null || result.completed_before_deadline === undefined
                ? "not recorded"
                : result.completed_before_deadline
                  ? "met"
                  : "missed"}
          </p>
          {result.differences?.map((item, index) => (
            <p key={index}>{item.rack ? item.rack + ": " : ""}{item.field} differs</p>
          ))}
          {result.racks?.map((row) => (
            <div key={row.rack}>
              <p><strong>{row.rack} reviewer rationale:</strong> {row.rationale}</p>
              {result.preparer_rationales?.[row.rack] && (
                <p><strong>{row.rack} original preparer rationale:</strong>{" "}
                  {result.preparer_rationales[row.rack]}</p>
              )}
            </div>
          ))}
        </div>
      ) : (
        <button
          type="button"
          className="button primary"
          disabled={!complete || busy}
          onClick={() => void submit()}
        >
          {busy ? "Saving replay…" : "Submit independent replay"}
        </button>
      )}
    </section>
  );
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
  const [replayPacket, setReplayPacket] = useState<ReplayPacket | null>(null),
    [replayResult, setReplayResult] = useState<ReplayResult | null>(null),
    [replaySession, setReplaySession] = useState<ReplaySession | null>(null);
  const [view, setView] = useState<"review" | "draw" | "evidence">("review"),
    [lines, setLines] = useState<DraftLine[]>([blankLine()]);
  const [reference, setReference] = useState(""),
    [asOf, setAsOf] = useState(today),
    [deadlineAt, setDeadlineAt] = useState(""),
    [kind, setKind] = useState("signed_order");
  const [scope, setScope] = useState({ rack: "", order: "" }),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [retryPath, setRetryPath] = useState<string | null>(null);
  const [handoffNotice, setHandoffNotice] = useState("");
  const [handoffHref, setHandoffHref] = useState("");
  function show(p: Packet) {
    setPacket(p);
    setHandoffHref(independentReviewerHref(p.id));
    setSelected((p.racks.find((x) => x.call === "HOLD") || p.racks[0]).rack);
  }
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const list: Summary[] = await api(base + "/draws");
        let saved: Packet | null = null;
        let replay: ReplayPacket | null = null;
        let ownReplay: ReplayResult | null = null;
        const query = new URLSearchParams(window.location.search);
        const independentMode = query.get("mode") === "independent";
        const requestedReviewId = independentMode ? query.get("review_id") : null;
        const selectedReview = requestedReviewId
          ? list.find((item) => item.id === requestedReviewId)
          : list[0];
        if (requestedReviewId && !selectedReview) {
          throw new Error("The requested draw review is not in this deal history.");
        }
        if (selectedReview) {
          const reviewBase = base + "/draws/" + selectedReview.id;
          const loadIndependentReplay = async () => {
            const own = await api(reviewBase + "/independent-review");
            let session: ReplaySession | null = null;
            if (!own.recorded) {
              session = await api(reviewBase + "/replay-session", {});
            } else {
              const priorSession = await api(reviewBase + "/replay-session");
              session = priorSession.recorded ? priorSession : null;
            }
            replay = await api(reviewBase + "/replay-packet");
            ownReplay = own.recorded ? own : null;
            if (active) setReplaySession(session);
          };
          if (independentMode) {
            await loadIndependentReplay();
          } else {
            try {
              saved = await api(reviewBase);
            } catch {
              await loadIndependentReplay();
            }
          }
        }
        if (active) {
          setHistory(list);
          if (saved) show(saved);
          if (replay) {
            setReplayPacket(replay);
            setReplayResult(ownReplay);
          }
        }
      } catch (e) {
        if (active) {
          setError(String(e));
          setRetryPath(retryPathForError(e));
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [base]);
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setRetryPath(null);
    setNotice("");
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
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
            rationale: l.preparer_rationale || "",
          }))
        : [blankLine()],
    );
    setReference(reuse && packet ? packet.reference : "");
    setAsOf(today());
    setDeadlineAt("");
    setView("draw");
  }
  function saveDraw(e: FormEvent) {
    e.preventDefault();
    void act(async () => {
      const p: Packet = await api(base + "/draws", {
        reference,
        as_of: asOf,
        deadline_at: deadlineAt ? new Date(deadlineAt).toISOString() : null,
        racks: lines.map((l) => ({
          rack: l.rack.trim(),
          order: l.order.trim(),
          requested_cents: cents(l.amount),
          rationale: l.rationale,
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
  if (replayPacket) {
    return (
      <div className="draw-workspace">
        <p>{deal.name} · USD</p>
        <IndependentReplay
          dealId={deal.id}
          packet={replayPacket}
          session={replaySession}
          saved={replayResult}
        />
      </div>
    );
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
        <RequestError
          error={error}
          retryPath={retryPath}
          allowNewAttempt={allowNewAttempt}
        />
      )}
      {notice && <p role="status">{notice}</p>}
      {view === "draw" && (
        <form className="panel sd-card" onSubmit={saveDraw}>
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
            <label>
              Decision deadline (optional; use institution's recorded deadline; not verified here){" "}
              <input
                type="datetime-local"
                value={deadlineAt}
                onChange={(e) => setDeadlineAt(e.target.value)}
              />
            </label>
          </div>
          {lines.map((line, i) => (
            <div className="panel sd-card" key={i}>
              <div className="row">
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
              <label>
                Preparer decision rationale for {line.rack || `rack ${i + 1}`}
                <textarea
                  required
                  minLength={1}
                  maxLength={4000}
                  value={line.rationale}
                  onChange={(e) =>
                    setLines(
                      lines.map((v, j) =>
                        j === i ? { ...v, rationale: e.target.value } : v,
                      ),
                    )
                  }
                />
              </label>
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
        <form className="panel sd-card" onSubmit={saveEvidence}>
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
              ["available_on", "Reported available to lender on"],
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
          <small>
            Enter the claimed availability date. The application does not authenticate when the lender received this source.
          </small>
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
            <section className="panel sd-card">
              <h3>Second-officer replay handoff</h3>
              <p>
                Give this review-specific link to another authorized officer
                through an institution-approved channel. They must sign in as a
                different officer; the frozen packet omits the original call.
              </p>
              <label>
                Independent reviewer link
                <input
                  aria-label="Independent reviewer link"
                  readOnly
                  value={handoffHref}
                />
              </label>
              <button
                type="button"
                className="button secondary"
                onClick={() => {
                  setHandoffNotice("");
                  void navigator.clipboard.writeText(handoffHref)
                    .then(() => setHandoffNotice("Reviewer link copied."))
                    .catch(() => setHandoffNotice("Copy failed. Select and copy the link above."));
                }}
              >
                Copy reviewer link
              </button>
              {handoffNotice && <p role="status">{handoffNotice}</p>}
            </section>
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
            <section className="panel sd-card">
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
                        {r.preparer_rationale && (
                          <p>
                            <strong>Preparer rationale:</strong>{" "}
                            {r.preparer_rationale}
                          </p>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
            {row && (
              <section className="panel sd-card">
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
