import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, session } from "./api";
import { AskPanel } from "./Ask";
import { LinePage } from "./LinePage";
import { EvidencePage, ImportPage, PlannerPage, ReviewsPage, RunsPage, SettingsPage, WorkOrderPage } from "./pages";
import { applyTheme, DEFAULT_THEME, loadLocal } from "./theme/apply";
import { ThemeDrawer } from "./theme/Studio";
import { PRESETS, type ThemeSettings, validateTheme } from "./theme/tokens";

export interface AppCtx {
  me: any; ws: any; ov: any; loading: boolean; error: ApiError | null;
  machine: string | null; setMachine: (m: string) => void;
  record: string | null; setRecord: (r: string | null) => void;
  reload: () => Promise<void>; toast: (msg: string) => void; can: (cap: "edit" | "review" | "admin" | "export") => boolean;
  openEvidence: (id: string) => void; openAsk: (q?: string) => void;
  theme: ThemeSettings; setTheme: (t: ThemeSettings, opts?: { preview?: boolean }) => void; themeSaved: ThemeSettings;
  presenter: boolean; setSession: (token: string | null) => void; go: (route: string) => void; route: string;
}
const Ctx = createContext<AppCtx>(null as any);
export const useApp = () => useContext(Ctx);

const CAPS: Record<string, string[]> = { edit: ["admin", "planner"], review: ["admin", "operator"], admin: ["admin"], export: ["admin", "planner", "operator"] };
const NAV: [string, string][] = [["line", "Production line"], ["planner", "Inspection planner"], ["order", "Work order"], ["import", "Import"], ["runs", "Runs"],
  ["evidence", "Evidence"], ["reviews", "Review history"], ["settings", "Settings"]];

export function Logo({ size = 30 }: { size?: number }) {
  // Original mark: a shift bar with one reserved window.
  return (<svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true"><path d="M3 8h26M3 24h26" stroke="currentColor" strokeWidth="2.4" fill="none" />
    <rect x="11" y="8" width="10" height="16" fill="currentColor" /><path d="M6 13v6M26 13v6" stroke="currentColor" strokeWidth="2.4" /></svg>);
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null; ref.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey); return () => { window.removeEventListener("keydown", onKey); prev?.focus?.(); };
  }, [onClose]);
  return (<><div className="scrim" onClick={onClose} /><div className="dialog" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
    <div className="row between"><h2>{title}</h2><button className="btn sm" onClick={onClose}>Close</button></div>{children}</div></>);
}

function EvidenceDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { ws } = useApp(); const [f, setF] = useState<any>(null); const [err, setErr] = useState("");
  useEffect(() => { api(`/workspaces/${ws.id}/evidence/${id}`).then(setF).catch((e) => setErr(e.status === 404 ? "This evidence record is not available to you." : e.detail)); }, [id, ws.id]);
  return (<Dialog title="Evidence record" onClose={onClose}>
    {err && <p className="banner bad">{err}</p>}
    {!f && !err && <div className="stack tight" aria-busy="true"><div className="skel" /><div className="skel" /></div>}
    {f && <div className="stack tight" style={{ marginTop: "1rem" }}>
      <div className="row"><KindTag kind={f.kind} /><b>{f.type}</b><span className="muted small">{f.subject} · {f.created_at.replace("T", " ")}</span></div>
      <p className="small">Source: <code>{f.source?.function || f.source?.actor}</code>{f.source?.role ? ` · role ${f.source.role}` : ""}</p>
      <pre>{JSON.stringify(f.value, null, 2)}</pre><p className="small mono">id {f.id} · run {f.run_id}</p></div>}
  </Dialog>);
}

export function KindTag({ kind }: { kind: string }) {
  const map: Record<string, [string, string]> = { observed: ["info", "Observed"], calculated: ["plain", "Calculated"], suggested: ["warn", "Suggested"], decision: ["ok", "Human decision"] };
  const [cls, label] = map[kind] || ["plain", kind];
  return <span className={`tag ${cls}`}>{label}</span>;
}

function Landing({ onToken }: { onToken: (t: string) => void }) {
  const [busy, setBusy] = useState(false); const [err, setErr] = useState(""); const [mode, setMode] = useState<"login" | "register">("login");
  const [form, setForm] = useState({ email: "", password: "", display_name: "", workspace_name: "My plant" });
  const demo = async () => { setBusy(true); setErr(""); try { onToken((await api("/demo/start", { method: "POST" })).token); } catch (e: any) { setErr(e.detail); setBusy(false); } };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { onToken((await api(mode === "login" ? "/auth/login" : "/auth/register", { body: mode === "login" ? { email: form.email, password: form.password } : form })).token); }
    catch (x: any) { setErr(x.detail); setBusy(false); }
  };
  return (<main><div className="hero">
    <div className="brand" style={{ fontSize: "1.3rem" }}><Logo size={38} />TITAN</div>
    <div className="stack tight"><div className="eyebrow">Manufacturing intelligence</div>
      <h1>Schedule the inspection without hiding what the downtime costs.</h1>
      <p style={{ maxWidth: "62ch", fontSize: "1.05rem" }}>TITAN lines up anomaly evidence, production commitments, technician availability and spare stock, and shows which inspection window still works when a part is late. Decision support only: it never controls equipment.</p></div>
    {err && <div className="banner bad" role="alert">{err}<button className="btn sm" onClick={() => setErr("")}>Dismiss</button></div>}
    <div className="cols">
      <div className="panel stack"><h2>Try the demo</h2><p>Opens an isolated workspace with synthetic data: one shift, a sensor outage, a later anomaly, and a spare you can delay.</p>
        <button className="btn primary" onClick={demo} disabled={busy} data-testid="demo-start">{busy ? "Preparing workspace…" : "Open the demo workspace"}</button>
        <p className="small">Nothing in the demo is real plant data. The workspace is deleted after 24 hours.</p></div>
      <form className="panel stack" onSubmit={submit}><h2>{mode === "login" ? "Sign in" : "Create a workspace"}</h2>
        <p>{mode === "login" ? "Your own workspace starts empty. No sample records are ever added to it." : "You get an empty workspace and import your own data."}</p>
        {mode === "register" && <label className="field">Your name<input type="text" required maxLength={80} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></label>}
        <label className="field">Email<input type="email" required autoComplete="username" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
        <label className="field">Password{mode === "register" ? " (10 characters or more)" : ""}<input type="password" required minLength={mode === "register" ? 10 : 1} autoComplete={mode === "login" ? "current-password" : "new-password"} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>
        <div className="row"><button className="btn primary" disabled={busy}>{mode === "login" ? "Sign in" : "Create workspace"}</button>
          <button type="button" className="btn ghost" onClick={() => setMode(mode === "login" ? "register" : "login")}>{mode === "login" ? "Create an account" : "I have an account"}</button></div></form>
    </div></div></main>);
}

export default function App() {
  const [token, setToken] = useState<string | null>(session.token);
  const [me, setMe] = useState<any>(null); const [wsId, setWsId] = useState<string | null>(null);
  const [ov, setOv] = useState<any>(null); const [loading, setLoading] = useState(false); const [error, setError] = useState<ApiError | null>(null);
  const [machine, setMachineState] = useState<string | null>(null); const [record, setRecord] = useState<string | null>(null);
  const [route, setRoute] = useState(() => location.hash.replace(/^#\/?/, "") || "line");
  const [toastMsg, setToastMsg] = useState(""); const [evidence, setEvidence] = useState<string | null>(null);
  const [ask, setAsk] = useState<{ open: boolean; q?: string; n: number }>({ open: false, n: 0 });
  const [presenter, setPresenter] = useState(false); const [themeOpen, setThemeOpen] = useState(false);
  const [themeSaved, setThemeSaved] = useState<ThemeSettings>(() => loadLocal() || DEFAULT_THEME);
  const [theme, setThemeState] = useState<ThemeSettings>(themeSaved);
  const machineRef = useRef<string | null>(null); machineRef.current = machine;
  const ws = useMemo(() => me?.workspaces?.find((w: any) => w.id === wsId) || null, [me, wsId]);

  useEffect(() => { const f = () => setRoute(location.hash.replace(/^#\/?/, "") || "line"); window.addEventListener("hashchange", f); return () => window.removeEventListener("hashchange", f); }, []);
  const go = useCallback((r: string) => { location.hash = `/${r}`; }, []);
  const toast = useCallback((m: string) => { setToastMsg(m); window.setTimeout(() => setToastMsg((c) => (c === m ? "" : c)), 4500); }, []);

  // theme: personal choice > workspace default > product default. Preview applies without saving.
  const setTheme = useCallback((t: ThemeSettings, opts?: { preview?: boolean }) => {
    setThemeState(t); applyTheme(t, !opts?.preview);
    if (!opts?.preview) { setThemeSaved(t); if (session.token) api("/prefs/theme", { method: "PUT", body: t }).catch(() => undefined); }
  }, []);
  useEffect(() => { applyTheme(theme, false); }, []); // eslint-disable-line
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: light)"); const f = () => applyTheme(theme, false);
    mq.addEventListener?.("change", f); return () => mq.removeEventListener?.("change", f);
  }, [theme]);

  const setSession = useCallback((t: string | null) => { session.set(t); setToken(t); if (!t) { setMe(null); setOv(null); setWsId(null); } }, []);
  useEffect(() => {
    if (!token) return; let live = true;
    api("/me").then((m) => {
      if (!live) return; setMe(m); setWsId((cur) => (m.workspaces.some((w: any) => w.id === cur) ? cur : m.workspaces[0]?.id || null));
      const personal = validateTheme(m.theme); const wsDefault = validateTheme(m.workspaces[0]?.theme_default);
      if (personal.ok) { setThemeState(personal.theme); setThemeSaved(personal.theme); applyTheme(personal.theme, true); }
      else if (!loadLocal() && wsDefault.ok) { setThemeState(wsDefault.theme); setThemeSaved(wsDefault.theme); applyTheme(wsDefault.theme, false); }
    }).catch((e) => { if (e.status === 401) setSession(null); else setError(e); });
    return () => { live = false; };
  }, [token, setSession]);

  const reload = useCallback(async () => {
    if (!wsId) return; setLoading(true);
    try {
      const m = machineRef.current; const data = await api(`/workspaces/${wsId}/overview${m ? `?machine=${encodeURIComponent(m)}` : ""}`);
      setOv(data); setError(null); if (!data.empty && !machineRef.current) setMachineState(data.machine.key);
      setMe((prev: any) => prev && { ...prev, workspaces: prev.workspaces.map((w: any) => (w.id === wsId ? { ...w, ...data.workspace } : w)) });
    } catch (e: any) { if (e.status === 401) setSession(null); else setError(e); } finally { setLoading(false); }
  }, [wsId, setSession]);
  useEffect(() => { setOv(null); setMachineState(null); machineRef.current = null; reload(); }, [wsId]); // eslint-disable-line
  const role = ws?.role; const firstRole = useRef(true);
  useEffect(() => { if (firstRole.current) { firstRole.current = false; return; } reload(); }, [presenter, role]); // eslint-disable-line
  const setMachine = useCallback((m: string) => { setMachineState(m); machineRef.current = m; setRecord(`machine:${m}`); reload(); }, [reload]);
  const can = useCallback((cap: string) => !!ws && CAPS[cap].includes(ws.role), [ws]);

  const persona = async (role: string) => {
    try { const r = await api(`/workspaces/${wsId}/demo/persona`, { body: { role } }); session.set(r.token); setToken(r.token); toast(`Now acting as ${r.display_name}`); }
    catch (e: any) { toast(e.detail); }
  };
  const togglePresenter = () => { session.presenter = !presenter; setPresenter(!presenter); toast(!presenter ? "Presenter view: names, supplier and cost are hidden by the server" : "Presenter view off"); };

  if (!token) return <Landing onToken={setSession} />;
  if (!me || !ws) return (<main><div className="panel empty" aria-busy="true">{error ? <><h2>Cannot load your account</h2><p>{error.detail}</p><button className="btn" onClick={() => location.reload()}>Retry</button></> : <><div className="skel" style={{ width: "40%" }} /><div className="skel" style={{ width: "60%" }} /><span className="sr">Loading</span></>}</div></main>);

  const ctx: AppCtx = { me, ws, ov, loading, error, machine, setMachine, record, setRecord, reload, toast, can: can as any, openEvidence: setEvidence,
    openAsk: (q) => setAsk((a) => ({ open: true, q, n: a.n + 1 })), theme, setTheme, themeSaved, presenter, setSession, go, route };
  const page = route.split("/")[0];
  const redacted = presenter || ["viewer", "presenter"].includes(ws.role);
  return (<Ctx.Provider value={ctx}>
    <a className="skip" href="#main">Skip to content</a>
    <header className="top">
      <a className="brand" href="#/line" aria-label="TITAN home"><Logo />TITAN</a>
      <nav className="main" aria-label="Main">{NAV.map(([k, label]) => <a key={k} href={`#/${k}`} aria-current={page === k ? "page" : undefined}>{label}</a>)}</nav>
      <div className="tools">
        {me.workspaces.length > 1 && <label><span className="sr">Workspace</span><select value={ws.id} onChange={(e) => setWsId(e.target.value)}>{me.workspaces.map((w: any) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></label>}
        {ws.kind === "demo" && me.user.is_demo && <label><span className="sr">Demo persona</span><select value={ws.role} onChange={(e) => persona(e.target.value)} data-testid="persona">
          <option value="planner">Planner</option><option value="operator">Qualified operator</option><option value="presenter">Presenter guest</option><option value="admin">Admin</option></select></label>}
        <button className={`btn sm ${presenter ? "on" : ""}`} aria-pressed={presenter} onClick={togglePresenter} data-testid="presenter-toggle">Presenter</button>
        <button className="btn sm" onClick={() => ctx.openAsk()} data-testid="ask-open">Ask</button>
        <label><span className="sr">Appearance preset</span><select value={theme.preset} onChange={(e) => setTheme({ ...theme, preset: e.target.value as any })} data-testid="preset-select">{PRESETS.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <button className="btn sm" onClick={() => setThemeOpen(true)} data-testid="theme-open">Appearance</button>
        <button className="btn sm ghost" onClick={() => api("/auth/logout", { method: "POST" }).finally(() => setSession(null))}>Sign out</button>
      </div>
    </header>
    <main id="main" tabIndex={-1}>
      {error && <div className={`banner ${error.status === 0 ? "bad" : ""}`} role="alert"><span><b>{error.status === 0 ? "Offline. " : error.status === 403 ? "Not allowed. " : ""}</b>{error.detail}</span><button className="btn sm" onClick={reload}>Retry</button></div>}
      {redacted && <div className="banner info" role="status"><span><b>Presenter view.</b> Technician names, supplier, cost and customer are removed by the server before they reach this screen.</span></div>}
      {!ov && !error && <div className="panel stack" aria-busy="true"><div className="skel" style={{ width: "30%" }} /><div className="skel" /><div className="skel" style={{ width: "80%" }} /><span className="sr">Loading workspace</span></div>}
      {ov && (ov.empty && !["import", "settings"].includes(page)
        ? <div className="panel empty"><div className="eyebrow">Empty workspace</div><h2>No plant data yet</h2><p>{ov.reason} Your workspace is never filled with sample records.</p>
            {can("edit") ? <a className="btn primary" href="#/import">Import data</a> : <p>Ask a planner or admin to import data.</p>}</div>
        : page === "planner" ? <PlannerPage /> : page === "order" ? <WorkOrderPage /> : page === "import" ? <ImportPage /> : page === "runs" ? <RunsPage />
        : page === "evidence" ? <EvidencePage /> : page === "reviews" ? <ReviewsPage /> : page === "settings" ? <SettingsPage /> : <LinePage />)}
      <footer className="foot"><span>{ws.name} · {ws.kind === "demo" ? "synthetic data" : "workspace"} · mode {ws.mode}</span><span>Decision support only · never controls equipment</span></footer>
    </main>
    {ask.open && <AskPanel key={ask.n} initial={ask.q} onClose={() => setAsk((a) => ({ ...a, open: false }))} />}
    {themeOpen && <ThemeDrawer onClose={() => setThemeOpen(false)} />}
    {evidence && <EvidenceDialog id={evidence} onClose={() => setEvidence(null)} />}
    {toastMsg && <div className="toast" role="status" aria-live="polite">{toastMsg}</div>}
  </Ctx.Provider>);
}
