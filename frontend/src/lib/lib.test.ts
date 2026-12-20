import { describe, expect, it } from "vitest";
import type { Batch, Row } from "../types";
import { estimate, mergeBatch, inputStats, looksLikeUrl, parseDelimited, pathOf, summarise, summaryCsv, urlKey, urlsFromFile } from "./lib";

describe("url input", () => {
  it("recognises URLs", () => {
    expect(looksLikeUrl("https://example.com/a/")).toBe(true);
    expect(looksLikeUrl("example.com.au/blog")).toBe(true);
    expect(looksLikeUrl("url")).toBe(false);
    expect(looksLikeUrl("hello world.com")).toBe(false);
  });
  it("treats protocol, www and trailing slash as the same page", () => {
    expect(urlKey("http://www.Example.com/a/#x")).toBe(urlKey("https://example.com/a"));
    expect(urlKey("https://example.com/a?x=1")).not.toBe(urlKey("https://example.com/a"));
  });
  it("counts unique URLs, duplicates and bad lines", () => {
    const s = inputStats("https://e.com/a\n\nhttps://www.e.com/a/\nnot a url\ne.com/b\n");
    expect(s).toMatchObject({ urls: 2, dupes: 1, invalid: ["not a url"] });
  });
});

describe("file upload", () => {
  it("parses quoted CSV", () => {
    expect(parseDelimited('a,"b, c","d ""q"""\n1,2,3')).toEqual([["a", "b, c", 'd "q"'], ["1", "2", "3"]]);
  });
  it("finds the URL column and skips the header", () => {
    const csv = "Title;Address;Clicks\nPayroll;https://e.com/payroll/;120\nHR;https://e.com/hr/;80\n";
    expect(urlsFromFile(csv)).toEqual({ urls: ["https://e.com/payroll/", "https://e.com/hr/"], column: 1 });
  });
  it("reads a plain list", () => {
    expect(urlsFromFile("\uFEFFhttps://e.com/a\r\nhttps://e.com/b\r\n").urls).toHaveLength(2);
  });
  it("returns nothing when no column has URLs", () => {
    expect(urlsFromFile("a,b\n1,2").column).toBeNull();
  });
});

const kw = (keyword: string, position: number, volume: number) =>
  ({ keyword, position, volume, traffic: 3, cpc: null, intent: null, url: null, features: [] });

const rows: Row[] = [
  { i: 0, input: "https://e.com/a", url: "https://e.com/a", host: "e.com", status: "ok", error: null, ranked_count: 14,
    keywords: [kw("alpha, beta", 4, 320)], top: kw("alpha, beta", 4, 320), snapshot: "2026-12-03",
    live: { status: "ok", rank: 3, change: 1, keyword: "alpha, beta" } },
  { i: 1, input: "https://e.com/b", url: "https://e.com/b", host: "e.com", status: "ok", error: null, ranked_count: 5,
    keywords: [kw("gamma", 15, 90)], top: kw("gamma", 15, 90), snapshot: "2026-11-20",
    live: { status: "ok", rank: 21, change: -6 } },
  { i: 2, input: "https://e.com/c", url: "https://e.com/c", host: "e.com", status: "no_keywords", error: null,
    ranked_count: 0, keywords: [], top: null, live: { status: "skipped" } },
  { i: 3, input: "bad url", url: null, host: null, status: "invalid", error: "Contains spaces", ranked_count: 0,
    keywords: [], top: null, live: null },
  { i: 4, input: "https://e.com/d", url: "https://e.com/d", host: "e.com", status: "ok", error: null, ranked_count: 2,
    keywords: [kw("delta", 8, 50)], top: kw("delta", 8, 50), live: { status: "not_found", other_url: "https://e.com/x", other_rank: 12 } },
];

describe("results", () => {
  it("summarises", () => {
    const s = summarise(rows);
    expect(s).toMatchObject({ checked: 4, withKeywords: 3, none: 1, invalid: 1, top10: 2, liveRun: 3, liveMoved: 2,
      liveNotFound: 1, snapshot: "2026-12-03" });
    expect(s.biggestDrop?.by).toBe(6);
    expect(s.biggestDrop?.row.i).toBe(1);
  });
  it("builds the CSV", () => {
    const b = { id: 7, status: "done", cost: 0, progress: null, stop_reason: null, rows,
      params: { country_iso: "AU", language_code: "en", rule: "volume", serp_depth: 100, created_at: "2026-12-20T03:00:00Z" } } as unknown as Batch;
    const lines = summaryCsv(b).replace(/^\uFEFF/, "").trim().split("\r\n");
    expect(lines[0]).toContain("url,market,language,top_keyword");
    expect(lines[1]).toBe('https://e.com/a,AU,en,"alpha, beta",volume,4,3,+1,320,3,14,2026-12,ok,');
    expect(lines[2]).toContain(",15,21,-6,");
    expect(lines[3]).toContain(",no_keywords,");
    expect(lines[4]).toBe("bad url,AU,en,,volume,,,,,,,,invalid_url,Contains spaces");
    expect(lines[5]).toContain(">100");
    expect(lines[5]).toContain("another page from this site at #12");
  });
  it("estimates cost", () => {
    expect(estimate(10, true, { prices: { labs_each_usd: 0.03, live_each_usd: 0.02 } })?.total).toBeCloseTo(0.5);
    expect(estimate(10, false, { prices: { labs_each_usd: 0.03, live_each_usd: 0.02 } })?.live).toBe(0);
  });
  it("shows the path", () => {
    expect(pathOf("https://e.com/a/b/")).toBe("/a/b/");
    expect(pathOf("https://e.com")).toBe("/");
  });
});

describe("polling", () => {
  it("merges changed rows only", () => {
    const prev = { id: 1, rows: [rows[0], rows[1]], status: "running", version: 2 } as unknown as Batch;
    const changed = { ...rows[1], status: "error", error: "x" } as Row;
    const next = { id: 1, rows: [changed], status: "running", version: 3, partial: true } as unknown as Batch;
    const m = mergeBatch(prev, next);
    expect(m.rows).toHaveLength(2);
    expect(m.rows[0]).toBe(rows[0]);
    expect(m.rows[1].status).toBe("error");
    expect(m.version).toBe(3);
    expect(mergeBatch(prev, { ...next, partial: false }).rows).toHaveLength(1);
  });
});
