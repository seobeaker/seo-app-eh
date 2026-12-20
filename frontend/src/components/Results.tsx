import { Fragment, useMemo, useState } from "react";
import { api } from "../api";
import { csvName, download, featureLabel, fmtDateTime, fmtMonth, fmtNum, fmtTraffic, fmtUsd, pathOf, posClass, summarise, summaryCsv } from "../lib/lib";
import type { Batch, Keyword, LiveResult, Row } from "../types";
import { Alert, Chevron, Download, Info, Link, Play } from "./Icons";

type Filter = "all" | "has" | "none" | "problems";
const RULE_SORT = { volume: "volume", position: "best position", traffic: "est. traffic" } as const;

const PAGE = 50;

export default function Results({ batch, onResume }: { batch: Batch; onResume: () => void }) {
  const p = batch.params!;
  const s = useMemo(() => summarise(batch.rows), [batch.rows]);
  const [filter, setFilterRaw] = useState<Filter>("all");
  const [page, setPage] = useState(0);
  const setFilter = (f: Filter) => { setFilterRaw(f); setPage(0); };
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [showLive, setShowLive] = useState(true);
  const [copied, setCopied] = useState(false);
  const running = batch.status === "running";
  const liveCol = p.live && showLive;
  const problems = s.errors + s.invalid + s.skipped + (running ? 0 : s.pending);
  const cachedCount = batch.rows.filter((r) => r.cached).length;

  const rows = batch.rows.filter((r) =>
    filter === "all" ? true : filter === "has" ? r.status === "ok" : filter === "none" ? r.status === "no_keywords"
      : ["error", "invalid", "skipped"].includes(r.status) || (!running && r.status === "pending"));
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const pg = Math.min(page, pages - 1);
  const shown = rows.slice(pg * PAGE, pg * PAGE + PAGE);
  const left = batch.resumable;
  const canResume = !running && !!left && (left.labs > 0 || left.live > 0);
  const toggle = (i: number) => setOpen((o) => { const n = new Set(o); if (n.has(i)) n.delete(i); else n.add(i); return n; });
  const cols = liveCol ? 7 : 6;
  const firstNone = batch.rows.find((r) => r.status === "no_keywords");

  const copyLink = async () => {
    try { await navigator.clipboard.writeText(window.location.href); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* ignore */ }
  };

  return (
    <>
      {batch.stop_reason && !running && !canResume && (
        <div className="notice w" style={{ margin: 0 }}><Alert /><div><b>{batch.status === "cancelled" ? "Cancelled." : "Stopped early."}</b> {batch.stop_reason}</div></div>
      )}
      {canResume && left && (
        <div className="notice w" style={{ margin: 0 }}><Alert /><div>
          <b>{left.labs > 0 ? `${left.labs} URL${left.labs === 1 ? "" : "s"} didn't finish` : `${left.live} live check${left.live === 1 ? "" : "s"} didn't finish`}
            {left.labs > 0 && left.live > 0 ? `, and ${left.live} live check${left.live === 1 ? "" : "s"}` : ""}.</b>{" "}
          {batch.stop_reason ?? "Some lookups failed."} Resume runs only those, in this same check, for up to {fmtUsd(left.estimate_usd)}. Finished URLs aren't paid for again.
          <div className="acts"><button className="btn" style={{ height: 40 }} onClick={onResume}><Play />Resume {left.labs || left.live} unfinished</button></div>
        </div></div>
      )}
      {!running && <section className="card">
        <div className="tiles4">
          <div className="tile"><div className="k">URLs checked</div>
            <div className="v">{s.checked}{s.invalid > 0 && <span className="tag bad">{s.invalid} invalid</span>}</div>
            <div className="s">{p.location_name} · {p.language_name} · Google</div></div>
          <div className="tile"><div className="k">With ranked keywords</div>
            <div className="v">{s.withKeywords}{s.none > 0 && <span className="tag bad">{s.none} with none</span>}{s.errors > 0 && <span className="tag warn">{s.errors} failed</span>}</div>
            <div className="s">{running ? "Still running" : firstNone ? `${pathOf(firstNone.url)}${s.none > 1 ? ` and ${s.none - 1} more have` : " has"} no data` : "Every URL has data"}</div></div>
          <div className="tile"><div className="k">Top keyword in top 10</div>
            <div className="v">{s.top10} of {s.withKeywords}</div><div className="s">By Labs position</div></div>
          <div className="tile"><div className="k">Live check vs Labs</div>
            {p.live ? (
              <><div className="v">{s.liveMoved} moved{s.liveNotFound > 0 && <span className="tag warn">{s.liveNotFound} not in top {p.serp_depth}</span>}</div>
                <div className="s">{s.biggestDrop ? `Biggest drop: ${pathOf(s.biggestDrop.row.url)}, ${s.biggestDrop.by} place${s.biggestDrop.by === 1 ? "" : "s"}`
                  : s.biggestGain ? `Biggest gain: ${pathOf(s.biggestGain.row.url)}, ${s.biggestGain.by} place${s.biggestGain.by === 1 ? "" : "s"}`
                    : s.liveRun ? "Live matches Labs" : running ? "Running" : "No live checks ran"}</div></>
            ) : (<><div className="v" style={{ color: "var(--fg-3)" }}>Off</div><div className="s">Turn on Verify live rank to compare</div></>)}
          </div>
        </div>
        <div className="metaline">
          <span>Checked {fmtDateTime(p.created_at)}</span>
          <span>Labs data snapshot {fmtMonth(s.snapshot)}</span>
          {p.live && <span>Live checks: Google {p.country_iso}, {p.device}, top {p.serp_depth}</span>}
          <span title="Read from each DataForSEO answer">Cost {fmtUsd(batch.cost)}{cachedCount > 0 && ` · ${cachedCount} from saved Labs data`}</span>
          <span className="r">
            <button className="ghost" onClick={() => void copyLink()}><Link />{copied ? "Copied" : "Copy link"}</button>
            <button className="ghost" disabled={running} onClick={() => download(csvName(batch), summaryCsv(batch))}><Download />Export CSV</button>
            <a className="ghost" href={running ? undefined : api.allKeywordsCsvUrl(batch.id)} aria-disabled={running}
              title="One row per URL and keyword, every keyword fetched">All keywords CSV</a>
          </span>
        </div>
      </section>}

      <section className="card" id="res">
        <div className="sech"><h2>Results</h2>
          <div className="r"><span className="mini">Show</span>
            <div className="seg">
              <button className={filter === "all" ? "on" : ""} onClick={() => setFilter("all")}>All {batch.rows.length}</button>
              <button className={filter === "has" ? "on" : ""} onClick={() => setFilter("has")}>Has keywords {s.withKeywords}</button>
              <button className={filter === "none" ? "on" : ""} onClick={() => setFilter("none")}>No keywords {s.none}</button>
              {problems > 0 && <button className={filter === "problems" ? "on" : ""} onClick={() => setFilter("problems")}>Problems {problems}</button>}
            </div>
            {p.live && <button className="ghost" onClick={() => setShowLive(!showLive)}>Live rank column: {showLive ? "on" : "off"}</button>}
          </div></div>
        <div className="tblwrap"><div className="tw">
          <table id="tbl">
            <thead><tr><th style={{ width: 36 }} /><th>URL</th>
              <th>Top keyword <small style={{ display: "inline", color: "var(--fg-3)" }}>({p.rule_label})</small></th>
              <th className="num">Labs position</th>{liveCol && <th className="num">Live rank</th>}
              <th className="num">Monthly volume</th><th className="num">Ranked keywords</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={cols} className="hempty">No URLs in this view.</td></tr>}
              {shown.map((r) => (
                <Fragment key={r.i}>
                  <ResultRow r={r} live={liveCol} open={open.has(r.i)} onToggle={() => toggle(r.i)} depth={p.serp_depth} running={running} />
                  {open.has(r.i) && r.status === "ok" && (
                    <tr className="detail"><td colSpan={cols}><Detail batch={batch} r={r} /></td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="pager">
            <span className="mini">{pg * PAGE + 1}–{Math.min(rows.length, (pg + 1) * PAGE)} of {rows.length}</span>
            <button className="ghost" disabled={pg === 0} onClick={() => setPage(pg - 1)}>Previous</button>
            {Array.from({ length: pages }, (_, n) => n).filter((n) => pages <= 7 || Math.abs(n - pg) <= 2 || n === 0 || n === pages - 1).map((n, k, arr) => (
              <Fragment key={n}>{k > 0 && n - arr[k - 1] > 1 && <span className="mini">…</span>}
                <button className={`ghost pg${n === pg ? " on" : ""}`} onClick={() => setPage(n)} aria-current={n === pg ? "page" : undefined}>{n + 1}</button></Fragment>
            ))}
            <button className="ghost" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)}>Next</button>
            <span className="mini">Export CSV always includes every row.</span>
          </div>
        )}
        <p className="hint">Labs position comes from DataForSEO's keyword database and can be a few weeks old. Live rank is a fresh
          Google search for the top keyword only, run when “Verify live rank” is on. Change is Labs position minus live rank, so ▲ means the page is higher today.</p>
        </div>
      </section>
    </>
  );
}

function UrlCell({ r }: { r: Row }) {
  if (!r.url) return <td className="urlcell"><span className="mono">{r.input}</span></td>;
  return (
    <td className="urlcell"><a href={r.url} target="_blank" rel="noreferrer noopener" title={r.url}
      style={r.status === "ok" ? undefined : { color: "var(--fg-2)" }}>{pathOf(r.url)}</a><span className="host">{r.host}</span></td>
  );
}

function LiveCell({ l, depth, running }: { l: LiveResult | null; depth: number; running: boolean }) {
  if (!l) return <td className="num" />;
  if (l.status === "pending") return <td className="num"><span className="mini">{running ? "Checking…" : "Not checked"}</span></td>;
  if (l.status === "skipped") return <td className="num"><span className="mini" title={l.reason}>Skipped</span></td>;
  if (l.status === "error") return <td className="num"><span className="tag warn" title={l.error}>Failed</span></td>;
  if (l.status === "not_found") {
    return <td className="num"><span className="tag warn" title={l.other_url ? `Another page from this site is at #${l.other_rank}: ${l.other_url}` : undefined}>Not in top {depth}</span></td>;
  }
  const ch = l.change;
  return (
    <td className="num"><span className={`pos ${posClass(l.rank)}`}>{l.rank}</span>
      {ch != null && <span className={`delta ${ch > 0 ? "up" : ch < 0 ? "dn" : "eq"}`}>{ch > 0 ? `▲${ch}` : ch < 0 ? `▼${-ch}` : "="}</span>}</td>
  );
}

function ResultRow({ r, live, open, onToggle, depth, running }: { r: Row; live: boolean; open: boolean; onToggle: () => void; depth: number; running: boolean }) {
  if (r.status === "ok" && r.top) {
    return (
      <tr className={open ? "open" : ""}>
        <td><button className="exp" aria-label={open ? "Hide other keywords" : "Show other keywords"} aria-expanded={open} onClick={onToggle}><Chevron /></button></td>
        <UrlCell r={r} />
        <td className="kw">{r.top.keyword}</td>
        <td className="num"><span className={`pos ${posClass(r.top.position)}`}>{r.top.position ?? "—"}</span></td>
        {live && <LiveCell l={r.live} depth={depth} running={running} />}
        <td className="num">{fmtNum(r.top.volume)}</td>
        <td className="num">{fmtNum(r.ranked_count)}</td>
      </tr>
    );
  }
  const msg = {
    pending: running ? <div className="skel" style={{ width: "70%", marginTop: 4 }} /> : <><span className="tag">Not checked</span><small>The run stopped before this URL. Resume checks it.</small></>,
    no_keywords: <><span className="tag bad">No keywords found</span><small>Not in the Labs database for this market. The page may be new, not indexed, or ranking outside the top 100.</small></>,
    invalid: <><span className="tag bad">Invalid URL</span><small>{r.error}</small></>,
    error: <><span className="tag warn">Lookup failed</span><small>{r.error}</small></>,
    skipped: <><span className="tag">Not checked</span><small>{r.error}</small></>,
    ok: null,
  }[r.status];
  return (
    <tr className={r.status === "pending" && running ? "" : "none"}>
      <td />
      <UrlCell r={r} />
      <td>{msg}</td>
      <td className="num">—</td>
      {live && <LiveCell l={r.live} depth={depth} running={running} />}
      <td className="num">—</td>
      <td className="num">{r.status === "no_keywords" ? "0" : "—"}</td>
    </tr>
  );
}

function Detail({ batch, r }: { batch: Batch; r: Row }) {
  const p = batch.params!;
  const [all, setAll] = useState<Keyword[] | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const list = expanded && all ? all : r.keywords.slice(0, 10);
  const fetched = Math.min(r.ranked_count, p.keywords_limit);
  const l = r.live;

  const showAll = async () => {
    if (all) { setExpanded(!expanded); return; }
    setLoading(true);
    try { setAll(await api.keywords(batch.id, r.i)); setExpanded(true); } catch (e) { setErr((e as Error).message); }
    finally { setLoading(false); }
  };

  return (
    <>
      <div className="sub">All {fmtNum(r.ranked_count)} keywords this URL ranks for
        <span className="mini" style={{ fontWeight: 400 }}>{list.length < r.ranked_count ? `Top ${list.length} shown, ` : ""}sorted by {RULE_SORT[p.rule]}. The first row is the one picked as top keyword.</span></div>
      <div className="tw"><table>
        <thead><tr><th>Keyword</th><th className="num">Labs position</th><th className="num">Monthly volume</th><th className="num">Est. traffic</th><th>SERP features</th></tr></thead>
        <tbody>
          {list.map((k, n) => (
            <tr key={k.keyword}>
              <td className="kw" style={n ? { fontWeight: 400 } : undefined}>{k.keyword} {n === 0 && <span className="tag blue">top keyword</span>}</td>
              <td className="num">{k.position ?? "—"}</td><td className="num">{fmtNum(k.volume)}</td><td className="num">{fmtTraffic(k.traffic)}</td>
              <td className="kwfeat">{k.features.length ? k.features.map((f) => <span key={f} className="tag">{featureLabel(f)}</span>) : "—"}</td>
            </tr>
          ))}
        </tbody></table></div>
      {fetched > 10 && (
        <div className="showall"><button className="ghost" onClick={() => void showAll()} disabled={loading}>
          {loading ? "Loading…" : expanded ? "Show top 10" : `Show all ${fmtNum(fetched)} fetched`}</button>
          {r.ranked_count > p.keywords_limit && <span className="mini" style={{ marginLeft: 10 }}>Labs has {fmtNum(r.ranked_count)} in total; the {fmtNum(p.keywords_limit)} with the most volume were fetched.</span>}
          {err && <span className="mini warnline" style={{ marginLeft: 10 }}>{err}</span>}
        </div>
      )}
      {l && l.status !== "pending" && (
        <div className="callout"><Info /><span>
          {l.status === "ok" && <>The live check searched <b>{l.keyword}</b> on Google {p.country_iso} and found this URL at #{l.rank}
            {l.change ? `, ${Math.abs(l.change)} place${Math.abs(l.change) === 1 ? "" : "s"} ${l.change > 0 ? "higher" : "lower"} than the Labs snapshot.` : ", the same as the Labs snapshot."}</>}
          {l.status === "not_found" && <>The live check searched <b>{l.keyword}</b> on Google {p.country_iso} and didn't find this URL in the top {p.serp_depth}.
            {l.other_url && <> Another page from the same site is at #{l.other_rank}: <a href={l.other_url} target="_blank" rel="noreferrer noopener">{pathOf(l.other_url)}</a>.</>}</>}
          {l.status === "error" && <>The live check failed: {l.error}</>}
          {l.status === "skipped" && <>No live check: {l.reason}</>}
        </span></div>
      )}
    </>
  );
}
