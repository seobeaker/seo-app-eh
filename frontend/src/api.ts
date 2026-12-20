import type { Batch, BatchListRow, CredStatus, Health, Keyword, Market, Rule } from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) } });
  } catch {
    throw new Error("Can't reach the app's server. Is the backend running?");
  }
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const body = await r.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : (body.detail[0]?.msg ?? JSON.stringify(body.detail));
    } catch { /* not json */ }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export interface StartBatch { urls: string[]; location_code: number; language_code: string; rule: Rule; live: boolean }

export const api = {
  health: () => req<Health>("/api/health"),
  markets: () => req<Market[]>("/api/markets"),
  start: (body: StartBatch) => req<Batch>("/api/batches", { method: "POST", body: JSON.stringify(body) }),
  batch: (id: number, since?: number) => req<Batch>(`/api/batches/${id}${since != null ? `?since=${since}` : ""}`),
  resume: (id: number) => req<Batch>(`/api/batches/${id}/resume`, { method: "POST" }),
  keywords: (id: number, i: number) => req<Keyword[]>(`/api/batches/${id}/urls/${i}/keywords`),
  cancel: (id: number) => req<{ ok: boolean }>(`/api/batches/${id}/cancel`, { method: "POST" }),
  list: (q: string) => req<BatchListRow[]>(`/api/batches?${new URLSearchParams(q ? { q } : {})}`),
  patch: (id: number, body: { label?: string; pinned?: boolean }) =>
    req<{ ok: boolean }>(`/api/batches/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  remove: (id: number) => req<{ ok: boolean }>(`/api/batches/${id}`, { method: "DELETE" }),
  settings: () => req<CredStatus>("/api/settings"),
  saveSettings: (login: string, password: string) =>
    req<CredStatus>("/api/settings", { method: "PUT", body: JSON.stringify({ login, password }) }),
  clearSettings: () => req<CredStatus>("/api/settings", { method: "DELETE" }),
  saveCap: (daily_cap_usd: number) =>
    req<{ daily_cap_usd: number; spent_today_usd: number }>("/api/settings/cap", { method: "PUT", body: JSON.stringify({ daily_cap_usd }) }),
  testSettings: (login: string, password: string) =>
    req<{ ok: boolean; login: string; balance_usd: number | null; mock: boolean }>("/api/settings/test",
      { method: "POST", body: JSON.stringify({ login, password }) }),
  allKeywordsCsvUrl: (id: number) => `/api/batches/${id}/keywords.csv`,
};
