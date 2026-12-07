"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../../components/api";
import PrimaryNavigation from "../../../components/primary-navigation";
import { RequestError, useError } from "../../../components/shared";

type ResourceLink = {
  action: string;
  resource_type: string;
  resource_id: string;
  principal: string;
  occurred_at: string;
};

type AuditRecord = {
  request_id: string;
  principal: string;
  workspace_id: string;
  method: string;
  resource: string;
  decision: string;
  policy_version: string;
  attempted_at: string;
  response_status: number | null;
  socket_close_code: number | null;
  outcome_decision: string | null;
  outcome_trace: Record<string, unknown> | null;
  completed_at: string | null;
  idempotency_reserved: boolean;
  outcome_snapshot?: string;
  role?: string;
  identity_policy_sha256?: string;
  identity_groups_sha256?: string;
  resource_grants_sha256?: string;
  assertion_jti_sha256?: string;
  oidc_signing_key_id?: string;
  oidc_id_token_sha256?: string;
  resource_links: ResourceLink[];
};

type Cursor = { before: string; before_request_id: string };
type AuditPage = { records: AuditRecord[]; next_cursor: Cursor | null };
type WormAuditSegment = {
  segment_sha256: string;
  attestation: {
    key_id: string;
  };
};

function timestamp(value: string | null) {
  if (!value) return "Pending";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
}

function stateClass(value: string | null) {
  const normalized = (value || "pending").toLowerCase();
  if (normalized.includes("allow") || normalized.includes("success") || normalized === "recorded") return "audit-state audit-state-good";
  if (normalized.includes("deny") || normalized.includes("error") || normalized.includes("blocked")) return "audit-state audit-state-bad";
  return "audit-state";
}

export default function AccessAuditPage() {
  const [page, setPage] = useState<AuditPage>({ records: [], next_cursor: null });
  const [cursor, setCursor] = useState<Cursor | null>(null);
  const [history, setHistory] = useState<(Cursor | null)[]>([]);
  const [filter, setFilter] = useState("all");
  const [exporting, setExporting] = useState(false);
  const [wormNotice, setWormNotice] = useState<{ segmentSha256: string; keyId: string } | null>(null);
  const { run, error, retryPath, allowNewAttempt } = useError();
  const runRef = useRef(run);
  runRef.current = run;

  const load = useCallback(async (next: Cursor | null) => {
    const params = new URLSearchParams({ limit: "100" });
    if (next) {
      params.set("before", next.before);
      params.set("before_request_id", next.before_request_id);
    }
    const result = (await api(`/security/access-audit?${params}`)) as AuditPage;
    setPage(result);
    setCursor(next);
  }, []);

  useEffect(() => {
    void runRef.current(() => load(null));
  }, [load]);

  const visible = page.records.filter((record) =>
    filter === "all" ? true : record.decision.toLowerCase() === filter,
  );

  function goNext() {
    if (!page.next_cursor) return;
    setHistory((items) => [...items, cursor]);
    void run(() => load(page.next_cursor));
  }

  function goPrevious() {
    if (!history.length) return;
    const previous = history[history.length - 1];
    setHistory((items) => items.slice(0, -1));
    void run(() => load(previous));
  }

  async function exportWormSegment() {
    setExporting(true);
    try {
      const segment = (await api("/security/access-audit/worm-segment", {
        sequence: 1,
        limit: 100,
        ...(cursor ? { before: cursor.before, before_request_id: cursor.before_request_id } : {}),
      })) as WormAuditSegment;
      const blob = new Blob([JSON.stringify(segment, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "worm-audit-segment-1.json";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setWormNotice({
        segmentSha256: segment.segment_sha256,
        keyId: segment.attestation.key_id,
      });
    } finally {
      setExporting(false);
    }
  }

  return (
    <>
      <header>
        <Link className="brand" href="/">ComputeCredit <small>OS</small></Link>
        <Link className="welcome-text-link terminal-about-link" href="/welcome">Product overview</Link>
      </header>
      <main className="shell">
        <PrimaryNavigation current="Access audit" />
        <p className="eyebrow">Security · workspace audit trail</p>
        <div className="row between audit-heading">
          <div>
            <h1>Access audit</h1>
            <p>Review recorded access attempts, request outcomes, identity provenance, and linked resources.</p>
          </div>
          <div className="row">
            <button
              className="button secondary"
              disabled={exporting}
              onClick={() => void run(exportWormSegment)}
            >
              {exporting ? "Exporting…" : "Export signed WORM segment"}
            </button>
            <button className="button secondary" onClick={() => void run(() => load(cursor))}>Refresh</button>
          </div>
        </div>

        {error && <RequestError error={error} retryPath={retryPath} allowNewAttempt={allowNewAttempt} />}
        {wormNotice && (
          <section className="panel sd-card audit-scope" aria-live="polite">
            <span className="sd-badge sd-badge--status pill">WORM SEGMENT EXPORTED</span>
            <p>
              Downloaded <code>worm-audit-segment-1.json</code> · segment SHA-256{" "}
              <code>{wormNotice.segmentSha256}</code> · signer key{" "}
              <code>{wormNotice.keyId}</code>. Hash-chained signed export bytes only; does not establish WORM storage policy or institutional acceptance.
            </p>
          </section>
        )}
        <section className="panel sd-card audit-scope">
          <span className="sd-badge sd-badge--status pill">WORKSPACE SCOPED</span>
          <p>This read-only view is supplied by the backend access-audit export. A pending outcome can mark the current export request; it is not an access decision. Identity and policy digests are provenance references, not proof of a person’s identity or authority.</p>
        </section>

        <section className="panel sd-card audit-ledger">
          <div className="row between">
            <div>
              <h2>Request ledger</h2>
              <p>{page.records.length} records on this page · newest first</p>
            </div>
            <label>
              Decision
              <select aria-label="Filter access decisions" value={filter} onChange={(event) => setFilter(event.target.value)}>
                <option value="all">All decisions</option>
                <option value="allow">Allowed</option>
                <option value="deny">Denied</option>
              </select>
            </label>
          </div>

          {page.records.length === 0 ? (
            <p className="audit-empty" aria-live="polite">No audit records are available for this workspace, or your role cannot read the export.</p>
          ) : (
            <div className="audit-record-list">
              {visible.map((record) => (
                <details className="audit-record" key={record.request_id}>
                  <summary>
                    <span className={stateClass(record.decision)}>{record.decision}</span>
                    <span className="audit-method">{record.method}</span>
                    <span className="audit-resource">{record.resource}</span>
                    <span className="audit-principal">{record.principal}</span>
                    <time dateTime={record.attempted_at}>{timestamp(record.attempted_at)}</time>
                  </summary>
                  <div className="audit-record-body">
                    <dl className="audit-facts">
                      <div><dt>Request ID</dt><dd><code>{record.request_id}</code></dd></div>
                      <div><dt>Policy version</dt><dd>{record.policy_version}</dd></div>
                      <div><dt>Outcome</dt><dd><span className={stateClass(record.outcome_decision)}>{record.outcome_decision || record.outcome_snapshot || "Pending"}</span></dd></div>
                      <div><dt>HTTP status</dt><dd>{record.response_status ?? "Pending"}</dd></div>
                      <div><dt>Completed</dt><dd>{timestamp(record.completed_at)}</dd></div>
                      <div><dt>Role claim</dt><dd>{record.role || "Not supplied"}</dd></div>
                      <div><dt>Idempotency reservation</dt><dd>{record.idempotency_reserved ? "Present" : "None"}</dd></div>
                    </dl>
                    <h3>Identity provenance digests</h3>
                    <dl className="audit-facts audit-digests">
                      {([
                        ["Identity policy", record.identity_policy_sha256],
                        ["Identity groups", record.identity_groups_sha256],
                        ["Resource grants", record.resource_grants_sha256],
                        ["Assertion JTI", record.assertion_jti_sha256],
                        ["OIDC signing key", record.oidc_signing_key_id],
                        ["OIDC ID token", record.oidc_id_token_sha256],
                      ] as [string, string | undefined][]).filter(([, value]) => value).map(([label, value]) => (
                        <div key={label}><dt>{label}</dt><dd><code>{value}</code></dd></div>
                      ))}
                    </dl>
                    <h3>Linked resources <small>({record.resource_links.length})</small></h3>
                    {record.resource_links.length ? (
                      <ul className="audit-links">
                        {record.resource_links.map((link, index) => <li key={`${link.resource_type}:${link.resource_id}:${link.action}:${index}`}>
                          <b>{link.action}</b> · {link.resource_type} <code>{link.resource_id}</code> · {link.principal} · {timestamp(link.occurred_at)}
                        </li>)}
                      </ul>
                    ) : <p>No business resource link was recorded for this request.</p>}
                  </div>
                </details>
              ))}
              {visible.length === 0 && <p className="audit-empty">No records on this page match the selected decision.</p>}
            </div>
          )}
          <div className="row between audit-pagination">
            <button className="button secondary" disabled={!history.length} onClick={goPrevious}>Newer records</button>
            <span>{cursor ? `Page ${history.length + 1}` : "Latest page"}</span>
            <button className="button secondary" disabled={!page.next_cursor} onClick={goNext}>Older records</button>
          </div>
        </section>
      </main>
    </>
  );
}
