import { useEffect, useState } from "react";
import { api } from "../api";
import type { CredStatus } from "../types";
import { Alert, Check, Info, Lock } from "./Icons";

type Msg = { kind: "ok" | "err"; text: string } | null;

export default function SettingsPage({ creds, onChange }: { creds: CredStatus | null; onChange: (c: CredStatus) => void }) {
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState<"" | "save" | "test" | "clear">("");
  const [msg, setMsg] = useState<Msg>(null);

  useEffect(() => { if (creds) setLogin(creds.login); }, [creds?.login]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    setBusy("save"); setMsg(null);
    try {
      const c = await api.saveSettings(login, password);
      setPassword(""); onChange(c);
      setMsg({ kind: "ok", text: "Saved on this computer. Press Test connection to check it works." });
    } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); } finally { setBusy(""); }
  };
  const test = async () => {
    setBusy("test"); setMsg(null);
    try {
      const r = await api.testSettings(login, password);
      const bal = r.balance_usd != null ? ` Account balance $${r.balance_usd.toFixed(2)} USD.` : "";
      setMsg({ kind: "ok", text: `Connected as ${r.login}.${bal}${r.mock ? " (Sample data mode: this is a sample answer.)" : ""}` });
    } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); } finally { setBusy(""); }
  };
  const clear = async () => {
    setBusy("clear"); setMsg(null);
    try { const c = await api.clearSettings(); onChange(c); setLogin(c.login); setPassword(""); setMsg({ kind: "ok", text: "Removed the saved login from this computer." }); }
    catch (e) { setMsg({ kind: "err", text: (e as Error).message }); } finally { setBusy(""); }
  };

  const savedHere = creds?.source === "app";
  return (
    <div className="page">
      <section className="settings">
        <div className="card hero">
          <p className="eyebrow">Settings</p>
          <h1>DataForSEO connection</h1>
          <p className="lede">Use the API login and API password from your DataForSEO dashboard. They are not your website sign-in.</p>
          <form className="stackf" onSubmit={(e) => { e.preventDefault(); void save(); }}>
            <div className="f"><label htmlFor="apiLogin">API login</label>
              <input className="in" id="apiLogin" value={login} onChange={(e) => setLogin(e.target.value)} placeholder="you@example.com" autoComplete="username" /></div>
            <div className="f"><label htmlFor="apiPass">API password</label>
              <div className="pw">
                <input className="in" id="apiPass" type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)}
                  placeholder={savedHere ? "Saved. Leave empty to keep it" : "Paste your API password"} autoComplete="current-password" />
                <button type="button" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
              </div></div>
            <div className="note"><Lock />
              <span>Saved only in this app's local data file (<code>data/app.db</code>) on your computer. It is never committed to GitHub and the page never receives the password back.</span></div>
            {creds?.source === "env" && <div className="note"><Info /><span>Using the login from your <code>.env</code> file. Saving here replaces it for this app.</span></div>}
            {creds?.mock && <div className="note"><Info /><span>Sample data mode is on (<code>DATAFORSEO_MOCK=true</code>), so no real calls are made. Set it to false in <code>.env</code> for real data.</span></div>}
            {msg && <div className={`alert ${msg.kind}`}>{msg.kind === "ok" ? <Check /> : <Alert />}<div>{msg.text}</div></div>}
            <div className="row">
              <button className="pill" type="submit" disabled={!!busy || !login.trim()}>{busy === "save" ? <><span className="spin" />Saving…</> : "Save"}</button>
              <button className="ghost" type="button" style={{ height: 46 }} onClick={() => void test()} disabled={!!busy}>{busy === "test" ? "Testing…" : "Test connection"}</button>
              {savedHere && <button className="link" type="button" onClick={() => void clear()} disabled={!!busy}>Remove saved login</button>}
            </div>
          </form>
        </div>
        <div className="card pad">
          <div className="ico"><Info /></div>
          <h3>Where to find these</h3>
          <ul className="list">
            <li><b>1.</b><span>Sign in at <b>app.dataforseo.com</b>.</span></li>
            <li><b>2.</b><span>Open <b>API Access</b>. Copy the API login and the API password shown there.</span></li>
            <li><b>3.</b><span>Paste them here, press <b>Test connection</b>, then <b>Save</b>.</span></li>
          </ul>
          <div className="note" style={{ marginTop: 20 }}>Test connection is free. Each URL costs one Labs Ranked Keywords lookup (a few cents at most), plus one live Google search when Verify live rank is on. The estimate shows before every run.</div>
        </div>
      </section>
    </div>
  );
}
