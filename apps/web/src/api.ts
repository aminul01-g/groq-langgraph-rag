const TOKEN_KEY = "rag_studio_access_token";

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || "";
}
export function setToken(token: string) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

function detailMessage(body: any, fallback: string): string {
  if (!body) return fallback;
  if (typeof body.detail === "string") return body.detail;
  if (body.detail && typeof body.detail === "object") return body.detail.detail || fallback;
  if (Array.isArray(body.detail)) return body.detail.map((d: any) => d.msg || JSON.stringify(d)).join("; ");
  return fallback;
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> | undefined) };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  if (init.body && typeof init.body === "string") headers["Content-Type"] = "application/json";
  const resp = await fetch(path, { ...init, headers, credentials: "include" });
  const text = await resp.text();
  let body: any = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = text;
  }
  if (!resp.ok) {
    throw new ApiError(resp.status, detailMessage(body, `Request failed (${resp.status})`), body);
  }
  return body as T;
}

export const get = <T = any>(path: string) => api<T>(path);
export const post = <T = any>(path: string, payload?: unknown) =>
  api<T>(path, { method: "POST", body: payload === undefined ? undefined : JSON.stringify(payload) });
export const patch = <T = any>(path: string, payload: unknown) =>
  api<T>(path, { method: "PATCH", body: JSON.stringify(payload) });
export const del = <T = any>(path: string) => api<T>(path, { method: "DELETE" });

export function uploadFile<T = any>(
  path: string,
  file: File,
  onProgress?: (pct: number) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", path);
    const token = getToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () => {
      let body: any = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        body = xhr.responseText;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body);
      else reject(new ApiError(xhr.status, detailMessage(body, `Upload failed (${xhr.status})`), body));
    };
    xhr.onerror = () => reject(new ApiError(0, "Upload failed (network error)"));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

export interface StreamHandlers {
  onHits?: (hits: any[]) => void;
  onToken?: (text: string) => void;
  onFinal?: (event: any) => void;
}

/** POST a chat message and consume the SSE stream. Returns the final event. */
export async function streamChat(path: string, payload: unknown, handlers: StreamHandlers): Promise<any> {
  const token = getToken();
  const resp = await fetch(path, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
  });
  if (!resp.ok || !resp.body) {
    const text = await resp.text().catch(() => "");
    let body: any = null;
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
    throw new ApiError(resp.status, detailMessage(body, `Streaming request failed (${resp.status})`), body);
  }
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let final: any = null;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() || "";
    for (const chunk of chunks) {
      const line = chunk.split("\n").find((l) => l.startsWith("data:"));
      if (!line) continue;
      let event: any;
      try {
        event = JSON.parse(line.slice(5).trim());
      } catch {
        continue;
      }
      if (event.type === "hits") handlers.onHits?.(event.hits || []);
      else if (event.type === "token") handlers.onToken?.(event.text || "");
      else if (event.type === "final") {
        final = event;
        handlers.onFinal?.(event);
      } else if (event.type === "error") {
        throw new ApiError(502, event.detail || "stream error");
      }
    }
  }
  return final;
}
