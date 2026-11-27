/** Thin fetch wrapper for the FastAPI backend (proxied at /api by vite.config.ts in dev).
 * Attaches the bearer token from the auth store and normalizes error handling so every page
 * can `await apiFetch(...)` without repeating try/catch/JSON boilerplate. */
import { useAuthStore } from "../store/authStore";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = useAuthStore.getState().token;
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`/api${path}`, { ...options, headers });

  if (res.status === 401) {
    useAuthStore.getState().logout();
  }

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // Response had no JSON body — fall back to statusText.
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function apiGet<T>(path: string): Promise<T> {
  return apiFetch<T>(path, { method: "GET" });
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return apiFetch<T>(path, { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined });
}

export function apiPatch<T>(path: string, body?: unknown): Promise<T> {
  return apiFetch<T>(path, { method: "PATCH", body: body !== undefined ? JSON.stringify(body) : undefined });
}

export function apiPut<T>(path: string, body?: unknown): Promise<T> {
  return apiFetch<T>(path, { method: "PUT", body: body !== undefined ? JSON.stringify(body) : undefined });
}

export function apiDelete<T>(path: string): Promise<T> {
  return apiFetch<T>(path, { method: "DELETE" });
}

export default apiFetch;

/** Uploads a file (multipart/form-data) with the signed-in person's token. Kept apart from
 * apiFetch, which always sends JSON: the browser must set the multipart Content-Type itself. */
export async function apiUpload<T>(path: string, file: File, fieldName = "file"): Promise<T> {
  const token = useAuthStore.getState().token;
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const form = new FormData();
  form.append(fieldName, file);

  const res = await fetch(`/api${path}`, { method: "POST", headers, body: form });
  if (res.status === 401) useAuthStore.getState().logout();
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // No JSON body — fall back to statusText.
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

/** Sends several files plus text fields (multipart/form-data) with the signed-in person's token,
 * e.g. a ticket message with attachments. Each file goes under `fieldName`. */
export async function apiUploadFiles<T>(
  path: string, files: File[], fields: Record<string, string> = {}, fieldName = "files",
): Promise<T> {
  const token = useAuthStore.getState().token;
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) form.append(key, value);
  for (const file of files) form.append(fieldName, file);

  const res = await fetch(`/api${path}`, { method: "POST", headers, body: form });
  if (res.status === 401) useAuthStore.getState().logout();
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // No JSON body — fall back to statusText.
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

/** Fetches a file from the API as a Blob with the signed-in person's token (a plain <img src> or
 * <a href> can't send the Authorization header), e.g. to preview a ticket's picture. */
export async function apiBlob(path: string): Promise<Blob> {
  const token = useAuthStore.getState().token;
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`/api${path}`, { method: "GET", headers });
  if (res.status === 401) useAuthStore.getState().logout();
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // No JSON body — fall back to statusText.
    }
    throw new ApiError(res.status, detail);
  }
  return res.blob();
}

/** Saves a Blob the browser already has under `filename`. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Revoke a moment later: revoking straight away can cancel the download in some browsers.
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Downloads a file from the API (e.g. a CSV / Excel report) with the signed-in person's token,
 * since a plain <a href> can't send the Authorization header. Saves it under the server's
 * filename (Content-Disposition), or `fallbackName`. */
export async function apiDownload(path: string, fallbackName: string): Promise<void> {
  const token = useAuthStore.getState().token;
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`/api${path}`, { method: "GET", headers });
  if (res.status === 401) useAuthStore.getState().logout();
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // No JSON body — fall back to statusText.
    }
    throw new ApiError(res.status, detail);
  }

  const match = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "");
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = match?.[1] ?? fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Revoke a moment later: revoking straight away can cancel the download in some browsers.
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
