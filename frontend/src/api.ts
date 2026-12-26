// Thin API client. The session token lives in sessionStorage (this tab only).
export class ApiError extends Error {
  constructor(public status: number, public detail: string) { super(detail); }
}
const TKEY = "titan.token";
export const session = {
  get token(): string | null { try { return sessionStorage.getItem(TKEY); } catch { return null; } },
  set(t: string | null) { try { t ? sessionStorage.setItem(TKEY, t) : sessionStorage.removeItem(TKEY); } catch { /* ignore */ } },
  presenter: false,
};
function headers(extra?: Record<string, string>): Record<string, string> {
  const h: Record<string, string> = { ...(extra || {}) };
  if (session.token) h.Authorization = `Bearer ${session.token}`;
  if (session.presenter) h["X-Titan-View"] = "presenter";
  return h;
}
function detailOf(body: any, status: number): string {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e: any) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return status === 0 ? "The server cannot be reached." : `Request failed (${status}).`;
}
export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; headers?: Record<string, string>; signal?: AbortSignal } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { method: opts.method || (opts.body !== undefined ? "POST" : "GET"), signal: opts.signal,
      headers: headers({ ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) }),
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
  } catch (e: any) {
    if (e?.name === "AbortError") throw e;
    throw new ApiError(0, "The server cannot be reached. Your work on this page is kept; try again.");
  }
  if (!res.ok) { let body: any = null; try { body = await res.json(); } catch { /* not json */ } throw new ApiError(res.status, detailOf(body, res.status)); }
  return (res.headers.get("content-type") || "").includes("json") ? res.json() : (res.text() as any);
}
export async function download(path: string, fallbackName: string) {
  const res = await fetch(`/api${path}`, { headers: headers() });
  if (!res.ok) { let body: any = null; try { body = await res.json(); } catch { /* */ } throw new ApiError(res.status, detailOf(body, res.status)); }
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") || "")?.[1] || fallbackName;
  const url = URL.createObjectURL(await res.blob()); const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  return name;
}
export interface RunEvent { seq: number; type: string; payload: any; ts: string }
/** Follows a run over server-sent events. Reconnects from the last sequence number and drops
 * anything already seen, so an interrupted connection never duplicates or loses an event. */
export async function followRun(ws: string, runId: string, onEvent: (e: RunEvent) => void, signal: AbortSignal): Promise<string> {
  let last = 0; let failures = 0;
  while (!signal.aborted) {
    try {
      const res = await fetch(`/api/workspaces/${ws}/runs/${runId}/stream?after=${last}`, { headers: headers(), signal });
      if (!res.ok || !res.body) throw new ApiError(res.status, "stream failed");
      failures = 0;
      const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
      for (;;) {
        const { done, value } = await reader.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let i: number;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, i); buf = buf.slice(i + 2);
          const ev = /^event: (.+)$/m.exec(block)?.[1]; const data = /^data: (.+)$/m.exec(block)?.[1];
          if (!data) continue;
          const obj = JSON.parse(data);
          if (ev === "end") { if (obj.status !== "reconnect") return obj.status; continue; }
          if (obj.seq > last) { last = obj.seq; onEvent(obj); }
        }
      }
    } catch (e: any) {
      if (signal.aborted) break;
      if (++failures > 5) throw new ApiError(0, "Lost the live connection to this run. Reload to see its current state.");
      await new Promise((r) => setTimeout(r, 400 * failures));
    }
  }
  return "aborted";
}
export const hm = (iso?: string | null) => (iso ? iso.slice(11, 16) : "–");
export const fmt = (n: number | null | undefined, d = 0) => (n === null || n === undefined ? "–" : Number(n).toLocaleString("en-GB", { maximumFractionDigits: d, minimumFractionDigits: d }));
