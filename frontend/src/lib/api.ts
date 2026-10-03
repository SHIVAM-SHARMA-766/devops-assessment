// Single place that knows how to talk to the backend. Everything goes through
// here so the CSRF header and error shape are handled once.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function csrf(): string {
  const match = document.cookie.match(/(?:^|;\s*)assessment_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf();

  const res = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (res.status === 204) return undefined as T;

  const text = await res.text();
  let payload: any = null;
  try { payload = text ? JSON.parse(text) : null; } catch { payload = text; }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    const detail = payload?.detail;
    if (typeof detail === "string") message = detail;
    else if (Array.isArray(detail) && detail.length) {
      // FastAPI validation errors: surface the field, not the raw blob.
      message = detail
        .map((d: any) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`)
        .join("; ");
    }
    throw new ApiError(res.status, message);
  }
  return payload as T;
}

export const api = {
  get: <T,>(p: string) => request<T>("GET", p),
  post: <T,>(p: string, b?: unknown) => request<T>("POST", p, b),
  put: <T,>(p: string, b?: unknown) => request<T>("PUT", p, b),
  del: <T,>(p: string) => request<T>("DELETE", p),
  raw: (p: string) => fetch(`/api/v1${p}`, { credentials: "same-origin" }),
  /** Multipart: the browser sets the boundary, so no Content-Type here. */
  rawPost: (p: string, body: FormData) =>
    fetch(`/api/v1${p}`, {
      method: "POST",
      headers: { "X-CSRF-Token": csrf() },
      credentials: "same-origin",
      body,
    }),
  /** The same, but parsed and with the error shape every other call has. */
  upload: async <T,>(p: string, body: FormData): Promise<T> => {
    const res = await api.rawPost(p, body);
    const text = await res.text();
    let payload: any = null;
    try { payload = text ? JSON.parse(text) : null; } catch { payload = text; }
    if (!res.ok) {
      throw new ApiError(res.status, typeof payload?.detail === "string"
        ? payload.detail : `Upload failed (${res.status})`);
    }
    return payload as T;
  },
};

export interface User {
  id: number; email: string; full_name: string; role: "admin" | "candidate";
  is_active: boolean; created_at: string;
  candidate_id?: string | null;
  /** Candidate sessions are scoped to the exam they signed in for. */
  exam_id?: number | null;
}
