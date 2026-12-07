"use client";
import { useEffect, useRef, useState } from "react";
import {
  api,
  apiResponse,
  Deal,
  money,
  origin,
} from "./api";
import { Chart, Metric, Pill, useError, RequestError } from "./shared";
import { CreditControls } from "./credit-controls";
import { Button } from "./ui/button";
type Signals = {
  utilization: number | null;
  breakeven: number;
  ts: string | null;
  telemetry_freshness: {
    status: string;
    observed_at: string | null;
    age_seconds: number | null;
    max_age_seconds: number | null;
  };
  telemetry_source_reference: string | null;
  telemetry_source_observation_id: string | null;
  telemetry_source_status: string;
  signals: { name: string; status: string }[];
};
type Path = {
  stages: { name: string; start: string; days: number }[];
  rfs: string;
  cutoff: string;
  daily_carry: number;
  late: boolean;
};
export function Radar({ d }: { d: Deal }) {
  const [path, setPath] = useState<Path>(),
    [live, setLive] = useState<Signals>(),
    [connected, connect] = useState(false);
  const { run, error, retryPath, allowNewAttempt } = useError();
  useEffect(() => {
    void run(async () => {
      setPath(await api("/radar/" + d.id + "/critical-path"));
      setLive(await api("/radar/" + d.id + "/alerts"));
    });
    const ws = new WebSocket(
      origin.replace(/^http/, "ws") + "/api/v1/radar/" + d.id + "/stream",
      sessionStorage.getItem("credit.workspace")
        ? [
            "computecredit",
            "credit." + sessionStorage.getItem("credit.workspace"),
          ]
        : [],
    );
    ws.onopen = () => connect(true);
    ws.onmessage = (e) => setLive(JSON.parse(e.data));
    ws.onclose = () => connect(false);
    return () => ws.close();
  }, [d.id]);
  const duration = path?.stages.reduce((t, s) => t + s.days, 0) || 1;
  const start = path?.stages[0]?.start || "";
  const cutoff =
    (Date.parse(path?.cutoff || "") - Date.parse(start)) / 86400000;
  const extent = Math.max(duration, cutoff || 0);
  return (
    <>
      {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
      <div className="metrics">
        <Metric
          name="Live utilization"
          value={live?.utilization == null ? "—" : live.utilization + "%"}
        />
        <Metric name="Breakeven" value="69.79%" />
        <div className="metric">
          <span>Utilization vs. breakeven</span>
          <div
            className="strip"
            style={{ position: "relative", marginTop: 14 }}
          >
            <i
              style={{
                width: (live?.utilization || 0) + "%",
                background:
                  (live?.utilization || 0) < 69.79 ? "var(--hold)" : "var(--primary)",
              }}
            />
            <b
              style={{
                position: "absolute",
                left: "69.79%",
                top: 0,
                height: 8,
                borderLeft: "2px solid white",
              }}
            />
          </div>
          <small className="muted">55% stress · 85% high utilization</small>
        </div>
        <Metric
          name="Daily negative carry"
          value={path?.daily_carry ? money(path.daily_carry) : "—"}
        />
      </div>
      <div className="grid">
        <div className="panel sd-card">
          <h2>Pre-RFS critical path</h2>
          {path?.stages.map((s) => {
            const offset = (Date.parse(s.start) - Date.parse(start)) / 86400000;
            return (
              <div key={s.name}>
                <div className="row between">
                  {s.name}
                  <output>{s.days} days</output>
                </div>
                <div className="strip" style={{ position: "relative" }}>
                  <i
                    style={{
                      marginLeft: (100 * offset) / extent + "%",
                      width: (100 * s.days) / extent + "%",
                    }}
                  />
                  <b
                    style={{
                      position: "absolute",
                      top: 0,
                      height: 8,
                      left: Math.min(99.5, (100 * cutoff) / extent) + "%",
                      borderLeft: "2px solid var(--rust)",
                    }}
                  />
                </div>
              </div>
            );
          })}
          <p>
            Delivery cutoff {path?.cutoff} · RFS {path?.rfs}
          </p>
          {path?.rfs && <Pill value={path.late ? "BLOCKER" : "PASS"} />}
        </div>
        <div className="panel sd-card">
          <div className="row between">
            <h2>Early-warning signals</h2>
            <span>{connected ? "Streaming" : "Connecting"}</span>
          </div>
          {live?.telemetry_freshness && (
            <p role="status">
              Telemetry freshness: {live.telemetry_freshness.status} · source claim {live.telemetry_source_status}
              {live.telemetry_source_reference
                ? ` · ${live.telemetry_source_reference}`
                : ""}
              {live.telemetry_source_observation_id
                ? ` · source event ${live.telemetry_source_observation_id}`
                : ""}
              {live.telemetry_freshness.observed_at
                ? ` · observed ${live.telemetry_freshness.observed_at}`
                : " · source observation time missing"}
              . Timestamp freshness does not authenticate the source or reading.
            </p>
          )}
          {live?.signals.map((s) => (
            <div className="row between" key={s.name}>
              {s.name}
              <Pill value={s.status} />
            </div>
          ))}
        </div>
      </div>
      <CreditControls d={d} />
    </>
  );
}
type Case = {
  case_id: string;
  deal_id: string;
  deadline: string;
  trigger: string;
  source_status?: "SYNTHETIC_SIMULATION" | "UNVERIFIED_LEGACY_SOURCE";
  step: number;
  steps: string[];
  approvals: string[];
  serials: { serial: string; ucc_serial: string }[];
  packet?: unknown;
  statement_exception?: {
    reference: string;
    source_sha256: string;
    affected_cents: number;
    officer: string;
    rationale: string;
    evidence: string;
  };
  collateral_at_escalation?: { serial: string }[];
  disposition?: {
    reference: string;
    synthetic?: boolean;
    command: {
      proceeds_cents: number;
      evidence: string;
      rationale: string;
      serials: string[];
    };
    facility_before: {
      available_cents: number;
      total_outstanding_cents: number;
    };
    facility_after: {
      available_cents: number;
      total_outstanding_cents: number;
    };
    recorded_at: string;
  };
  proceeds_receipt_reviews?: {
    status: string;
    receipt_reference: string;
    amount_cents: number;
    source_identity: string;
    source_authority: string;
    evidence_sha256: string;
    settled_at: string;
    recorded_by: string;
    verified_by: string;
    verified_at: string;
    review_version?: number;
    workspace_id?: string;
    reviewer_role?: string;
    review_attestation?: {
      signer_role?: string;
      key_id?: string;
    };
  }[];
};
export function Recovery({ id }: { id: string }) {
  const [c, set] = useState<Case>(),
    [now, tick] = useState(Date.now()),
    [token, auth] = useState(""),
    [evidence, proof] = useState(""),
    [buyer, buy] = useState(""),
    [destination, dest] = useState(""),
    [endUse, use] = useState(""),
    [clear, review] = useState(false),
    [floor, cover] = useState(0),
    [proceeds, net] = useState(0);
  const [dispositionReference, setDispositionReference] = useState("");
  const [dispositionRationale, setDispositionRationale] = useState("");
  const [receiptReference, setReceiptReference] = useState("");
  const [receiptSourceIdentity, setReceiptSourceIdentity] = useState("");
  const [receiptSourceAuthority, setReceiptSourceAuthority] = useState("");
  const [receiptEvidenceHash, setReceiptEvidenceHash] = useState("");
  const [receiptSettledAt, setReceiptSettledAt] = useState("");
  const [syntheticDisposition, setSyntheticDisposition] = useState(true);
  const modal = useRef<HTMLDialogElement>(null);
  const [vaultId, setVaultId] = useState("");
  const [revealed, setRevealed] = useState("");
  const { run, error, retryPath, allowNewAttempt } = useError();
  const base = "/recovery/" + id;
  const refresh = async () => set(await api(base));
  useEffect(() => {
    void run(refresh);
    const t = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(t);
  }, [id]);
  const seconds = Math.max(
    0,
    Math.floor((Date.parse(c?.deadline || "") - now) / 1000),
  );
  const action = (name: string, body: unknown) =>
    run(async () => {
      try {
        await api(base + "/" + name, body, token);
        await refresh();
        modal.current?.close();
      } finally {
        if (token.split(".").length === 3) auth("");
      }
    });
  return (
    <>
      {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
      {c && (
        <>
          <p className="muted" role="status">
            {c.source_status === "SYNTHETIC_SIMULATION"
              ? "SYNTHETIC SCENARIO · This recovery case was generated from simulated covenant inputs; no actual recovery or proceeds are established."
              : "SOURCE STATUS UNVERIFIED · This case has no recorded source classification."}
          </p>
          <div className="metrics">
            <Metric
              name="72-hour SLA remaining"
              value={[
                Math.floor(seconds / 3600),
                Math.floor((seconds % 3600) / 60),
                seconds % 60,
              ]
                .map((x) => String(x).padStart(2, "0"))
                .join(":")}
            />
            <Metric name="Workflow" value={c.trigger.replaceAll("_", " ")} />
            <Metric
              name="Custody approvals"
              value={String(c.approvals.length) + " / 2"}
            />
          </div>
          <div className="grid">
            <section className="panel sd-card">
              {c.statement_exception && (
                <div>
                  <h2>Originating statement exception</h2>
                  <p>
                    {c.statement_exception.reference} ·{" "}
                    {(
                      c.statement_exception.affected_cents / 100
                    ).toLocaleString("en-US", {
                      style: "currency",
                      currency: "USD",
                    })}{" "}
                    affected
                  </p>
                  <p>
                    {c.statement_exception.rationale} ·{" "}
                    {c.statement_exception.evidence}
                  </p>
                  <small>
                    Statement SHA-256 {c.statement_exception.source_sha256}
                  </small>
                  <p>
                    Facility serials at escalation:{" "}
                    {c.collateral_at_escalation
                      ?.map((a) => a.serial)
                      .join(", ") || "None recorded"}
                  </p>
                </div>
              )}
              {c.disposition ? (
                <div aria-label="Recorded recovery disposition">
                  <h2>Recorded recovery disposition</h2>
                  <p>
                    {c.disposition.synthetic === true
                      ? "SYNTHETIC SCENARIO · "
                      : c.disposition.synthetic === false
                        ? "REPORTED · SOURCE NOT VERIFIED · "
                        : "CLASSIFICATION UNKNOWN · "}
                    {c.disposition.reference} ·{" "}
                    {money(c.disposition.command.proceeds_cents / 100)} proceeds
                    · {c.disposition.recorded_at}
                  </p>
                  <p>{c.disposition.command.rationale}</p>
                  <p>
                    Facility availability{" "}
                    {money(c.disposition.facility_before.available_cents / 100)}{" "}
                    →{" "}
                    {money(c.disposition.facility_after.available_cents / 100)}{" "}
                    · outstanding{" "}
                    {money(
                      c.disposition.facility_before.total_outstanding_cents /
                        100,
                    )}{" "}
                    →{" "}
                    {money(
                      c.disposition.facility_after.total_outstanding_cents /
                        100,
                    )}
                  </p>
                  <p>Serials: {c.disposition.command.serials.join(", ")}</p>
                  {(c.proceeds_receipt_reviews || []).map((receipt) => (
                    <div key={receipt.receipt_reference}>
                      <p>
                        SECOND-PERSON RECEIPT REVIEW RECORDED · {receipt.receipt_reference} · {money(receipt.amount_cents / 100)} · reviewer {receipt.verified_by} · {receipt.verified_at}
                      </p>
                      <p role="status">
                        {receipt.review_version === 2
                          ? "SIGNED REVIEW CLAIM · OFFLINE TRUST VERIFICATION REQUIRED"
                          : "LEGACY UNSIGNED REVIEW CLAIM"}
                        {receipt.review_attestation?.signer_role &&
                          ` · platform key role ${receipt.review_attestation.signer_role}`}
                        {receipt.review_attestation?.key_id &&
                          ` · key ${receipt.review_attestation.key_id}`}
                      </p>
                      <p>
                        {receipt.source_identity} · {receipt.source_authority} · settled {receipt.settled_at}
                      </p>
                      <small>
                        Receipt SHA-256 <code>{receipt.evidence_sha256}</code>. An offline verifier and separately trusted signing bundle are required to validate a signed claim. Neither signature nor digest authenticates or stores the underlying bank evidence or proves settlement.
                      </small>
                    </div>
                  ))}
                  {c.disposition.synthetic === false &&
                    !(c.proceeds_receipt_reviews || []).length && (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          void action("verify-proceeds-receipt", {
                            receipt_reference: receiptReference,
                            amount_cents: c.disposition!.command.proceeds_cents,
                            source_identity: receiptSourceIdentity,
                            source_authority: receiptSourceAuthority,
                            evidence_sha256: receiptEvidenceHash,
                            settled_at: new Date(receiptSettledAt).toISOString(),
                          });
                        }}
                      >
                        <h3>Review recovery proceeds receipt</h3>
                        <p>
                          A custodian other than the disposition officer must inspect the source artifact outside this application. This records that review and its identifiers; it does not authenticate or retain the artifact.
                        </p>
                        <label>
                          Receipt reference{" "}
                          <input required maxLength={160} value={receiptReference} onChange={(e) => setReceiptReference(e.target.value)} />
                        </label>
                        <label>
                          Settlement source identity{" "}
                          <input required maxLength={200} value={receiptSourceIdentity} onChange={(e) => setReceiptSourceIdentity(e.target.value)} />
                        </label>
                        <label>
                          Settlement source authority{" "}
                          <input required maxLength={200} value={receiptSourceAuthority} onChange={(e) => setReceiptSourceAuthority(e.target.value)} />
                        </label>
                        <label>
                          Receipt artifact SHA-256{" "}
                          <input required pattern="[0-9a-f]{64}" value={receiptEvidenceHash} onChange={(e) => setReceiptEvidenceHash(e.target.value)} />
                        </label>
                        <label>
                          Settled at{" "}
                          <input required type="datetime-local" value={receiptSettledAt} onChange={(e) => setReceiptSettledAt(e.target.value)} />
                        </label>
                        <Button>Record independent receipt review</Button>
                      </form>
                    )}
                </div>
              ) : (
                c.step >= c.steps.length && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      void action("disposition", {
                        expected_step: c.step,
                        reference: dispositionReference,
                        serials: c.serials.map((a) => a.serial),
                        proceeds_cents: Math.round(proceeds * 100),
                        evidence,
                        rationale: dispositionRationale,
                        synthetic: syntheticDisposition,
                      });
                    }}
                  >
                    <h2>Record recovery disposition</h2>
                    <p>
                      Two custodian approvals are required. This records
                      reported proceeds against every reconciled serial.
                      Synthetic is selected by default. Uncheck it only for an
                      authorized real record; proceeds stay reported-unverified
                      until a different custodian reviews the receipt.
                    </p>
                    <label>
                      <input
                        type="checkbox"
                        checked={syntheticDisposition}
                        onChange={(e) => setSyntheticDisposition(e.target.checked)}
                      />{" "}
                      Synthetic scenario (default)
                    </label>
                    <label>
                      Disposition reference{" "}
                      <input
                        required
                        value={dispositionReference}
                        onChange={(e) =>
                          setDispositionReference(e.target.value)
                        }
                      />
                    </label>
                    <label>
                      Proceeds USD{" "}
                      <input
                        required
                        type="number"
                        min="0.01"
                        step="0.01"
                        value={proceeds}
                        onChange={(e) => net(Number(e.target.value))}
                      />
                    </label>
                    <label>
                      Disposition rationale{" "}
                      <textarea
                        required
                        value={dispositionRationale}
                        onChange={(e) =>
                          setDispositionRationale(e.target.value)
                        }
                      />
                    </label>
                    <Button>Record recovery disposition</Button>
                  </form>
                )
              )}
              <h2>Recovery checklist</h2>
              {c.steps.map((s, i) => (
                <div className="row between" key={s}>
                  {s}
                  <Pill
                    value={
                      i < c.step ? "PASS" : i === c.step ? "CURRENT" : "PENDING"
                    }
                  />
                </div>
              ))}
              <label>
                Custodian credential or gateway assertion{" "}
                <input
                  autoComplete="off"
                  type="password"
                  value={token}
                  onChange={(e) => auth(e.target.value)}
                />
              </label>
              <p>
                Production assertions are single-use. Paste a fresh assertion
                for each privileged action.
              </p>
              <div className="row">
                <label>
                  Evidence reference{" "}
                  <input
                    value={evidence}
                    onChange={(e) => proof(e.target.value)}
                  />
                </label>
              </div>
              <div className="actions">
                <Button
                  disabled={c.step >= 4}
                  onClick={() =>
                    void action("advance-step", {
                      expected_step: c.step,
                      evidence,
                      floor,
                      proceeds,
                      screening: buyer
                        ? {
                            buyer,
                            destination,
                            end_use: endUse,
                            evidence_reference: evidence,
                            restricted_party_match: false,
                            unresolved_red_flags: !clear,
                            authorization_verified: clear,
                          }
                        : null,
                    })
                  }
                >
                  Advance step
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => modal.current?.showModal()}
                >
                  Escrow approval
                </Button>
              </div>
              <dialog
                ref={modal}
                onClose={() => {
                  setRevealed("");
                  auth("");
                }}
              >
                <h2>Dual-custody escrow</h2>
                <p>
                  Each custodian must use their own identity. Production uses a
                  single-use gateway assertion.
                </p>
                <label>
                  Operator vault ID{" "}
                  <input
                    value={vaultId}
                    onChange={(e) => setVaultId(e.target.value)}
                  />
                </label>
                <Button
                  variant="secondary"
                  disabled={c.approvals.length < 2 || !vaultId || !token}
                  onClick={() =>
                    void run(async () => {
                      const releasePath =
                        base + "/release/" + encodeURIComponent(vaultId);
                      const response = await apiResponse(
                        releasePath,
                        undefined,
                        token,
                        "POST",
                      );
                      if (!response.ok)
                        throw Error((await response.json()).detail);
                      setRevealed(await response.text());
                      if (token.split(".").length === 3) auth("");
                    })
                  }
                >
                  Release to designated operator
                </Button>
                {revealed && (
                  <div>
                    <label>
                      Released credential{" "}
                      <input
                        type="password"
                        value={revealed}
                        readOnly
                        autoComplete="off"
                      />
                    </label>
                    <p>Closing this dialog clears the credential.</p>
                  </div>
                )}
                <div className="row">
                  <Button onClick={() => void action("approve-escrow", {})}>
                    Record approval
                  </Button>
                  <button onClick={() => modal.current?.close()}>Close</button>
                </div>
              </dialog>
            </section>
            <section className="panel sd-card">
              <h2>UCC-1 serial reconciliation</h2>
              <table>
                <thead>
                  <tr>
                    <th>Asset serial</th>
                    <th>Filed serial</th>
                    <th>Match</th>
                  </tr>
                </thead>
                <tbody>
                  {c.serials.map((a) => (
                    <tr key={a.serial}>
                      <td>{a.serial}</td>
                      <td>{a.ucc_serial}</td>
                      <td>
                        <Pill
                          value={a.serial === a.ucc_serial ? "PASS" : "BLOCKER"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <h3>Buyer screening & RVI claim</h3>
              <div className="row">
                {[
                  ["Buyer", buyer, buy],
                  ["Destination", destination, dest],
                  ["End use", endUse, use],
                ].map(([name, v, fn]) => (
                  <label key={String(name)}>
                    {String(name)}{" "}
                    <input
                      value={String(v)}
                      onChange={(e) =>
                        (fn as (s: string) => void)(e.target.value)
                      }
                    />
                  </label>
                ))}
              </div>
              <label>
                <input
                  type="checkbox"
                  checked={clear}
                  onChange={(e) => review(e.target.checked)}
                />{" "}
                Reviewed authorization, party screening and end use
              </label>
              <div className="row">
                <label>
                  RVI floor{" "}
                  <input
                    type="number"
                    min="0"
                    value={floor}
                    onChange={(e) => cover(+e.target.value)}
                  />
                </label>
                <label>
                  Net proceeds{" "}
                  <input
                    type="number"
                    min="0"
                    value={proceeds}
                    onChange={(e) => net(+e.target.value)}
                  />
                </label>
              </div>
              <p>Claim shortfall · {money(Math.max(0, floor - proceeds))}</p>
              {!!c.packet && <pre>{JSON.stringify(c.packet, null, 2)}</pre>}
            </section>
          </div>
        </>
      )}
    </>
  );
}
type Tick = {
  day: string;
  value: number;
  max_share_pct: number;
  participants: number;
  synthetic?: boolean;
  source_observation_ids?: string[];
  permission_status?:
    | "NOT_APPLICABLE_SYNTHETIC"
    | "REVIEWED_PERMISSION_CLAIM"
    | "UNVERIFIED_LEGACY_PERMISSION";
  credit_decision_use_status?:
    | "NOT_APPLICABLE_SYNTHETIC"
    | "DECLARED_FOR_ALL_SOURCES"
    | "NOT_ESTABLISHED_LEGACY_PERMISSION";
  anonymize_use_status?:
    | "NOT_APPLICABLE_SYNTHETIC"
    | "DECLARED_FOR_ALL_SOURCES"
    | "NOT_ESTABLISHED_LEGACY_PERMISSION";
  permission_attestation_status?:
    | "NOT_APPLICABLE_SYNTHETIC"
    | "VERIFIED_FOR_ALL_SOURCES"
    | "NOT_ESTABLISHED_LEGACY_PERMISSION";
};
function oracleDataStatus(ticks: Tick[], source: "rental" | "recovery") {
  if (!ticks.length) return "NO PRINTS";
  if (ticks.some((tick) => typeof tick.synthetic !== "boolean"))
    return "UNCLASSIFIED LEGACY DATA";
  const labels = new Set(ticks.map((tick) => tick.synthetic));
  if (labels.size > 1) return "MIXED DATA · REVIEW SOURCES";
  if (labels.has(true)) return "SYNTHETIC SCENARIO";
  if (ticks.every((tick) => !!tick.source_observation_ids?.length)) {
    if (
      ticks.every(
        (tick) =>
          tick.permission_status === "REVIEWED_PERMISSION_CLAIM" &&
          tick.credit_decision_use_status === "DECLARED_FOR_ALL_SOURCES" &&
          tick.anonymize_use_status === "DECLARED_FOR_ALL_SOURCES" &&
          tick.permission_attestation_status === "VERIFIED_FOR_ALL_SOURCES",
      )
    )
      return `OBSERVED ${source.toUpperCase()} · PERMISSION RIGHTS SIGNATURE VERIFIED`;
    if (ticks.every((tick) => tick.permission_status === "REVIEWED_PERMISSION_CLAIM"))
      return `OBSERVED ${source.toUpperCase()} · CREDIT DECISION RIGHT NOT ESTABLISHED`;
    return `OBSERVED ${source.toUpperCase()} · PERMISSION UNVERIFIED`;
  }
  return "UNVERIFIED OBSERVED DATA";
}
export function Oracle({ d }: { d: Deal }) {
  const [rental, rent] = useState<Tick[]>([]),
    [resale, sell] = useState<Tick[]>([]),
    [product, select] = useState("RVI"),
    [limit, setLimit] = useState(d.principal),
    [tria, setTria] = useState(false),
    [quote, setQuote] = useState(""),
    [permissionDigest, setPermissionDigest] = useState(""),
    [permissionHistory, setPermissionHistory] = useState<any>(),
    [permissionHistoryError, setPermissionHistoryError] = useState("");
  const { run, error, retryPath, allowNewAttempt } = useError();
  useEffect(() => {
    void run(async () => {
      const [a, b] = await Promise.all(
        ["rental_dscr", "resale_ltv"].map((f) =>
          api("/oracle/indices/" + f + "/H100"),
        ),
      );
      rent(a);
      sell(b);
    });
  }, []);
  const days = Array.from(
    new Set([...rental, ...resale].map((t) => t.day)),
  ).sort();
  function normalized(ticks: Tick[], day: string) {
    const tick = ticks.find((t) => t.day === day);
    return tick && ticks[0] ? (100 * tick.value) / ticks[0].value : null;
  }
  const rows = days.map((day) => ({
    day,
    rental: normalized(rental, day),
    resale: normalized(resale, day),
  }));
  return (
    <>
      {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
      <div className="metrics">
        <Metric
          name="Rental · USD/GPU-hour"
          value={rental.at(-1)?.value.toFixed(2) || "—"}
        />
        <Metric
          name="Resale · USD/unit"
          value={resale.length ? money(resale.at(-1)!.value) : "—"}
        />
        <Metric
          name="Max participant share"
          value={(rental.at(-1)?.max_share_pct || 0) + "%"}
        />
      </div>
      <div className="grid">
        <section className="panel sd-card">
          <h2>Rental & resale divergence</h2>
          <p>H100 · first observation = 100</p>
          <p>Rental source status: {oracleDataStatus(rental, "rental")}</p>
          <p>Resale source status: {oracleDataStatus(resale, "recovery")}</p>
          {resale.some((tick) => !!tick.source_observation_ids?.length) && (
            <p>
              Rights status reflects a reviewed permission claim, reference, digest,
              and dates. The underlying legal instrument is not independently inspected.
            </p>
          )}
          <Chart rows={rows} keys={["rental", "resale"]} x="day" />
          <p>
            {rental.at(-1)?.participants || 0} rental participants · 3-day VWAP
            · first print locked
          </p>
        </section>
        <section className="panel sd-card">
          <h2>Risk-transfer submission</h2>
          <div className="row">
            <label>
              Product{" "}
              <select value={product} onChange={(e) => select(e.target.value)}>
                {["RVI", "Compute Default Protection", "All-Risk EDP"].map(
                  (x) => (
                    <option key={x}>{x}</option>
                  ),
                )}
              </select>
            </label>
          </div>
          <label>
            Coverage limit ($){" "}
            <input
              type="number"
              value={limit}
              onChange={(e) => setLimit(+e.target.value)}
            />
          </label>
          <div className="row">
            <label>
              <input
                type="checkbox"
                checked={tria}
                onChange={(e) => setTria(e.target.checked)}
              />{" "}
              TRIA included
            </label>
          </div>
          <Button
            onClick={() =>
              void run(async () =>
                setQuote(
                  JSON.stringify(
                    await api("/oracle/risk-transfer/quote", {
                      deal_id: d.id,
                      product,
                      limit,
                      insured_value: d.principal,
                      tria,
                    }),
                    null,
                    2,
                  ),
                ),
              )
            }
          >
            Build submission
          </Button>
          {quote && <pre className="scroll">{quote}</pre>}
        </section>
        <section className="panel sd-card">
          <h2>Permission history</h2>
          <p>
            Inspect the stored permission and withdrawal claims for one exact digest.
            Access requires a matching oracle-permission read grant; the report does
            not determine legal authority or effect.
          </p>
          <label>
            Permission SHA-256{" "}
            <input
              value={permissionDigest}
              maxLength={64}
              spellCheck={false}
              onChange={(event) => setPermissionDigest(event.target.value)}
              placeholder="64 lowercase hexadecimal characters"
            />
          </label>
          <Button
            onClick={() =>
              void (async () => {
                setPermissionHistoryError("");
                setPermissionHistory(undefined);
                if (!/^[0-9a-f]{64}$/.test(permissionDigest)) {
                  setPermissionHistoryError("Enter a 64-character lowercase SHA-256 digest.");
                  return;
                }
                try {
                  setPermissionHistory(
                    await api("/oracle/permission-history/" + permissionDigest),
                  );
                } catch (error) {
                  setPermissionHistoryError(
                    error instanceof Error ? error.message : String(error),
                  );
                }
              })()
            }
          >
            Inspect history
          </Button>
          {permissionHistoryError && <p role="alert">{permissionHistoryError}</p>}
          {permissionHistory && (
            <div className="stack">
              <p>
                Evaluated {permissionHistory.evaluation_date} · {permissionHistory.permission_claim_count} claim(s)
              </p>
              {permissionHistory.claims.map((claim: any) => (
                <div className="metric" key={claim.observation_id}>
                  <span>
                    {claim.permission_claim.permission_reference}
                    {claim.observation_family ? ` (${claim.observation_family})` : ""}
                  </span>
                  <strong>{claim.permission_state_as_of_evaluation}</strong>
                  <small>
                    {claim.observation_family === "rental_dscr"
                      ? `Observed ${claim.observed_on}${claim.source_reference ? ` · ${claim.source_reference}` : ""}`
                      : `Sale ${claim.sale_day}`}{" "}
                    · {claim.synthetic ? "synthetic" : "reported"} · review {claim.review_state} · withdrawal claim {claim.effective_withdrawal_claim_present ? "effective" : "none effective"}
                  </small>
                  <small>
                    Intake trust bundle: {claim.attestation_verification_at_intake?.trust_bundle_sha256 || "not verified"}
                  </small>
                </div>
              ))}
              {permissionHistory.withdrawal_claims.map((withdrawal: any) => (
                <div className="metric" key={withdrawal.claim.revocation_reference}>
                  <span>{withdrawal.claim.revocation_reference}</span>
                  <strong>{withdrawal.current_state}</strong>
                  <small>
                    Effective {withdrawal.reported_effective_on} · uses {withdrawal.claim.revoked_uses.join(", ")}
                  </small>
                  <small>
                    Withdrawal trust bundle: {withdrawal.claim.attestation_verification?.trust_bundle_sha256 || "not reported"}
                  </small>
                </div>
              ))}
              <p>Sealed print links · historical bytes rewritten: no.</p>
              {permissionHistory.sealed_prints.map((print: any) => (
                <small key={`${print.family}/${print.sku}/${print.day}`}>
                  {print.family}/{print.sku} · {print.day} · SHA-256 {print.tick_sha256}
                </small>
              ))}
            </div>
          )}
        </section>
      </div>
    </>
  );
}
