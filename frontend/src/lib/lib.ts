import type { Batch, Health, Row } from "../types";

// ---- URL input -------------------------------------------------------------

const LOOKS_LIKE_URL = /^(https?:\/\/)?(www\.)?[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?(\/\S*)?$/i;

export const looksLikeUrl = (s: string) => LOOKS_LIKE_URL.test(s.trim().replace(/^["'<]|["'>]$/g, ""));

/** Same idea as the server's match key: protocol, www., trailing slash and #fragment don't make a different page. */
export function urlKey(s: string): string {
  let u = s.trim().replace(/^["'<]|["'>]$/g, "").replace(/#.*$/, "");
  u = u.replace(/^https?:\/\//i, "").replace(/^\/\//, "");
  const slash = u.indexOf("/");
  const host = (slash < 0 ? u : u.slice(0, slash)).toLowerCase().replace(/^www\./, "");
  let rest = slash < 0 ? "" : u.slice(slash);
  const q = rest.indexOf("?");
  const path = (q < 0 ? rest : rest.slice(0, q)).replace(/\/+$/, "");
  rest = q < 0 ? "" : rest.slice(q);
  return host + path + rest;
}

export interface InputStats { lines: string[]; urls: number; dupes: number; invalid: string[] }

/** What the paste box holds: usable lines (blank ones dropped), unique URL count, duplicates and lines that aren't URLs. */
export function inputStats(text: string): InputStats {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const seen = new Set<string>();
  let dupes = 0;
  const invalid: string[] = [];
  for (const l of lines) {
    if (!looksLikeUrl(l)) { invalid.push(l); continue; }
    const k = urlKey(l);
    if (seen.has(k)) dupes++; else seen.add(k);
  }
  return { lines, urls: seen.size, dupes, invalid };
}

/** Minimal CSV/TSV parser: quotes, escaped quotes, and comma / semicolon / tab separators (guessed from line 1). */
export function parseDelimited(text: string): string[][] {
  const first = text.split(/\r?\n/, 1)[0] ?? "";
  const counts = [",", ";", "\t"].map((d) => [d, first.split(d).length] as const);
  const sep = counts.sort((a, b) => b[1] - a[1])[0][0];
  const rows: string[][] = [];
  let row: string[] = [], cell = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') q = false;
      else cell += c;
    } else if (c === '"' && cell === "") q = true;
    else if (c === sep) { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += c;
  }
  if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
  return rows.filter((r) => r.some((x) => x.trim()));
}

/** URLs from an uploaded CSV / TXT: the first column where most cells look like URLs (a header row is skipped). */
export function urlsFromFile(text: string): { urls: string[]; column: number | null } {
  const rows = parseDelimited(text.replace(/^\uFEFF/, ""));
  const width = Math.max(0, ...rows.map((r) => r.length));
  for (let c = 0; c < width; c++) {
    const cells = rows.map((r) => (r[c] ?? "").trim()).filter(Boolean);
    const hits = cells.filter(looksLikeUrl);
    if (hits.length && hits.length >= cells.length * 0.5) return { urls: hits, column: c };
  }
  return { urls: [], column: null };
}

// ---- formatting --------------------------------------------------------------

export const fmtNum = (n: number | null | undefined) => (n == null ? "—" : Math.round(n).toLocaleString("en-US"));
export const fmtUsd = (n: number) => (n === 0 ? "$0" : n < 0.01 ? `$${n.toFixed(4)}` : n < 1 ? `$${n.toFixed(3)}` : `$${n.toFixed(2)}`);
export const fmtTraffic = (n: number | null | undefined) => (n == null ? "—" : n > 0 && n < 1 ? "<1" : fmtNum(n));
export const posClass = (p: number | null | undefined) => (p == null ? "p3" : p <= 3 ? "p1" : p <= 10 ? "p2" : "p3");

export function pathOf(url: string | null): string {
  if (!url) return "";
  const m = url.match(/^https?:\/\/[^/]+(\/.*)?$/i);
  return m ? (m[1] || "/") : url;
}

const FEATURE_LABEL: Record<string, string> = {
  people_also_ask: "People also ask", featured_snippet: "Featured snippet", video: "Video", images: "Images",
  ai_overview: "AI overview", local_pack: "Local pack", top_stories: "Top stories", related_searches: "Related searches",
  knowledge_graph: "Knowledge panel", shopping: "Shopping", paid: "Ads", perspectives: "Perspectives",
  discussions_and_forums: "Forums", short_videos: "Short videos", carousel: "Carousel", twitter: "X posts",
};
export const featureLabel = (f: string) => FEATURE_LABEL[f] ?? f.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

export function fmtDateTime(iso: string): string {
  const d = new Date(iso);
  return `${d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}, ${d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}`;
}

export const fmtMonth = (ymd: string | null | undefined) =>
  ymd ? new Date(`${ymd.slice(0, 10)}T00:00:00Z`).toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" }) : "—";

// ---- cost ----------------------------------------------------------------------

export function estimate(urls: number, live: boolean, h: Pick<Health, "prices"> | null) {
  if (!h) return null;
  const labs = urls * h.prices.labs_each_usd;
  const liveUsd = live ? urls * h.prices.live_each_usd : 0;
  return { labs, live: liveUsd, total: labs + liveUsd };
}

// ---- results ---------------------------------------------------------------------

export interface Summary {
  checked: number; withKeywords: number; none: number; errors: number; invalid: number; skipped: number; pending: number;
  top10: number; liveRun: number; liveMoved: number; liveFound: number; liveNotFound: number;
  biggestDrop: { row: Row; by: number } | null; biggestGain: { row: Row; by: number } | null; snapshot: string | null;
}

export function summarise(rows: Row[]): Summary {
  const s: Summary = { checked: 0, withKeywords: 0, none: 0, errors: 0, invalid: 0, skipped: 0, pending: 0, top10: 0, liveRun: 0,
    liveMoved: 0, liveFound: 0, liveNotFound: 0, biggestDrop: null, biggestGain: null, snapshot: null };
  for (const r of rows) {
    if (r.status === "invalid") { s.invalid++; continue; }
    s.checked++;
    if (r.status === "ok") s.withKeywords++;
    else if (r.status === "no_keywords") s.none++;
    else if (r.status === "error") s.errors++;
    else if (r.status === "skipped") s.skipped++;
    else if (r.status === "pending") s.pending++;
    if (r.top?.position != null && r.top.position <= 10) s.top10++;
    if (r.snapshot && r.snapshot > (s.snapshot ?? "")) s.snapshot = r.snapshot;
    const l = r.live;
    if (l && (l.status === "ok" || l.status === "not_found")) {
      s.liveRun++;
      if (l.status === "not_found") s.liveNotFound++;
      else {
        s.liveFound++;
        const ch = l.change ?? 0;
        if (ch !== 0) s.liveMoved++;
        if (ch < 0 && (!s.biggestDrop || -ch > s.biggestDrop.by)) s.biggestDrop = { row: r, by: -ch };
        if (ch > 0 && (!s.biggestGain || ch > s.biggestGain.by)) s.biggestGain = { row: r, by: ch };
      }
    }
  }
  return s;
}

const STATUS_CSV: Record<string, string> = { ok: "ok", no_keywords: "no_keywords", invalid: "invalid_url", error: "error",
  skipped: "not_checked", pending: "not_checked" };

function csvCell(v: unknown): string {
  const s = v == null ? "" : String(v);
  // Text that a spreadsheet would run as a formula gets a leading apostrophe; signed numbers like +1 stay numbers.
  const t = /^[=@]/.test(s) || (/^[+\-]/.test(s) && !/^[+\-]\d+(\.\d+)?$/.test(s)) ? `'${s}` : s;
  return /[",\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}

/** One row per URL, as in the approved mock-up (plus live-check notes and the error message). */
export function summaryCsv(b: Batch): string {
  const p = b.params!;
  const head = ["url", "market", "language", "top_keyword", "pick_rule", "labs_position", "live_rank", "live_change",
    "monthly_volume", "est_traffic", "ranked_keywords", "labs_snapshot", "status", "note"];
  const lines = [head.join(",")];
  for (const r of b.rows) {
    const l = r.live;
    const liveRank = l?.status === "ok" ? l.rank : l?.status === "not_found" ? `>${p.serp_depth}` : "";
    const change = l?.status === "ok" && l.change != null ? (l.change > 0 ? `+${l.change}` : String(l.change)) : "";
    const note = r.error ?? (l?.status === "error" ? `Live check failed: ${l.error}` : l?.status === "not_found" && l.other_url
      ? `Live: another page from this site at #${l.other_rank} (${l.other_url})` : "");
    lines.push([r.url ?? r.input, p.country_iso, p.language_code, r.top?.keyword, p.rule, r.top?.position, liveRank, change,
      r.top?.volume, r.top?.traffic, r.status === "invalid" ? "" : r.ranked_count, r.snapshot?.slice(0, 7),
      STATUS_CSV[r.status] ?? r.status, note].map(csvCell).join(","));
  }
  return "\uFEFF" + lines.join("\r\n") + "\r\n";
}

export function csvName(b: Batch): string {
  const d = (b.params?.created_at ?? new Date().toISOString()).slice(0, 10);
  return `url-rankings-${(b.params?.country_iso ?? "xx").toLowerCase()}-${d}-${b.id}.csv`;
}

export function download(name: string, text: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/** Merge an incremental poll (only the rows that changed) into the batch on screen. */
export function mergeBatch(prev: Batch | null, next: Batch): Batch {
  if (!next.partial || !prev || prev.id !== next.id) return next;
  const rows = prev.rows.slice();
  for (const r of next.rows) rows[r.i] = r;
  return { ...next, rows, partial: false };
}
