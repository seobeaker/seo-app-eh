import { useEffect, useState } from "react";
import { api } from "../api";
import { fmtDateTime, fmtUsd } from "../lib/lib";
import type { BatchListRow } from "../types";
import { Bars, Star } from "./Icons";

const STATUS: Record<string, { label: string; cls: string }> = {
  running: { label: "Running", cls: "blue" }, cancelled: { label: "Cancelled", cls: "warn" },
  failed: { label: "Failed", cls: "bad" }, interrupted: { label: "Didn't finish", cls: "bad" },
};
const RULE = { volume: "By volume", position: "By position", traffic: "By est. traffic" } as const;

export default function HistoryPage() {
  const [rows, setRows] = useState<BatchListRow[] | null>(null);
  const [q, setQ] = useState("");
  const [confirm, setConfirm] = useState<number | null>(null);
  const [renaming, setRenaming] = useState<{ id: number; text: string } | null>(null);
  const [error, setError] = useState("");

  const load = () => api.list(q.trim()).then((d) => { setRows(d); setError(""); }).catch((e) => setError((e as Error).message));
  useEffect(() => { const t = window.setTimeout(load, 200); return () => window.clearTimeout(t); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  const patch = async (id: number, body: { label?: string; pinned?: boolean }) => {
    try { await api.patch(id, body); void load(); } catch (e) { setError((e as Error).message); }
  };
  const remove = async (id: number) => {
    try { await api.remove(id); setConfirm(null); void load(); } catch (e) { setError((e as Error).message); }
  };
  const saveLabel = () => { if (renaming) { void patch(renaming.id, { label: renaming.text }); setRenaming(null); } };

  return (
    <div className="page">
      <section className="card hero">
        <p className="eyebrow">Past checks</p>
        <h1>Every batch is saved</h1>
        <p className="lede">Open any batch exactly as it was, without calling DataForSEO again. To run the same URLs fresh, open it and
          press Check: the old result stays as its own entry. Everything stays on this computer.</p>
        <div className="hfilters" style={{ gridTemplateColumns: "minmax(0,1fr)" }}>
          <label className="f-q"><span>Search</span>
            <input className="in" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Site, label or market" /></label>
        </div>
      </section>

      {error && <div className="notice w"><div><b>Error:</b> {error}</div></div>}

      <section className="card hlist">
        <div className="hl-head"><span><b>{(rows?.length ?? 0).toLocaleString()}</b> {rows?.length === 1 ? "batch" : "batches"}</span><span className="r">Pinned first, then newest</span></div>
        <div className="tw" style={{ border: 0, borderRadius: 0 }}>
          <table className="ht">
            <thead><tr><th aria-label="Pinned" style={{ width: 36 }} /><th>Batch</th><th>Market</th><th className="num">URLs with keywords</th>
              <th>Top keyword by</th><th className="num">Cost</th><th>Checked</th><th /></tr></thead>
            <tbody>
              {rows && rows.length === 0 && (
                <tr><td colSpan={8} className="hempty"><Bars />{q ? "No past checks match." : "No checks yet. Every batch you run is saved here."}<a href="#run">Check URLs</a></td></tr>
              )}
              {rows?.map((r) => (
                <tr key={r.id}>
                  <td><button className={`pin${r.pinned ? " on" : ""}`} onClick={() => void patch(r.id, { pinned: !r.pinned })}
                    aria-label={r.pinned ? "Unpin" : "Pin"} title={r.pinned ? "Unpin" : "Pin to the top"}><Star on={r.pinned} /></button></td>
                  <td className="hurl">
                    {renaming?.id === r.id ? (
                      <form className="hrename" onSubmit={(e) => { e.preventDefault(); saveLabel(); }}>
                        <input className="in" autoFocus value={renaming.text} maxLength={120} placeholder="Label, e.g. demo pages"
                          onChange={(e) => setRenaming({ id: r.id, text: e.target.value })} onKeyDown={(e) => e.key === "Escape" && setRenaming(null)} />
                        <button className="link">Save</button>
                      </form>
                    ) : (
                      <>
                        <a href={`#run/${r.id}`}>{r.label || r.first_host || `Batch ${r.id}`}</a>
                        {STATUS[r.status] && <span className={`tag ${STATUS[r.status].cls}`}>{STATUS[r.status].label}</span>}
                        <small>{r.label && r.first_host ? `${r.first_host} · ` : ""}{r.url_count} URL{r.url_count === 1 ? "" : "s"}</small>
                      </>
                    )}
                  </td>
                  <td>{r.location_name}<small>{r.language_name}</small></td>
                  <td className="num">{r.status === "running" ? "—" : `${r.ok_count} of ${r.url_count}`}</td>
                  <td>{RULE[r.rule]}<small>{r.live ? "Live rank checked" : "Labs only"}</small></td>
                  <td className="num">{fmtUsd(r.cost)}</td>
                  <td>{fmtDateTime(r.created_at)}</td>
                  <td className="acts">
                    <a className="link" href={`#run/${r.id}`}>Open</a>
                    <button className="link muted" onClick={() => setRenaming({ id: r.id, text: r.label })}>Rename</button>
                    {confirm === r.id
                      ? <><button className="link danger" onClick={() => void remove(r.id)}>Delete for good</button><button className="link" onClick={() => setConfirm(null)}>Keep</button></>
                      : <button className="link danger" disabled={r.status === "running"} onClick={() => setConfirm(r.id)}>Delete</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
