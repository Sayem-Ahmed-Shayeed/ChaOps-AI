// One place for every call to the backend (PLAN.md section 7).
// The demo identity travels in two headers: X-Actor and X-Role.

export type Role = "sre" | "platform_engineer" | "service_owner" | "manager" | "auto_agent";

/** Error body of every failed call: PLAN.md section 7.2. */
export interface ApiErrorBody {
  error: string;
  message: string;
  detail: string;
}

export class ApiError extends Error {
  status: number;
  body: ApiErrorBody;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.status = status;
    this.body = body;
  }
}

const identity: { actor: string; role: Role } = { actor: "demo.sre", role: "sre" };

export function getIdentity(): { actor: string; role: Role } {
  return { ...identity };
}

export function setIdentity(actor: string, role: Role): void {
  identity.actor = actor;
  identity.role = role;
}

interface Options {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
}

export async function api<T>(path: string, opts: Options = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: opts.method ?? "GET",
    headers: {
      "Content-Type": "application/json",
      "X-Actor": identity.actor,
      "X-Role": identity.role,
      ...opts.headers,
    },
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
  });
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const fallback: ApiErrorBody = { error: "UNKNOWN", message: res.statusText || "Request failed", detail: text };
    throw new ApiError(res.status, (data as ApiErrorBody | null) ?? fallback);
  }
  return data as T;
}
