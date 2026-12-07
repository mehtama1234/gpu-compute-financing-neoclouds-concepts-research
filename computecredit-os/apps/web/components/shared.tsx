"use client";
import { useEffect, useState } from "react";
import {
  ResponsiveContainer,
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts";
import {
  ApiRequestError,
  clearPendingIdempotencyKey,
  IdempotencyStatus,
  readIdempotencyStatus,
} from "./api";
export function Chart({
  rows,
  keys,
  x,
}: {
  rows: Record<string, unknown>[];
  keys: string[];
  x: string;
}) {
  const [mounted, set] = useState(false);
  useEffect(() => set(true), []);
  return (
    <div className="chart">
      {mounted && (
        <ResponsiveContainer width="100%" height="100%" minWidth={1}>
          <ComposedChart
            data={rows}
            margin={{ left: 10, right: 14, top: 12, bottom: 4 }}
          >
            <CartesianGrid stroke="var(--line)" strokeDasharray="3 5" />
            <XAxis dataKey={x} stroke="var(--muted)" fontSize={11} />
            <YAxis
              stroke="var(--muted)"
              fontSize={11}
              tickFormatter={(v) =>
                Intl.NumberFormat("en", { notation: "compact" }).format(v)
              }
            />
            <Tooltip
              contentStyle={{
                background: "var(--paper)",
                border: "1px solid var(--line-strong)",
              }}
            />
            <Legend />
            {keys.includes("conservative") && (
              <Area
                dataKey={(row) =>
                  row.conservative == null
                    ? null
                    : [row.conservative, row.dangerous]
                }
                name="Residual range"
                fill="var(--primary)"
                fillOpacity={0.11}
                stroke="none"
                legendType="none"
                isAnimationActive={false}
              />
            )}
            {keys.map((k, i) => (
              <Line
                key={k}
                dataKey={k}
                stroke={
                  ["var(--mark-1)", "var(--mark-2)", "var(--mark-3)", "var(--rust)", "var(--hold)"][i]
                }
                strokeWidth={2}
                dot={false}
              />
            ))}
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
export function Metric({ name, value }: { name: string; value: string }) {
  return (
    <div className="metric sd-keyfig sd-keyfig--sm">
      <span className="sd-keyfig__head">{name}</span>
      <strong className="sd-keyfig__value">{value}</strong>
    </div>
  );
}
export function Pill({ value }: { value: string }) {
  return <span className={"sd-badge sd-badge--status pill " + value}>{value}</span>;
}
export function useError() {
  const [error, set] = useState("");
  const [retryPath, setRetryPath] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>) {
    set("");
    setRetryPath(null);
    try {
      await fn();
    } catch (e) {
      set(e instanceof Error ? e.message : String(e));
      setRetryPath(e instanceof ApiRequestError ? e.retryPath : null);
    }
  }
  async function allowNewAttempt() {
    if (retryPath) await clearPendingIdempotencyKey(retryPath);
    setRetryPath(null);
    set("");
  }
  return { run, error, retryPath, allowNewAttempt };
}

export function WorkspaceSignIn({ visible }: { visible: boolean }) {
  if (!visible) return null;
  return (
    <form
      className="panel sd-card workspace-sign-in"
      onSubmit={(event) => {
        event.preventDefault();
        const assertion = new FormData(event.currentTarget).get("assertion");
        sessionStorage.setItem("credit.workspace", String(assertion));
        location.reload();
      }}
    >
      <label>
        Identity gateway assertion{" "}
        <input type="password" name="assertion" required autoComplete="off" />
      </label>{" "}
      <button className="button primary">Sign in</button>
    </form>
  );
}

export function RequestError({
  error,
  retryPath,
  allowNewAttempt,
}: {
  error: string;
  retryPath: string | null;
  allowNewAttempt: () => Promise<void>;
}) {
  const [status, setStatus] = useState<IdempotencyStatus | null>(null);
  const [statusError, setStatusError] = useState("");
  const [checkingStatus, setCheckingStatus] = useState(false);
  useEffect(() => {
    setStatus(null);
    setStatusError("");
  }, [retryPath]);

  async function checkStatus() {
    if (!retryPath) return;
    setCheckingStatus(true);
    setStatusError("");
    try {
      setStatus(await readIdempotencyStatus(retryPath));
    } catch (e) {
      setStatus(null);
      setStatusError(e instanceof Error ? e.message : String(e));
    } finally {
      setCheckingStatus(false);
    }
  }

  function resourceHref(
    resourceType: string,
    resourceId: string,
    links: IdempotencyStatus["resource_links"],
  ) {
    const id = encodeURIComponent(resourceId);
    if (resourceType === "deal") return `/deals/${id}`;
    if (resourceType === "recovery_case") return `/recovery/${id}`;
    if (resourceType === "abs_pool") return `/portfolio/abs-pools/${id}`;
    if (resourceType.startsWith("oracle_")) return "/oracle";

    // Child resource links are recorded beside their parent in the same
    // business transaction. Let operators follow the child ID to that
    // authorized workbench when the child has no dedicated detail route.
    const parentType = resourceType.startsWith("recovery_")
      ? "recovery_case"
      : resourceType.startsWith("abs_")
        ? "abs_pool"
        : "deal";
    const parent = links.find((link) => link.resource_type === parentType);
    if (parent) {
      const parentId = encodeURIComponent(parent.resource_id);
      if (parentType === "recovery_case") return `/recovery/${parentId}`;
      if (parentType === "abs_pool") return `/portfolio/abs-pools/${parentId}`;
      return `/deals/${parentId}`;
    }
    return null;
  }

  if (!error) return null;
  return (
    <>
      <div className="error" role="alert">
        <p>{error}</p>
        {retryPath && (
          <div>
            <p>
              The same write is blocked from running again. Check whether it
              committed before continuing.
            </p>
            <button
              type="button"
              onClick={() => void checkStatus()}
              disabled={checkingStatus}
            >
              {checkingStatus ? "Checking recorded status…" : "Check recorded status"}
            </button>
            {statusError && <p role="status">{statusError}</p>}
            {status && (
              <div role="status">
                <p>
                  Request {status.request_id} · {status.resource} · {status.outcome_state}
                  {status.response_status === null
                    ? " · HTTP result not recorded"
                    : ` · HTTP ${status.response_status}`}
                </p>
                {status.resource_links.length > 0 ? (
                  <ul>
                    {status.resource_links.map((link) => (
                      <li key={`${link.resource_type}:${link.resource_id}:${link.action}`}>
                        {resourceHref(link.resource_type, link.resource_id, status.resource_links) ? (
                          <a href={resourceHref(link.resource_type, link.resource_id, status.resource_links)!}>
                            {link.resource_type} {link.resource_id}
                            {link.resource_type !== "deal" && link.resource_type !== "recovery_case" && link.resource_type !== "abs_pool" ? " · inspect related record" : ""}
                          </a>
                        ) : (
                          <>{link.resource_type} {link.resource_id}</>
                        )}{" "}
                        · {link.action}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p>No business resource link was recorded for this request.</p>
                )}
                <p>{status.business_result}</p>
              </div>
            )}
            <button type="button" onClick={() => void allowNewAttempt()}>
              I confirmed it did not commit; allow a new attempt
            </button>
          </div>
        )}
      </div>
      <WorkspaceSignIn visible={error === "Workspace access required"} />
    </>
  );
}
