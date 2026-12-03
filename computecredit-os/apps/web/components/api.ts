export const origin =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export function custodianHeaders(credential?: string): Record<string, string> {
  if (!credential) return {};
  return credential.split(".").length === 3
    ? { "X-Custodian-Assertion": credential }
    : { Authorization: "Bearer " + credential };
}
export async function apiResponse(path: string, body?: unknown, token?: string) {
  const form = body instanceof FormData;
  const res = await fetch(origin + "/api/v1" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      ...(sessionStorage.getItem("credit.workspace")
        ? {
            "X-Workspace-Assertion": sessionStorage.getItem("credit.workspace")!,
          }
        : {}),
      ...(!form && body !== undefined
        ? { "Content-Type": "application/json" }
        : {}),
      ...custodianHeaders(token),
    },
    body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) {
    const e = await res.json().catch(() => ({}));
    throw new Error(
      typeof e.detail === "string"
        ? e.detail
        : "Request failed (" + res.status + ")",
    );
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
