/**
 * Pipeline API helper for the Next.js workspace.
 * Mirrors the legacy dashboard convention: a stable per-browser `user_id`
 * (localStorage `apexcart_user_id`) is sent on every call so the FastAPI
 * `PipelineSessionManager` resolves the same isolated session for
 * start / status / logs (SSE) / approve / results.
 */

const UID_KEY = "apexcart_user_id";

export function getUserId(): string {
  if (typeof window === "undefined") return "default_user";
  let uid = window.localStorage.getItem(UID_KEY);
  if (!uid) {
    uid = "usr_" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
    window.localStorage.setItem(UID_KEY, uid);
  }
  return uid;
}

/** Append `user_id` to a URL's query string. */
export function withUid(url: string): string {
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}user_id=${encodeURIComponent(getUserId())}`;
}

/** fetch() with user_id query + cookies. JSON bodies also get user_id injected. */
export function apiFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const next: RequestInit = { credentials: "include", ...init };
  if (typeof next.body === "string" && (next.method || "GET").toUpperCase() !== "GET") {
    try {
      const parsed = JSON.parse(next.body);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed) && !parsed.user_id) {
        parsed.user_id = getUserId();
        next.body = JSON.stringify(parsed);
      }
    } catch {
      /* non-JSON body: leave untouched */
    }
  }
  return fetch(withUid(url), next);
}

export async function apiJson<T = any>(url: string, init: RequestInit = {}): Promise<T> {
  const res = await apiFetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const j = await res.json();
      detail = j?.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json();
}

export async function uploadFile(url: string, file: File): Promise<{ url: string; [k: string]: any }> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(url, { method: "POST", body: fd, credentials: "include" });
  if (!res.ok) {
    const j = await res.json().catch(() => ({}));
    throw new Error(j?.detail || `Upload failed (${res.status})`);
  }
  return res.json();
}

export const postApprove = (body: Record<string, any>) =>
  apiJson("/api/pipeline/approve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
