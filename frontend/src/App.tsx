import { useEffect, useState } from "react";
import { api } from "./api";
import HistoryPage from "./components/HistoryPage";
import { Bars, Flask, Gear, History, Moon } from "./components/Icons";
import RunPage from "./components/RunPage";
import SettingsPage from "./components/SettingsPage";
import type { CredStatus, Health, Market } from "./types";

type Route = { view: "run"; id: number | null } | { view: "history" } | { view: "settings" };

function parseHash(): Route {
  const h = window.location.hash.slice(1);
  if (h === "history") return { view: "history" };
  if (h === "settings") return { view: "settings" };
  const m = h.match(/^run\/(\d+)$/);
  return { view: "run", id: m ? Number(m[1]) : null };
}

function initialTheme(): "light" | "dark" {
  try {
    const t = localStorage.getItem("sl-theme");
    if (t === "light" || t === "dark") return t;
  } catch { /* storage blocked */ }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export default function App() {
  const [theme, setTheme] = useState(initialTheme);
  const [health, setHealth] = useState<Health | null>(null);
  const [markets, setMarkets] = useState<Market[] | null>(null);
  const [marketsError, setMarketsError] = useState("");
  const [creds, setCreds] = useState<CredStatus | null>(null);
  const [route, setRoute] = useState<Route>(parseHash);
  const [lastId, setLastId] = useState<number | null>(null);

  // Same light / dark switch as the other Search Lab apps (shared localStorage key).
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("sl-theme", theme); } catch { /* ignore */ }
  }, [theme]);

  const load = () => {
    api.health().then(setHealth).catch(() => setHealth(null));
    api.settings().then(setCreds).catch(() => setCreds(null));
    setMarketsError("");
    api.markets().then(setMarkets).catch((e) => setMarketsError((e as Error).message));
  };
  useEffect(load, []);

  useEffect(() => {
    const on = () => { setRoute(parseHash()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  useEffect(() => { if (route.view === "run" && route.id != null) setLastId(route.id); }, [route]);

  return (
    <>
      <nav className="rail" aria-label="Main">
        <div className="logo" title="Search Lab"><Flask /></div>
        <a href={lastId != null ? `#run/${lastId}` : "#run"} className={route.view === "run" ? "on" : ""} data-tip="URL rankings" aria-label="URL rankings"><Bars /></a>
        <a href="#history" className={route.view === "history" ? "on" : ""} data-tip="Past checks" aria-label="Past checks"><History /></a>
        <a href="#settings" className={route.view === "settings" ? "on" : ""} data-tip="DataForSEO settings" aria-label="DataForSEO settings"><Gear /></a>
        <div className="spacer" />
        <div className="avatar">D</div>
      </nav>
      <div className="main" id="top">
        <header className="top">
          <div className="brand">SEARCH LAB<span className="hide-sm">URL Rankings</span></div>
          <div className="topr">
            {health?.mock && <span className="tag mockbadge" title="DATAFORSEO_MOCK=true: sample data, no API calls, no cost">Mock data</span>}
            <span className="chip hide-sm">Data <b>DataForSEO Labs</b> · SERP API optional</span>
            <button className="iconbtn" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} title="Switch light / dark" aria-label="Switch light or dark theme"><Moon /></button>
          </div>
        </header>
        {route.view === "history" && <HistoryPage />}
        {route.view === "settings" && <SettingsPage creds={creds} health={health} onCap={() => api.health().then(setHealth).catch(() => undefined)} onChange={(c) => { setCreds(c); if (c.password_set && !markets) load(); else api.health().then(setHealth).catch(() => undefined); }} />}
        {route.view === "run" && <RunPage onRefresh={() => api.health().then(setHealth).catch(() => undefined)} health={health} markets={markets} marketsError={marketsError} openId={route.id} />}
      </div>
    </>
  );
}
