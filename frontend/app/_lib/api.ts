/**
 * Browser-side API client. The browser only talks to the frontend origin; next.config.ts rewrites
 * `/api/*` to the backend, so cookies work without CORS.
 *
 * - Sends the readable `csrf_token` cookie as `X-CSRF-Token` on unsafe methods.
 * - Adds an `Idempotency-Key` when asked (chat messages, photo upload). Retry with the same key.
 * - On a 401 (non-auth paths, only if a session cookie exists) it refreshes the 15-minute access token once and retries.
 * - Errors are thrown as ApiError carrying the backend's Korean message.
 */

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: { field?: string | null; message: string }[] = [],
  ) {
    super(message);
  }
}

type Options = {
  json?: unknown;
  form?: FormData;
  query?: Record<string, string | number | undefined | null>;
  idempotencyKey?: string;
  signal?: AbortSignal;
};

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|; )csrf_token=([^;]*)/);
  return m ? decodeURIComponent(m[1]) : "";
}

export const newKey = () => crypto.randomUUID();

let refreshing: Promise<boolean> | null = null;

function refreshOnce(): Promise<boolean> {
  refreshing ??= fetch("/api/v1/auth/refresh", { method: "POST", headers: { "X-CSRF-Token": csrfToken() } })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

async function toError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string; details?: { field?: string; message: string }[] } };
    const e = body.error;
    return new ApiError(res.status, e?.code ?? "error", e?.message ?? "요청을 처리하지 못했어요.", e?.details ?? []);
  } catch {
    return new ApiError(res.status, "error", "서버와 연결하지 못했어요. 잠시 후 다시 시도해 주세요.");
  }
}

async function send(method: string, path: string, opt: Options, retried: boolean): Promise<Response> {
  const url = new URL(`/api/v1${path}`, window.location.origin);
  for (const [k, v] of Object.entries(opt.query ?? {})) if (v !== undefined && v !== null) url.searchParams.set(k, String(v));
  const headers: Record<string, string> = {};
  if (UNSAFE.has(method)) headers["X-CSRF-Token"] = csrfToken();
  if (opt.idempotencyKey) headers["Idempotency-Key"] = opt.idempotencyKey;
  let body: BodyInit | undefined;
  if (opt.form) body = opt.form;
  else if (opt.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opt.json);
  }
  let res: Response;
  try {
    res = await fetch(url, { method, headers, body, signal: opt.signal });
  } catch (error) {
    if (opt.signal?.aborted) throw error;
    throw new ApiError(0, "network", "서버와 연결하지 못했어요. 잠시 후 다시 시도해 주세요.");
  }
  if (res.status === 401 && !retried && !path.startsWith("/auth/") && csrfToken()) {
    // The access cookie disappears when it expires, so a plain "unauthorized" also means "try refreshing".
    if (await refreshOnce()) return send(method, path, opt, true);
  }
  return res;
}

export async function api<T>(method: string, path: string, opt: Options = {}): Promise<T> {
  const res = await send(method, path, opt, false);
  if (!res.ok) throw await toError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const get = <T>(path: string, query?: Options["query"]) => api<T>("GET", path, { query });
export const post = <T>(path: string, json?: unknown, idempotencyKey?: string) => api<T>("POST", path, { json, idempotencyKey });
export const patch = <T>(path: string, json: unknown) => api<T>("PATCH", path, { json });
export const put = <T>(path: string, json?: unknown) => api<T>("PUT", path, { json });
export const del = <T = void>(path: string) => api<T>("DELETE", path);
