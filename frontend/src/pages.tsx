import { useCallback, useEffect, useState } from "react";
import { api, download, fmt, hm } from "./api";
import { KindTag, useApp } from "./App";
import { Calendar, decisionNote, Kpis, PageHead, RunPanel, StaleBanner } from "./LinePage";
import { Studio } from "./theme/Studio";

function useLoad<T = any>(path: string | null, deps: any[] = []): { data: T | null; err: string; denied: boolean; reload: () => void; loading: boolean } {
  const [data, setData] = useState<T | null>(null); const [err, setErr] = useState(""); const [denied, setDenied] = useState(false); const [loading, setLoading] = useState(false); const [n, setN] = useState(0);
  useEffect(() => { if (!path) return; let on = true; setLoading(true);
    api(path).then((d) => { if (on) { setData(d); setErr(""); setDenied(false); } }).catch((e) => { if (on) { setErr(e.detail); setDenied(e.status === 403); } }).finally(() => on && setLoading(false));
    return () => { on = false; }; }, [path, n, ...deps]); // eslint-disable-line
  return { data, err, denied, loading, reload: () => setN((x) => x + 1) };
}
function State({ s, empty, children }: { s: { data: any; err: string; denied: boolean; reload: () => void; loading: boolean }; empty?: string; children: React.ReactNode }) {
  if (s.denied) return <div className="panel empty"><div className="eyebrow">Denied</div><p>{s.err}</p></div>;
  if (s.err) return <div className="banner bad" role="alert"><span>{s.err}</span><button className="btn sm" onClick={s.reload}>Retry</button></div>;
  if (!s.data) return <div className="stack tight" aria-busy="true"><div className="skel" /><div className="skel" style={{ width: "70%" }} /><span className="sr">Loading</span></div>;
  if (empty && Array.isArray(s.data) && s.data.length === 0) return <p className="muted">{empty}</p>;
  return <>{children}</>;
}
function ActionPreview({ a, onDone }: { a: any; onDone: () => void }) {
  const { ws, toast, reload } = useApp(); const [busy, setBusy] = useState(false);
  const op = async (name: string) => { setBusy(true); try { await api(`/workspaces/${ws.id}/actions/${a.id}/${name}`, { method: "POST" }); toast(name === "apply" ? "Applied. You can undo it below." : name === "undo" ? "Undone." : "Discarded."); await reload(); } catch (e: any) { toast(e.detail); } finally { setBusy(false); onDone(); } };
  return (<div className="diff" data-testid="action-preview"><div className="row between"><b>{a.kind === "set_part_eta" ? "Change spare arrival" : a.kind === "select_slot" ? "Change the draft's window" : "Add a candidate window"}</b>
    <span className={`tag ${a.status === "applied" ? "ok" : a.status === "proposed" ? "info" : "plain"}`}>{a.status === "proposed" ? "preview · not applied" : a.status}</span></div>
    {a.diff.map((d: any, i: number) => <div key={i}>{d.record} · {d.field}: {d.from && <><del>{d.from}</del> → </>}<ins>{d.to}</ins></div>)}
    <div className="row">{a.status === "proposed" && <><button className="btn sm primary" onClick={() => op("apply")} disabled={busy} data-testid="action-apply">Apply</button><button className="btn sm" onClick={() => op("reject")} disabled={busy}>Discard</button></>}
      {a.can_undo && <button className="btn sm" onClick={() => op("undo")} disabled={busy} data-testid="action-undo">Undo</button>}</div></div>);
}

// ---- Inspection planner -----------------------------------------------------------------------------
export function PlannerPage() {
  const { ov, ws, can, toast, reload } = useApp(); const plan = ov.plan; const part = plan.part; const note = decisionNote(ov);
  const [eta, setEta] = useState(""); const [pending, setPending] = useState<any>(null); const acts = useLoad<any[]>(`/workspaces/${ws.id}/actions`, [ov.input_hash]);
  const script = ws.demo_script; const [sc, setSc] = useState<string>(() => (script ? JSON.stringify(script, null, 1) : "")); const [busy, setBusy] = useState(false);
  useEffect(() => { if (!eta) setEta(script?.part_eta?.[1] && part && !part.delayed ? script.part_eta[1] : part?.eta ? hm(part.eta) : ""); }, [part?.eta]); // eslint-disable-line
  const preview = async () => { try { setPending(await api(`/workspaces/${ws.id}/actions`, { body: { kind: "set_part_eta", payload: { sku: part.sku, eta: `${ov.shift.start.slice(0, 10)}T${eta}:00` } } })); } catch (e: any) { toast(e.detail); } };
  const reset = async (custom: boolean) => { setBusy(true); try { const body = custom ? { scenario: JSON.parse(sc) } : {}; await api(`/workspaces/${ws.id}/demo/reset`, { body }); toast(custom ? "Demo rebuilt from your inputs." : "Demo reset to the default case."); setPending(null); await reload(); acts.reload(); } catch (e: any) { toast(e instanceof SyntaxError ? "The inputs are not valid JSON." : e.detail); } finally { setBusy(false); } };
  const gaps = ov.telemetry.sensors.flatMap((s: any) => s.gaps.map((g: any) => ({ ...g, sensor: s.key }))); const an = ov.telemetry.sensors.flatMap((s: any) => s.anomalies.map((a: any) => ({ ...a, sensor: s.key })));
  const rows = (part ? 1 : 0) + plan.slots.length + gaps.length + an.length;
  return (<><PageHead title="Inspection planner" /><StaleBanner /><Kpis />
    <div className="layout"><div className="panel">
      <div className="row between"><h2>Constraints and windows</h2><span className="pill">{rows} records</span></div>
      <div className="tablewrap"><table data-testid="planner-table"><caption>What changed, and what it does to each candidate window. “Original” is the state before the latest change to the spare.</caption>
        <thead><tr><th>Constraint</th><th>Original</th><th>Updated</th><th>Decision</th></tr></thead><tbody>
          {part && <tr><td>Spare arrival · {part.sku}</td><td>{part.known ? hm(part.previous_eta || part.eta) : "not in inventory"}</td><td>{part.known ? (part.previous_eta ? hm(part.eta) : "no change") : "unknown"}</td>
            <td><span className={`tag ${part.delayed ? "warn" : part.known ? "ok" : "bad"}`}>{part.delayed ? "Delayed" : part.known ? (part.previous_eta ? "Changed" : "On time") : "Missing"}</span></td></tr>}
          {plan.slots.map((s: any) => <tr key={s.key}><td>Window {s.key}</td><td className="nowrap">{s.label}{s.before ? ` · ${s.before.feasible ? "feasible" : "blocked"}` : ""}</td>
            <td>{s.feasible ? "All constraints pass" : s.violations.map((v: any) => v.message).join(" ")}</td><td><span className={`tag ${s.feasible ? "ok" : "bad"}`}>{s.feasible ? (plan.recommended === s.key ? "✓ Review (recommended)" : "✓ Review") : "✕ Remove"}</span></td></tr>)}
          {gaps.map((g: any, i: number) => <tr key={`g${i}`}><td>Sensor gap · {g.sensor}</td><td className="nowrap">{hm(g.start)}–{hm(g.end)}</td><td>Unknown: no data, not an anomaly</td><td><span className="tag plain">Preserve</span></td></tr>)}
          {an.map((a: any, i: number) => <tr key={`a${i}`}><td>Anomaly · {a.sensor}</td><td className="nowrap">from {hm(a.start)}</td><td>Confirmed {hm(a.confirmed)}, until {hm(a.end)}</td><td><span className="tag warn">▲ Inspect</span></td></tr>)}
          {rows === 0 && <tr><td colSpan={4} className="muted">Nothing to plan yet.</td></tr>}</tbody></table></div>
      <div style={{ marginTop: "1.2rem" }}><Calendar /></div>
    </div>
    <div className="stack">
      <div className="panel"><div className="eyebrow">Decision note</div><h3 style={{ margin: ".5rem 0" }}>{note.title}</h3><p>{note.text}</p>
        {plan.slots.map((s: any) => <div className="kv" key={s.key}><span>Window {s.key} · {s.label}</span><b>{s.feasible ? "Review" : "Remove"}</b></div>)}
        {plan.commitments.map((c: any) => <div className="kv" key={c.key}><span>Commitment {c.key}</span><b>{c.units_due} units by {hm(c.due_at)}</b></div>)}</div>
      {part?.known && <div className="panel stack tight" data-testid="assumption"><div className="eyebrow">Editable assumption</div><h4>When does the spare arrive?</h4>
        <p className="small">Change the arrival time to see which windows survive. You get a preview first; the change is recorded as its own import batch and can be undone.</p>
        {can("edit") ? <div className="row"><label className="field">Arrival time<input type="time" value={eta} onChange={(e) => { setEta(e.target.value); setPending(null); }} data-testid="eta-input" /></label>
          <button className="btn" onClick={preview} disabled={!eta} style={{ alignSelf: "end" }} data-testid="eta-preview">Preview change</button></div> : <p className="small">Your role cannot change assumptions.</p>}
        {pending && <ActionPreview a={pending} onDone={() => { setPending(null); acts.reload(); }} />}
        {(acts.data || []).filter((a) => a.can_undo).slice(0, 3).map((a) => <ActionPreview key={a.id} a={a} onDone={acts.reload} />)}</div>}
      <div className="panel"><RunPanel /></div>
      {ws.kind === "demo" && can("edit") && <div className="panel stack tight" data-testid="scenario"><div className="eyebrow">Demo inputs</div><h4>Try different inputs</h4>
        <p className="small">These are inputs only. The data is regenerated and goes through the same import and calculation code as an upload.</p>
        <label className="field">Scenario (JSON)<textarea value={sc} onChange={(e) => setSc(e.target.value)} rows={9} spellCheck={false} data-testid="scenario-input" /></label>
        <div className="row"><button className="btn" onClick={() => reset(true)} disabled={busy} data-testid="scenario-apply">Rebuild with these inputs</button><button className="btn" onClick={() => reset(false)} disabled={busy} data-testid="demo-reset">Reset demo</button></div></div>}
    </div></div></>);
}

// ---- Work order ----------------------------------------------------------------------------------------
export function WorkOrderPage() {
  const { ov, ws, can, toast, reload, openEvidence, me } = useApp(); const id = ov.draft?.id;
  const s = useLoad<any>(id ? `/workspaces/${ws.id}/drafts/${id}` : null, [ov.input_hash, ov.draft?.status, ws.role]); const d = s.data; const [notes, setNotes] = useState<string | null>(null); const [note, setNote] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => { setNotes(null); }, [id]);
  const act = async (fn: () => Promise<any>, ok: string) => { setBusy(true); try { await fn(); toast(ok); await reload(); s.reload(); } catch (e: any) { toast(e.detail); s.reload(); } finally { setBusy(false); } };
  const exp = async (f: string) => { try { toast(`Downloaded ${await download(`/workspaces/${ws.id}/drafts/${id}/export?format=${f}`, `titan_work_order.${f}`)}`); } catch (e: any) { toast(e.detail); } };
  const b = d?.body; const tagCls: Record<string, string> = { draft: "info", submitted: "warn", approved: "ok", rejected: "bad", stale: "bad" };
  return (<><PageHead title="Work order" /><StaleBanner /><Kpis />
    <div className="layout"><div className="panel">
      <div className="row between"><h2>Work order</h2>{d && <span className={`tag ${tagCls[d.status]}`} data-testid="draft-status">{d.status === "draft" ? "Draft · internal" : d.status === "stale" ? "Stale · inputs changed" : d.status}</span>}</div>
      {!id ? <div className="empty"><p>No draft yet. Run the analysis on the Production line page; the quality reviewer step prepares a draft inspection request.</p><a className="btn primary" href="#/line">Go to Production line</a></div>
        : <State s={s}>{d && <>
          {(d.outdated || d.status === "stale") && <div className="banner bad" role="alert" data-testid="draft-stale"><span><b>This request no longer matches the data.</b> {d.approvals.some((a: any) => !a.valid) ? "Its approval was invalidated. " : ""}Run the analysis again to prepare a new one. Export is blocked.</span></div>}
          <div className="sheet" data-testid="draft-sheet"><div className="row between"><div className="eyebrow">{d.label}</div><span className="small mono muted">fingerprint {d.input_hash}</span></div>
            <h3 style={{ margin: ".4rem 0" }}>{b.title}</h3><p>{b.boundary}</p>
            <div className="kv"><span>Proposed window</span><b data-testid="draft-window">{b.window ? `${b.window.key} · ${b.window.label}` : "None feasible"}</b></div>
            {b.window && <><div className="kv"><span>Technician</span><b>{b.window.technician_name || b.window.technician || "–"}</b></div>
              <div className="kv"><span>Planned output lost</span><b>{fmt(b.window.lost_units)} units · {fmt(b.window.lost_minutes)} min</b></div></>}
            {b.removed_windows.map((r: any) => <div className="kv" key={r.key}><span>Removed · {r.key} {r.label}</span><b style={{ color: "var(--bad)" }}>{r.reasons[0]}</b></div>)}
            {b.part && <div className="kv"><span>Spare {b.part.sku}</span><b>{b.part.known ? `arrives ${hm(b.part.eta)}${b.part.previous_eta ? ` (was ${hm(b.part.previous_eta)})` : ""}` : "not in inventory"}{b.part.supplier ? ` · ${b.part.supplier}` : ""}</b></div>}
            {b.oee?.status === "ok" && <div className="kv"><span>OEE (cross-check {b.oee_check?.agree ? "agrees" : "n/a"})</span><b>{b.oee.oee.pct}%</b></div>}
            {b.oee && b.oee.status !== "ok" && <div className="kv"><span>OEE</span><b>{b.oee.status}</b></div>}
            <h4 style={{ marginTop: "1rem" }}>Observations (kept separate)</h4>
            {b.missing_telemetry.map((g: any, i: number) => <div className="kv" key={`g${i}`}><span><span className="tag plain">No data</span> {g.sensor} {hm(g.start)}–{hm(g.end)}</span><button className="chip" onClick={() => openEvidence(g.evidence)}>evidence</button></div>)}
            {b.anomalies.map((a: any, i: number) => <div className="kv" key={`a${i}`}><span><span className="tag warn">▲ Anomaly</span> {a.sensor} from {hm(a.start)}</span><button className="chip" onClick={() => openEvidence(a.evidence)}>evidence</button></div>)}
            {b.findings.map((f: any, i: number) => <div className="kv" key={`f${i}`}><span className="small">{f.statement}</span><span className="row">{f.evidence.map((e: string) => <button key={e} className="chip" onClick={() => openEvidence(e)}>{e.slice(0, 6)}</button>)}</span></div>)}
            {!b.missing_telemetry.length && !b.anomalies.length && <p className="small">No telemetry gap or anomaly recorded.</p>}
            <h4 style={{ marginTop: "1rem" }}>Evidence by role</h4>
            <div className="row" data-testid="draft-evidence">{Object.entries(b.evidence || {}).map(([role, ids]: any) => <span key={role} className="row small"><span className="muted">{role}</span>{ids.map((e: string) => <button key={e} className="chip" onClick={() => openEvidence(e)} title="Open evidence record">{e.slice(0, 6)}</button>)}</span>)}</div>
          </div>
          <div className="stack tight" style={{ marginTop: "1rem" }}>
            <label className="field">Notes for the reviewer<textarea style={{ fontFamily: "inherit" }} rows={2} value={notes ?? d.notes} disabled={d.status !== "draft" || !can("edit")} onChange={(e) => setNotes(e.target.value)} data-testid="draft-notes" /></label>
            <div className="row">
              {can("edit") && d.status === "draft" && <><button className="btn" disabled={busy || notes === null} onClick={() => act(() => api(`/workspaces/${ws.id}/drafts/${id}`, { method: "PATCH", body: { notes: notes ?? "" } }), "Notes saved")}>Save notes</button>
                <button className="btn primary" disabled={busy || d.outdated || !d.window_feasible} onClick={() => act(() => api(`/workspaces/${ws.id}/drafts/${id}/submit`, { method: "POST" }), "Sent to a qualified operator for review")} data-testid="draft-submit">Send for review</button></>}
              {d.status === "submitted" && (can("review") ? <><label className="field grow">Review note<input type="text" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} /></label>
                <button className="btn primary" disabled={busy} onClick={() => act(() => api(`/workspaces/${ws.id}/drafts/${id}/review`, { body: { decision: "approved", note } }), "Approved")} data-testid="draft-approve">Approve</button>
                <button className="btn" disabled={busy} onClick={() => act(() => api(`/workspaces/${ws.id}/drafts/${id}/review`, { body: { decision: "rejected", note } }), "Rejected")} data-testid="draft-reject">Reject</button></>
                : <p className="small" data-testid="await-review">Waiting for a qualified operator. {ws.kind === "demo" && me.user.is_demo ? "In the demo, switch the persona to “Qualified operator” in the header to review it." : "Your role cannot review."}</p>)}
            </div>
            <div className="row" data-testid="exports"><span className="small muted">Export the proposed order{d.redacted ? " (redacted for your role)" : ""}:</span>{["html", "csv", "json"].map((f) => <button key={f} className="btn sm" onClick={() => exp(f)} disabled={d.outdated || d.status === "stale"} data-testid={`export-${f}`}>{f.toUpperCase()}</button>)}</div>
          </div>
          <h4 style={{ marginTop: "1.2rem" }}>Review state</h4>
          {d.approvals.length === 0 ? <p className="small">No human decision recorded yet. Model suggestions and human review are stored separately.</p>
            : d.approvals.map((a: any) => <div className="kv" key={a.id}><span><span className={`tag ${a.valid ? (a.decision === "approved" ? "ok" : "bad") : "plain"}`}>{a.valid ? a.decision : `${a.decision} · no longer valid`}</span> {a.reviewer_name} · {a.created_at.replace("T", " ")}{a.note ? ` · “${a.note}”` : ""}</span>
              <b className="small">{a.valid ? `bound to ${a.input_hash}, expires ${a.expires_at.replace("T", " ")}` : a.invalid_reason}</b></div>)}
        </>}</State>}
    </div>
    <div className="panel"><Studio compact /></div></div></>);
}

// ---- Import -------------------------------------------------------------------------------------------------
export function ImportPage() {
  const { ws, can, toast, reload } = useApp(); const meta = useLoad<any>("/meta"); const list = useLoad<any[]>(`/workspaces/${ws.id}/imports`);
  const [dataset, setDataset] = useState("equipment"); const [content, setContent] = useState(""); const [filename, setFilename] = useState("pasted.csv"); const [batch, setBatch] = useState<any>(null); const [busy, setBusy] = useState(false); const [filter, setFilter] = useState("");
  const open = useCallback(async (id: string, f = filter) => { try { setBatch(await api(`/workspaces/${ws.id}/imports/${id}${f ? `?status=${f}` : ""}`)); } catch (e: any) { toast(e.detail); } }, [ws.id, filter, toast]);
  const file = async (f?: File) => { if (!f) return; if (f.size > (meta.data?.limits.max_upload_bytes || 5e6)) { toast("That file is larger than the upload limit."); return; } setFilename(f.name); setContent(await f.text()); };
  const preview = async () => { setBusy(true); try { const b = await api(`/workspaces/${ws.id}/imports/preview`, { body: { dataset, filename, content } }); await open(b.id, ""); setFilter(""); list.reload(); } catch (e: any) { toast(e.detail); } finally { setBusy(false); } };
  const op = async (name: string) => { setBusy(true); try { await api(`/workspaces/${ws.id}/imports/${batch.id}/${name}`, { method: "POST" }); toast(name === "commit" ? "Committed." : name === "revert" ? "Reverted: derived rows removed, original kept." : "Reprocessed."); await open(batch.id); list.reload(); await reload(); } catch (e: any) { toast(e.detail); } finally { setBusy(false); } };
  const fix = async (row: any) => { const col = window.prompt(`Line ${row.line}: ${row.reason}\nField to correct:`, Object.keys(row.raw)[0]); if (!col) return; const val = window.prompt(`New value for ${col}:`, String((row.corrected || row.raw)[col] ?? "")); if (val === null) return;
    try { await api(`/workspaces/${ws.id}/imports/${batch.id}/rows/${row.id}`, { method: "PATCH", body: { values: { [col]: val } } }); await open(batch.id); } catch (e: any) { toast(e.detail); } };
  const spec = meta.data?.datasets.find((x: any) => x.name === dataset);
  return (<><PageHead title="Import" />
    <div className="layout"><div className="panel stack">
      <h2>Bring in plant data</h2>
      {!can("edit") ? <p className="banner" role="status">Your role can see import history but cannot import.</p> : <>
        <p>Upload CSV or JSON. Nothing is written until you commit; every rejected row says why. Import in this order: {(meta.data?.import_order || []).join(" → ")}.</p>
        <div className="row"><label className="field">Dataset<select value={dataset} onChange={(e) => setDataset(e.target.value)} data-testid="import-dataset">{(meta.data?.datasets || []).map((x: any) => <option key={x.name} value={x.name}>{x.name} · {x.description}</option>)}</select></label>
          <label className="field">File<input type="file" accept=".csv,.json,text/csv,application/json" onChange={(e) => file(e.target.files?.[0])} /></label></div>
        {spec && <p className="small">Columns: <code>{spec.columns.join(", ")}</code>. Times are plant-local ISO without an offset.</p>}
        <label className="field">Content<textarea rows={6} value={content} onChange={(e) => setContent(e.target.value)} placeholder="Paste CSV here or choose a file" spellCheck={false} data-testid="import-content" /></label>
        <div className="row"><button className="btn primary" onClick={preview} disabled={busy || !content.trim()} data-testid="import-preview">Preview</button>
          <span className="small muted">Need sample files? Synthetic CSVs: {(meta.data?.import_order || []).map((n: string) => <button key={n} className="chip" style={{ marginRight: 4 }} onClick={() => download(`/synthetic/${n}.csv`, `${n}.csv`).catch((e) => toast(e.detail))}>{n}</button>)}</span></div></>}
      {batch && <div data-testid="import-batch"><div className="row between"><h4>{batch.filename} · {batch.dataset}</h4><span className={`tag ${batch.status === "committed" ? "ok" : batch.status === "reverted" ? "plain" : "info"}`}>{batch.status}</span></div>
        <p className="small" data-testid="import-stats">{batch.stats.rows} rows: {batch.stats.accepted} accepted, {batch.stats.rejected} rejected, {batch.stats.duplicate} duplicate, {batch.stats.corrected} corrected · sha256 <span className="mono">{batch.sha256.slice(0, 12)}</span> · source {batch.source}</p>
        <div className="row"><div className="seg" role="group" aria-label="Filter rows">{["", "rejected", "duplicate", "accepted"].map((f) => <button key={f} aria-pressed={filter === f} onClick={() => { setFilter(f); open(batch.id, f); }}>{f || "all"}</button>)}</div>
          {can("edit") && <>{batch.status !== "committed" && <button className="btn sm primary" onClick={() => op("commit")} disabled={busy || batch.stats.accepted === 0} data-testid="import-commit">Commit {batch.stats.accepted} rows</button>}
            {batch.status === "committed" && <button className="btn sm" onClick={() => op("revert")} disabled={busy}>Revert</button>}
            {batch.status !== "previewed" && <button className="btn sm" onClick={() => op("reprocess")} disabled={busy}>Reprocess</button>}
            <button className="btn sm ghost" onClick={() => download(`/workspaces/${ws.id}/imports/${batch.id}/original`, batch.filename).catch((e) => toast(e.detail))}>Original file</button></>}</div>
        <div className="tablewrap"><table><caption>First {batch.rows.length} rows (rejected first).</caption><thead><tr><th className="num">Line</th><th>Status</th><th>Reason</th><th>Row as received</th><th /></tr></thead>
          <tbody>{batch.rows.map((r: any) => <tr key={r.id}><td className="num">{r.line}</td><td><span className={`tag ${r.status === "accepted" ? "ok" : r.status === "rejected" ? "bad" : "plain"}`}>{r.status}</span></td><td>{r.reason || "–"}{r.corrected && <> <span className="tag info">corrected</span></>}</td>
            <td className="small mono" style={{ wordBreak: "break-all" }}>{JSON.stringify(r.corrected || r.raw)}</td><td>{can("edit") && batch.status !== "committed" && r.status === "rejected" && <button className="btn sm" onClick={() => fix(r)}>Correct</button>}</td></tr>)}</tbody></table></div></div>}
    </div>
    <div className="panel"><h2>Import history</h2><State s={list} empty="No imports yet.">{(list.data || []).map((b) => <div className="kv" key={b.id}><span><button className="chip" onClick={() => open(b.id)}>{b.dataset}</button> <span className="small muted">{b.source} · {b.stats.accepted}/{b.stats.rows}</span></span><b className="small">{b.status}</b></div>)}</State></div></div></>);
}

// ---- Runs ------------------------------------------------------------------------------------------------------
export function RunsPage() {
  const { ws, route, toast, can, openEvidence, go } = useApp(); const sel = route.split("/")[1] || null; const list = useLoad<any[]>(`/workspaces/${ws.id}/runs`, [sel]);
  const run = useLoad<any>(sel ? `/workspaces/${ws.id}/runs/${sel}` : null); const trace = useLoad<any>(sel ? `/workspaces/${ws.id}/runs/${sel}/trace` : null);
  const replay = async () => { try { const r = await api(`/workspaces/${ws.id}/runs/${sel}/replay`, { method: "POST" }); toast(r.inputs_unchanged ? "Replayed on unchanged inputs." : "Replayed: the inputs have changed since the original run."); go(`runs/${r.id}`); } catch (e: any) { toast(e.detail); } };
  return (<><PageHead title="Saved runs" />
    <div className="layout"><div className="panel">{!sel ? <div className="empty"><p>Select a run to see its steps, tools, evidence and timing.</p></div> : <State s={run}>{run.data && <>
      <div className="row between"><h2>Run {run.data.id.slice(0, 8)}</h2><span className="row"><span className="tag info">{run.data.kind}</span><span className="tag plain">{run.data.status}</span><span className="tag plain">mode {run.data.mode}</span></span></div>
      <p className="small">Started {run.data.created_at.replace("T", " ")} · fingerprint <span className="mono">{run.data.input_hash}</span>{run.data.replay_of ? ` · replay of ${run.data.replay_of.slice(0, 8)}` : ""}{run.data.params?.question ? ` · “${run.data.params.question}”` : ""}</p>
      {run.data.error && <p className="banner bad">{run.data.error}</p>}
      {can("edit") && run.data.kind === "pipeline" && <div className="row"><button className="btn sm" onClick={replay}>Replay on current data</button></div>}
      {(run.data.steps || []).map((s: any) => <div className="kv" key={s.name}><span><b>{s.seq}. {s.name}</b> <span className={`tag ${s.output?.status === "ok" ? "ok" : "warn"}`}>{s.output?.status}</span> <span className="small muted">{s.output?.summary || s.output?.reason}</span></span><span className="small">{fmt(s.ms, 1)} ms</span></div>)}
      <h4 style={{ marginTop: "1rem" }}>Trace</h4><p className="small">One row per decision. Labels say who decided: a fixed workflow, the deterministic policy, a model, a replayed recording, or the verifier. Hidden reasoning is never stored.</p>
      <State s={trace}><div className="tablewrap"><table data-testid="trace-table"><thead><tr><th className="num">#</th><th>Role</th><th>Decided by</th><th>Decision</th><th>Tool</th><th>Parameters</th><th>Result</th><th>Evidence</th><th className="num">ms</th><th>Cost</th></tr></thead>
        <tbody>{(trace.data?.trace || []).map((t: any) => <tr key={t.seq}><td className="num">{t.seq}</td><td>{t.role}</td><td><span className={`tag ${t.label === "model" ? "warn" : t.label === "verifier" ? "ok" : "plain"}`}>{t.label}</span></td><td>{t.decision}</td><td className="mono small">{t.tool || "–"}</td>
          <td className="mono small">{Object.keys(t.params || {}).length ? JSON.stringify(t.params) : "–"}</td><td className="mono small">{JSON.stringify(t.result).slice(0, 140)}</td><td>{t.evidence.map((e: string) => <button key={e} className="chip" onClick={() => openEvidence(e)}>{e.slice(0, 6)}</button>)}</td>
          <td className="num">{fmt(t.ms, 1)}</td><td className="small">{t.cost?.provider ? `${t.cost.input_tokens ?? "?"}+${t.cost.output_tokens ?? "?"} tok · $${t.cost.usd}` : "$0 · no model"}</td></tr>)}</tbody></table></div></State></>}</State>}</div>
    <div className="panel"><h2>History</h2><State s={list} empty="No runs yet.">{(list.data || []).map((r) => <div className="kv" key={r.id}><span><a href={`#/runs/${r.id}`} aria-current={sel === r.id ? "true" : undefined}>{r.kind === "ask" ? "Ask" : "Analysis"} · {r.created_at.slice(11, 19)}</a><br /><span className="small muted">{r.kind === "ask" ? r.params.question : `${r.params.machine} · ${r.result?.feasible?.length ?? "?"} feasible`}</span></span><b className="small">{r.status}</b></div>)}</State></div></div></>);
}

// ---- Evidence ---------------------------------------------------------------------------------------------------
export function EvidencePage() {
  const { ws, openEvidence } = useApp(); const [kind, setKind] = useState(""); const s = useLoad<any[]>(`/workspaces/${ws.id}/evidence${kind ? `?kind=${kind}` : ""}`);
  return (<><PageHead title="Evidence" /><div className="panel">
    <div className="row between"><h2>What was observed, calculated, suggested and decided</h2><div className="seg" role="group" aria-label="Filter by kind">{["", "observed", "calculated", "suggested", "decision"].map((k) => <button key={k} aria-pressed={kind === k} onClick={() => setKind(k)}>{k || "all"}</button>)}</div></div>
    <p className="small">Each record keeps its kind for good: an observed fact is never mixed with a calculated result, a model or statistical suggestion, or a human decision.</p>
    <State s={s} empty="No evidence yet. Run the analysis or ask a question."><div className="tablewrap"><table data-testid="evidence-table"><thead><tr><th>Kind</th><th>Type</th><th>Subject</th><th>Source</th><th>Recorded</th><th /></tr></thead>
      <tbody>{(s.data || []).map((f) => <tr key={f.id}><td><KindTag kind={f.kind} /></td><td className="mono small">{f.type}</td><td>{f.subject}</td><td className="mono small">{f.source?.function || f.source?.actor}</td><td className="small">{f.created_at.replace("T", " ")}</td>
        <td><button className="chip" onClick={() => openEvidence(f.id)}>open</button></td></tr>)}</tbody></table></div></State></div></>);
}

// ---- Review history ------------------------------------------------------------------------------------------------
export function ReviewsPage() {
  const { ws } = useApp(); const s = useLoad<any>(`/workspaces/${ws.id}/reviews`, [ws.role]);
  return (<><PageHead title="Review history" /><div className="layout"><div className="panel"><h2>Human decisions</h2><State s={s}>
    {s.data?.approvals.length === 0 && <p className="muted">No reviews yet.</p>}
    <div className="tablewrap"><table><thead><tr><th>Decision</th><th>Reviewer</th><th>When</th><th>Bound to</th><th>Standing</th><th>Note</th></tr></thead><tbody>{(s.data?.approvals || []).map((a: any) => <tr key={a.id}><td><span className={`tag ${a.decision === "approved" ? "ok" : "bad"}`}>{a.decision}</span></td><td>{a.reviewer_name}</td>
      <td className="small">{a.created_at.replace("T", " ")}</td><td className="mono small">{a.input_hash}</td><td>{a.valid ? `valid until ${a.expires_at.replace("T", " ")}` : <span className="tag plain">{a.invalid_reason}</span>}</td><td>{a.note || "–"}</td></tr>)}</tbody></table></div></State></div>
    <div className="panel"><h2>Activity log</h2><State s={s}>{!s.data?.audit_visible ? <p className="muted">The activity log is not shown to your role.</p> : (s.data?.audit || []).slice(0, 40).map((x: any) => <div className="kv" key={x.id}><span className="small"><b>{x.action}</b> · {x.reviewer_name}</span><span className="small muted">{x.ts.slice(11, 19)}</span></div>)}</State></div></div></>);
}

// ---- Settings -------------------------------------------------------------------------------------------------------
export function SettingsPage() {
  const { ws, can, toast, reload, theme } = useApp(); const meta = useLoad<any>("/meta"); const stats = useLoad<any>(`/workspaces/${ws.id}/stats`, [ws.data_version]); const members = useLoad<any[]>(can("admin") ? `/workspaces/${ws.id}/members` : null);
  const patch = async (body: any, ok: string) => { try { const r = await api(`/workspaces/${ws.id}`, { method: "PATCH", body }); toast(r.recheck ? `${ok} Rechecked ${r.recheck.drafts_rechecked} draft(s); ${r.recheck.pending_marked_stale} pending change(s) marked stale.` : ok); await reload(); } catch (e: any) { toast(e.detail); } };
  const p = meta.data?.provider;
  return (<><PageHead title="Settings" /><div className="layout"><div className="stack">
    <div className="panel stack tight" data-testid="modes"><h2>How TITAN works in this workspace</h2>
      {meta.data && Object.entries(meta.data.modes).map(([k, text]: any) => <label key={k} className="row" style={{ alignItems: "flex-start", padding: ".5rem", border: "1px solid var(--line)", borderRadius: "var(--radius-sm)" }}>
        <input type="radio" name="mode" checked={ws.mode === k} disabled={!can("edit")} onChange={() => patch({ mode: k }, `Mode set to ${k}.`)} data-testid={`mode-${k}`} style={{ marginTop: ".3rem" }} />
        <span className="grow"><b>{k === "bounded" ? "Bounded automation" : k[0].toUpperCase() + k.slice(1)}</b>{ws.mode === k && <> <span className="tag ok">current</span></>}<br /><span className="small muted">{text}</span>
          {k !== "offline" && p && !p.configured && <><br /><span className="tag warn">Model unavailable: {p.detail}</span> <span className="small muted">Questions are answered by the deterministic policy instead.</span></>}</span></label>)}
      <p className="small">Switching mode keeps completed runs and drafts, and rechecks every pending change against current data.</p></div>
    <div className="panel stack tight"><h2>Model provider</h2>{p && <><div className="kv"><span>Provider</span><b>{p.provider}{p.model ? ` · ${p.model}` : ""}</b></div><div className="kv"><span>Status</span><b>{p.configured ? `configured (${p.label})` : "not configured"}</b></div>
      <div className="kv"><span>Live call verified in this build</span><b>No</b></div>{p.configured && <div className="kv"><span>Price</span><b>{p.price} · ceiling {p.token_ceiling} tokens / ${p.cost_ceiling_usd}</b></div>}</>}
      <p className="small">Keys are read from the server environment and never sent to this page. An unknown price is shown as unknown, not as zero.</p>
      <label className="row"><input type="checkbox" checked={!!ws.policy.allow_model_data} disabled={!can("admin")} onChange={(e) => patch({ policy: { ...ws.policy, allow_model_data: e.target.checked } }, "Policy saved.")} />Allow this workspace's data to be sent to the configured model</label>
      <label className="row"><input type="checkbox" checked={(ws.policy.auto_apply || []).includes("select_slot")} disabled={!can("admin")} onChange={(e) => patch({ policy: { ...ws.policy, auto_apply: e.target.checked ? ["select_slot"] : [] } }, "Policy saved.")} />Bounded automation may change a draft's window (reversible, internal)</label>
      {!can("admin") && <p className="small">Only an admin can change policy.</p>}</div>
    {can("admin") && <div className="panel stack tight"><h2>Members and workspace default</h2><State s={members}>{(members.data || []).map((u) => <div className="kv" key={u.id}><span>{u.display_name}</span><b>{u.role}</b></div>)}</State>
      <button className="btn" onClick={() => patch({ theme_default: theme }, "Workspace default appearance saved.")}>Use my current appearance as the workspace default</button><p className="small">A person's own choice always wins over the workspace default.</p></div>}
    <div className="panel stack tight"><h2>Data in this workspace</h2><State s={stats}>{stats.data && <><div className="kv"><span>Sensor readings</span><b>{fmt(stats.data.readings)}</b></div><div className="kv"><span>Import batches</span><b>{stats.data.batches}</b></div><div className="kv"><span>Runs · evidence records</span><b>{stats.data.runs} · {stats.data.facts}</b></div><p className="small">{stats.data.retention}</p></>}</State></div>
  </div><div className="panel"><Studio /></div></div></>);
}
