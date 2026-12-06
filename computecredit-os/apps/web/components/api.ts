export const origin =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export function custodianHeaders(credential?: string): Record<string, string> {
  if (!credential) return {};
  return credential.split(".").length === 3
    ? { "X-Custodian-Assertion": credential }
    : { Authorization: "Bearer " + credential };
}

const IDEMPOTENCY_STORAGE_PREFIX = "computecredit.idempotency.v1:";

async function sha256(value: Uint8Array) {
  const bytes = value.buffer.slice(
    value.byteOffset,
    value.byteOffset + value.byteLength,
  ) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

async function idempotencyStorageKey(path: string) {
  return IDEMPOTENCY_STORAGE_PREFIX + (await sha256(new TextEncoder().encode(path)));
}

export async function idempotencyHeaders(path: string) {
  const storageKey = await idempotencyStorageKey(path);
  let key = localStorage.getItem(storageKey);
  if (!key) {
    key = crypto.randomUUID();
    localStorage.setItem(storageKey, key);
  }
  return { "Idempotency-Key": key };
}

export async function completeIdempotentRequest(
  path: string,
  response: Response,
) {
  // Keep the same key after a conflict, server error, or lost/indeterminate
  // result. A user action can clear it only after checking the original state.
  if (response.status >= 500 || response.status === 409) return;
  localStorage.removeItem(await idempotencyStorageKey(path));
}

export async function clearPendingIdempotencyKey(path: string) {
  localStorage.removeItem(await idempotencyStorageKey(path));
}

export type IdempotencyStatus = {
  request_id: string;
  method: string;
  resource: string;
  attempted_at: string;
  outcome_state: "RECORDED" | "BUSINESS_LINK_COMMITTED" | "INDETERMINATE";
  response_status: number | null;
  outcome_decision: string | null;
  completed_at: string | null;
  resource_links: {
    action: string;
    resource_type: string;
    resource_id: string;
    occurred_at: string;
  }[];
  business_result: string;
};

export async function readIdempotencyStatus(path: string) {
  const key = localStorage.getItem(await idempotencyStorageKey(path));
  if (!key) throw new Error("There is no saved write key to check.");
  const assertion = sessionStorage.getItem("credit.workspace");
  const response = await fetch(origin + "/api/v1/security/idempotency-status", {
    method: "GET",
    headers: {
      "Idempotency-Key": key,
      ...(assertion ? { "X-Workspace-Assertion": assertion } : {}),
    },
    cache: "no-store",
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(
      response.status === 404
        ? "No recorded request was found for this key. Keep the key and inspect the related business record before allowing a new attempt."
        : typeof body.detail === "string"
          ? body.detail
          : "Could not retrieve the recorded write status.",
    );
  }
  return body as IdempotencyStatus;
}

export class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
    readonly retryPath: string | null,
    readonly originalRequestId?: string,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

export function retryPathForError(error: unknown) {
  return error instanceof ApiRequestError ? error.retryPath : null;
}

export async function apiResponse(
  path: string,
  body?: unknown,
  token?: string,
  method: "GET" | "POST" = body === undefined ? "GET" : "POST",
) {
  const form = body instanceof FormData;
  const idempotency = method === "POST" ? await idempotencyHeaders(path) : {};
  let res: Response;
  try {
    res = await fetch(origin + "/api/v1" + path, {
      method,
      headers: {
        ...(sessionStorage.getItem("credit.workspace")
          ? {
              "X-Workspace-Assertion": sessionStorage.getItem("credit.workspace")!,
            }
          : {}),
        ...(sessionStorage.getItem("credit.testActor")
          ? { "X-Test-Actor": sessionStorage.getItem("credit.testActor")! }
          : {}),
        ...(!form && body !== undefined
          ? { "Content-Type": "application/json" }
          : {}),
        ...custodianHeaders(token),
        ...idempotency,
      },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
      cache: "no-store",
    });
  } catch (error) {
    if (method === "POST") {
      throw new ApiRequestError(
        "The write result is unknown because the connection ended. Check whether it committed before allowing another attempt.",
        null,
        path,
      );
    }
    throw error;
  }
  if (method === "POST") await completeIdempotentRequest(path, res);
  if (!res.ok) {
    const e = await res.json().catch(() => ({}));
    const message =
      typeof e.detail === "string"
        ? e.detail
        : "Request failed (" + res.status + ")";
    if (method === "POST" && (res.status >= 500 || res.status === 409)) {
      throw new ApiRequestError(
        typeof e.original_request_id === "string"
          ? `${message} Original request ID: ${e.original_request_id}`
          : message,
        res.status,
        path,
        typeof e.original_request_id === "string"
          ? e.original_request_id
          : undefined,
      );
    }
    throw new Error(message);
  }
  return res;
}
export async function api(path: string, body?: unknown, token?: string) {
  return (await apiResponse(path, body, token)).json();
}
export type Deal = {
  id: string;
  name: string;
  principal: number;
  rate: number;
  tenor_months: number;
  case_id?: string;
  entry?: string;
  benchmark?: string;
};
export const money = (x: number) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(x);
