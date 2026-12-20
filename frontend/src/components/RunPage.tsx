import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { estimate, fmtUsd, inputStats, mergeBatch, urlsFromFile } from "../lib/lib";
import type { Batch, Health, Market, Rule } from "../types";
import { Alert, Check, Play, Stop, Upload } from "./Icons";
import Results from "./Results";

const RULES: { id: Rule; label: string }[] = [
  { id: "volume", label: "Search volume" },
  { id: "position", label: "Best position" },
  { id: "traffic", label: "Est. traffic" },
];

const flag = (iso: string) =>
  iso.length === 2 ? String.fromCodePoint(...[...iso.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0))) : "";

interface Prefs { location_code?: number; language_code?: string; rule?: Rule; live?: boolean }
const loadPrefs = (): Prefs => { try { return JSON.parse(localStorage.getItem("url-rank-prefs") ?? "{}"); } catch { return {}; } };
const savePrefs = (p: Prefs) => { try { localStorage.setItem("url-rank-prefs", JSON.stringify(p)); } catch { /* ignore */ } };

export default function RunPage({ health, markets, marketsError, openId, onRefresh }:
  { health: Health | null; markets: Market[] | null; marketsError: string; openId: number | null; onRefresh: () => void }) {
  const prefs = useRef(loadPrefs()).current;
  const [text, setText] = useState("");
  const [loc, setLoc] = useState<number | null>(prefs.location_code ?? null);
  const [lang, setLang] = useState<string>(prefs.language_code ?? "");
  const [rule, setRule] = useState<Rule>(prefs.rule ?? "volume");
  const [live, setLive] = useState<boolean>(prefs.live ?? false);
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const [fileNote, setFileNote] = useState("");
  const [over, setOver] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  // Default market: last used, else the server default (AU), else the first one.
  useEffect(() => {
    if (!markets?.length) return;
    const m = markets.find((x) => x.location_code === loc)
      ?? markets.find((x) => x.iso === (health?.default_country_iso ?? "AU")) ?? markets[0];
    if (m.location_code !== loc) setLoc(m.location_code);
    if (!m.languages.some((l) => l.code === lang)) {
      setLang((m.languages.find((l) => l.code === (health?.default_language_code ?? "en")) ?? m.languages[0]).code);
    }
  }, [markets, loc, lang, health]);

  useEffect(() => { savePrefs({ location_code: loc ?? undefined, language_code: lang, rule, live }); }, [loc, lang, rule, live]);

  // Open a saved or running batch; poll while it runs.
  const [reload, setReload] = useState(0);
  useEffect(() => {
    if (openId == null) { setBatch(null); return; }
    let stop = false;
    let timer = 0;
    let first = true;
    let current: Batch | null = null;
    const tick = async () => {
      try {
        // After the first load, ask only for rows that changed (keeps 500-URL batches light).
        const since = current && current.status === "running" && current.id === openId ? current.version : undefined;
        const b = mergeBatch(current, await api.batch(openId, since));
        if (stop) return;
        current = b;
        setBatch(b);
        setError("");
        if (first && b.params) {
          first = false;
          setText(b.rows.map((r) => r.input).join("\n"));
          setLoc(b.params.location_code); setLang(b.params.language_code); setRule(b.params.rule); setLive(b.params.live);
        }
        if (b.status === "running") timer = window.setTimeout(tick, b.rows.length > 200 ? 1500 : 900);
      } catch (e) {
        if (!stop) { setError((e as Error).message); timer = window.setTimeout(tick, 3000); }
      }
    };
    void tick();
    return () => { stop = true; window.clearTimeout(timer); };
  }, [openId, reload]);

  const resume = async () => {
    if (!batch) return;
    setError("");
    try { await api.resume(batch.id); setReload((n) => n + 1); } catch (e) { setError((e as Error).message); }
  };

  const stats = useMemo(() => inputStats(text), [text]);
  const market = markets?.find((m) => m.location_code === loc) ?? null;
  const max = health?.max_urls ?? 500;
  const tooMany = stats.urls > max;
  const est = estimate(stats.urls, live, health);
  const running = batch?.status === "running";
  const capLeft = health && health.daily_cap_usd > 0 ? Math.max(0, health.daily_cap_usd - health.spent_today_usd) : null;
  const overCap = !!est && capLeft != null && est.total > capLeft;
  useEffect(() => { if (batch && batch.status !== "running") onRefresh(); }, [batch?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const readFile = async (f: File) => {
    if (f.size > 5_000_000) { setFileNote("That file is over 5 MB. Use a smaller list."); return; }
    const { urls, column } = urlsFromFile(await f.text());
    if (!urls.length) { setFileNote(`No column of URLs found in ${f.name}.`); return; }
    setText(urls.join("\n"));
    setFileNote(`Loaded ${urls.length.toLocaleString()} URLs from ${f.name}${column ? ` (column ${column + 1})` : ""}.`);
  };

  const start = async () => {
    if (!loc || !lang || !stats.urls || tooMany) return;
    setStarting(true); setError("");
    try {
      const b = await api.start({ urls: stats.lines, location_code: loc, language_code: lang, rule, live });
      setBatch(b);
      window.location.hash = `run/${b.id}`;
    } catch (e) { setError((e as Error).message); }
    finally { setStarting(false); }
  };

  const cancel = async () => { if (batch) { try { await api.cancel(batch.id); } catch (e) { setError((e as Error).message); } } };

  const p = batch?.progress;
  const pct = p ? Math.round(100 * (p.labs_done + p.live_done) / Math.max(1, p.labs_total + (batch?.params?.live ? p.labs_total : 0))) : 0;

  return (
    <div className="page">
      {health && !health.mock && !health.credentials_set && (
        <div className="notice w"><Alert /><div><b>Add your DataForSEO login to start.</b> Enter your API login and password
          in <a href="#settings">Settings</a>. They are saved on this computer only.</div></div>
      )}
      <section className="card hero">
        <p className="eyebrow">URL rankings</p>
        <h1>Find the top keyword for every URL</h1>
        <p className="lede">Paste a batch of page URLs. For each one we look up the keywords it ranks for in DataForSEO Labs,
          pick the top one ({RULES.find((r) => r.id === rule)!.label.toLowerCase()}), and show where the page sits for it.</p>
        <div className="inputgrid">
          <div>
            <textarea className={`in${tooMany ? " err" : ""}`} spellCheck={false} aria-label="URLs, one per line" value={text}
              placeholder={"https://example.com/page-one/\nhttps://example.com/page-two/"}
              onChange={(e) => { setText(e.target.value); setFileNote(""); }} />
            <div className="mini" style={{ marginTop: 6 }}>
              {stats.urls.toLocaleString()} URL{stats.urls === 1 ? "" : "s"} · one per line · up to {max} per batch{health?.max_urls_from_env && <span title="Set by MAX_URLS_PER_BATCH in your .env file"> (from .env)</span>}
              {stats.dupes > 0 && <> · {stats.dupes} duplicate{stats.dupes === 1 ? "" : "s"} will be removed</>}
              {stats.invalid.length > 0 && <span className="warnline"> · {stats.invalid.length} line{stats.invalid.length === 1 ? " doesn't" : "s don't"} look like a URL and will be listed as invalid</span>}
            </div>
            {tooMany && <div className="fielderr on">That's {stats.urls} URLs. The limit is {max} per batch, so split the list.
              {health?.max_urls_from_env && <> This limit is set by <code>MAX_URLS_PER_BATCH={max}</code> in your <code>.env</code> file. Change it to 500 (or delete the line) and restart the app.</>}</div>}
            <label className={`drop${over ? " over" : ""}`} style={{ marginTop: 10 }}
              onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) void readFile(f); }}>
              <Upload />
              <span>{fileNote || <>Or <b>upload a CSV / TXT</b>. We use the first column that looks like URLs.</>}</span>
              <input ref={fileRef} type="file" accept=".csv,.txt,.tsv,text/csv,text/plain"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void readFile(f); e.target.value = ""; }} />
            </label>
          </div>
          <div className="side">
            <div className="row2">
              <div className="field"><label htmlFor="mk">Market</label>
                <select id="mk" className="sel" value={loc ?? ""} disabled={!markets} onChange={(e) => setLoc(Number(e.target.value))}>
                  {!markets && <option>{health?.credentials_set === false ? "Add your login in Settings" : marketsError ? "Couldn't load markets" : "Loading…"}</option>}
                  {markets?.map((m) => <option key={m.location_code} value={m.location_code}>{flag(m.iso)} {m.name}</option>)}
                </select></div>
              <div className="field"><label htmlFor="lg">Language</label>
                <select id="lg" className="sel" value={lang} disabled={!market} onChange={(e) => setLang(e.target.value)}>
                  {market?.languages.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
                </select></div>
            </div>
            <div className="field"><label>Pick the top keyword by</label>
              <div className="seg" style={{ width: "100%" }} role="radiogroup">
                {RULES.map((r) => (
                  <button key={r.id} role="radio" aria-checked={rule === r.id} className={rule === r.id ? "on" : ""} style={{ flex: 1 }}
                    onClick={() => setRule(r.id)}>{r.label}</button>
                ))}
              </div></div>
            <div className={`toggle${live ? " on" : ""}`} role="switch" aria-checked={live} tabIndex={0}
              onClick={() => setLive(!live)} onKeyDown={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); setLive(!live); } }}>
              <span className="sw" />
              <span><span className="tt">Verify live rank</span><br />
                <span className="ts">Runs one live Google search per URL (SERP API) for its top keyword, so you see today's position
                  next to the Labs figure. Costs extra{health ? ` (about ${fmtUsd(health.prices.live_each_usd)} per URL)` : ""}.</span></span>
            </div>
          </div>
        </div>
        {marketsError && health?.credentials_set !== false && <div className="fielderr on">Couldn't load markets from DataForSEO: {marketsError}</div>}
        <div className="runbar">
          <span className="cost">
            Est. cost <b title="The most this run can cost, from the price settings in .env. The real cost is read from each API answer.">
              {est ? `up to ${fmtUsd(est.total)}` : "—"}</b>
            {" "}· Labs lookups <b>{stats.urls}</b> · live checks <b>{live ? stats.urls : 0}</b>
            {health && health.cache_ttl_days > 0 && <span className="estnote"> · URLs checked in the last {health.cache_ttl_days} days reuse saved Labs data for free</span>}
          </span>
          <button className="btn" disabled={!stats.urls || tooMany || !loc || starting || running || overCap} onClick={() => void start()}>
            <Play />{starting ? "Starting…" : `Check ${stats.urls || ""} URL${stats.urls === 1 ? "" : "s"}`}
          </button>
        </div>
        {error && <div className="notice w" style={{ marginTop: 14, marginBottom: 0 }}><Alert /><div><b>Couldn't run that.</b> {error}</div></div>}
        {overCap && <div className="notice w" style={{ marginTop: 14, marginBottom: 0 }}><Alert /><div><b>This is more than your daily spending limit allows.</b> The estimate is up to {fmtUsd(est!.total)} and
          {" "}{fmtUsd(capLeft!)} is left today (limit {fmtUsd(health!.daily_cap_usd)}). Raise it in <a href="#settings">Settings</a>, or check fewer URLs.</div></div>}
        {stats.urls > 100 && !tooMany && <p className="hint">Big batch: Labs lookups take a few seconds each, {live ? "live checks longer, " : ""}so {stats.urls} URLs take a few minutes. Progress is saved as it goes; if the run stops, Resume finishes the rest without paying again for finished URLs.</p>}
      </section>

      {batch && running && p && (
        <section className="card state">
          <div className="runhead">
            <div>
              <p className="eyebrow" style={{ color: "var(--blue)" }}>Running</p>
              <h1 style={{ fontSize: 20 }}>Checking {p.urls} URL{p.urls === 1 ? "" : "s"} in {batch.params?.location_name} · {batch.params?.language_name}</h1>
            </div>
            <div className="r"><button className="ghost" onClick={() => void cancel()} disabled={batch.stop_reason != null}><Stop />{batch.stop_reason ? "Stopping…" : "Cancel"}</button></div>
          </div>
          <div className="steps">
            <Step state="done" label="Clean and de-duplicate URLs" note={`${p.urls} kept${p.dupes ? `, ${p.dupes} duplicate${p.dupes === 1 ? "" : "s"}` : ""}${p.invalid ? `, ${p.invalid} invalid` : ""}`} />
            <Step state={p.labs_done >= p.labs_total ? "done" : "run"} label="Labs Ranked Keywords, one lookup per URL" note={`${p.labs_done} / ${p.labs_total}`} />
            {batch.params?.live && <Step state={p.labs_done < p.labs_total ? (p.live_done ? "run" : "todo") : p.live_done >= p.live_total ? "done" : "run"}
              label="Live Google check for each top keyword" note={`${p.live_done} / ${p.live_total}`} />}
            <Step state="todo" label="Build table and CSV" />
          </div>
          <div className="progress" aria-hidden="true"><i style={{ width: `${pct}%` }} /></div>
          <p className="hint">Up to {health?.labs_concurrency ?? 6} Labs lookups{batch.params?.live ? ` and ${health?.serp_concurrency ?? 3} live searches` : ""} run at once.
            Rows fill in below as they finish. You can leave this page; the run carries on and is saved in Past checks.</p>
        </section>
      )}

      {batch && batch.status === "interrupted" && !batch.params && (
        <section className="card state"><div className="errbox"><div className="badge" style={{ background: "var(--warn-soft)", color: "var(--warn)" }}><Alert /></div>
          <div><h2>This check didn't finish</h2><p>{batch.stop_reason}</p></div></div></section>
      )}

      {batch && batch.params && <Results batch={batch} onResume={() => void resume()} />}

      {!batch && (
        <section className="card">
          <div className="sech"><h2>How it works</h2></div>
          <div className="flow">
            <div><span className="n">1</span><b>Paste or upload URLs</b>Cleaned, de-duplicated, up to {max} per batch.</div>
            <div><span className="n">2</span><b>Labs Ranked Keywords</b>One lookup per URL for the chosen market and language.</div>
            <div><span className="n">3</span><b>Pick the top keyword</b>Highest monthly search volume by default. Ties go to the better position.</div>
            <div><span className="n">4</span><b>Optional live check</b>SERP API searches the top keyword and finds the URL's position today.</div>
          </div>
        </section>
      )}
    </div>
  );
}

function Step({ state, label, note }: { state: "done" | "run" | "todo"; label: string; note?: string }) {
  return (
    <div className={`step${state === "done" ? " done" : state === "run" ? " run" : ""}`}>
      <span className="ic">{state === "done" && <Check />}</span>{label}{note && <small>{note}</small>}
    </div>
  );
}
