import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, fmt, followRun, hm, type RunEvent } from "./api";
import { useApp } from "./App";

const min = (iso: string) => new Date(iso).getTime() / 60000;
/** Offsets (minutes from shift start) of whole clock hours, read from the plant-local time string. */
const hourTicks = (startIso: string, span: number) => { const mod = Number(startIso.slice(11, 13)) * 60 + Number(startIso.slice(14, 16)); const out: number[] = []; for (let m = (60 - (mod % 60)) % 60; m <= span; m += 60) out.push(m); return out; };
const isoAt = (baseIso: string, minutes: number) => { const d = new Date(new Date(baseIso).getTime() + minutes * 60000); const p = (n: number) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:00`; };

export function PageHead({ title, right }: { title: string; right?: React.ReactNode }) {
  const { ws, ov } = useApp();
  return (<div className="pagehead"><div><div className="eyebrow">Manufacturing intelligence{ov && !ov.empty ? ` / ${ov.machine.name} · ${ov.shift.key}` : ""}</div><h1>{title}</h1></div>
    <div className="row">{right}<span className="pill"><span aria-hidden="true">●</span>{ws.kind === "demo" ? "Synthetic workspace" : ws.name}</span></div></div>);
}

/** The three headline numbers. All come from the server's OEE calculation over stored records. */
export function Kpis() {
  const { ov } = useApp(); const k = ov.kpi; const r = k.result; const ok = r.status === "ok";
  return (<section className="kpis" aria-label="Shift result">
    <div className="kpi"><strong data-testid="kpi-oee">{ok ? `${r.oee.pct}%` : r.status === "undefined" ? "Undefined" : "No result"}</strong><span>OEE{!ok && r.reasons?.[0] ? ` · ${r.reasons[0]}` : ""}</span></div>
    <div className="kpi"><strong data-testid="kpi-running">{fmt(k.inputs.running_min)} min</strong><span>Running time of {fmt(k.inputs.planned_min)} planned</span></div>
    <div className="kpi"><strong data-testid="kpi-good">{k.inputs.good ?? "–"}</strong><span>Good units of {k.inputs.total ?? "–"}</span></div>
  </section>);
}

export function StaleBanner() {
  const { ov, can } = useApp();
  if (!ov.run || ov.run.current) return null;
  return (<div className="banner" role="status" data-testid="stale-banner"><span><b>Stale.</b> Data changed after the last analysis{ov.draft?.outdated ? ", so the current draft no longer matches it" : ""}. Numbers on this page are live; the saved run and draft are not.</span>
    {can("edit") && <a className="btn sm" href="#/line">Run the analysis again</a>}</div>);
}

export function decisionNote(ov: any): { title: string; text: string } {
  const slots = ov.plan.slots || []; const feas = slots.filter((s: any) => s.feasible); const part = ov.plan.part;
  const gaps = ov.telemetry.sensors.flatMap((s: any) => s.gaps); const an = ov.telemetry.sensors.flatMap((s: any) => s.anomalies);
  let title = "No candidate windows"; let text = ov.plan.blocked || "Add a candidate inspection window to check it against the constraints.";
  if (slots.length) {
    const removed = slots.filter((s: any) => !s.feasible);
    if (!feas.length) { title = "No feasible window"; text = `All ${slots.length} candidate window(s) are blocked. First reason: ${removed[0].violations[0].message}`; }
    else if (removed.length) { title = "Inspection window blocked"; text = `${removed.map((s: any) => `${s.key} (${s.label})`).join(", ")} cannot be used: ${removed[0].violations[0].message} ${feas.map((s: any) => `${s.key} (${s.label})`).join(", ")} remain${feas.length === 1 ? "s" : ""} for review.`; }
    else { title = feas.length === 1 ? "One window open" : `${feas.length} windows open`; text = part?.eta ? `The spare ${part.sku} is due ${hm(part.eta)}, before every candidate window.` : "Every candidate window passes the constraint check."; }
  }
  const obs = [gaps.length ? `a sensor gap (${hm(gaps[0].start)}–${hm(gaps[0].end)})` : "", an.length ? `an anomaly from ${hm(an[0].start)}` : ""].filter(Boolean);
  if (obs.length === 2) text += ` ${obs[0][0].toUpperCase()}${obs[0].slice(1)} and ${obs[1]} are separate observations.`;
  else if (obs.length) text += ` Also recorded: ${obs[0]}.`;
  return { title, text };
}

function Strips() {
  const { ov, setRecord, record } = useApp(); const [table, setTable] = useState(false); const [tip, setTip] = useState<{ x: number; y: number; t: string } | null>(null);
  const t0 = min(ov.shift.start), t1 = min(ov.shift.end), span = Math.max(1, t1 - t0);
  const W = 1000, H = 70, PADL = 0; const sensors = ov.telemetry.sensors; const total = sensors.length * H + 26;
  const X = (m: number) => PADL + ((m - t0) / span) * (W - PADL);
  const hours = hourTicks(ov.shift.start, span).map((m) => t0 + m);
  if (!sensors.length) return <p className="banner info" role="status">This machine has no sensors, so there is no telemetry to show. OEE and planning still work.</p>;
  return (<div>
    <div style={{ position: "relative" }}>
      <svg className="strips" viewBox={`0 0 ${W} ${total}`} role="img" aria-label={`Sensor strips for ${ov.machine.name}: ${sensors.map((s: any) => `${s.key} with ${s.gaps.length} gap(s) and ${s.anomalies.length} anomaly window(s)`).join("; ")}`} onMouseLeave={() => setTip(null)}>
        <defs>
          <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="var(--line-strong)" strokeWidth="2" /></pattern>
          <pattern id="dots" width="7" height="7" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.4" fill="var(--warn)" /></pattern>
        </defs>
        {hours.map((m) => <g key={m}><line x1={X(m)} x2={X(m)} y1={0} y2={total - 22} stroke="var(--line)" /><text x={X(m)} y={total - 6} fontSize="12" textAnchor={X(m) < 20 ? "start" : X(m) > W - 20 ? "end" : "middle"}>{hm(isoAt(ov.shift.start, m - t0))}</text></g>)}
        {sensors.map((s: any, si: number) => {
          const vals: (number | null)[] = s.values || []; const present = vals.filter((v) => v !== null) as number[];
          const lo = Math.min(...present), hi = Math.max(...present), pad = (hi - lo) * 0.12 || 1; const y0 = si * H + 20, h = H - 30;
          const Y = (v: number) => y0 + h - ((v - (lo - pad)) / (hi - lo + 2 * pad)) * h; const step = s.interval_s / 60;
          let d = ""; let pen = false;
          vals.forEach((v, i) => { if (v === null) { pen = false; return; } d += `${pen ? "L" : "M"}${X(t0 + i * step).toFixed(1)} ${Y(v).toFixed(1)}`; pen = true; });
          const sel = record === `sensor:${s.key}`;
          return (<g key={s.key} onMouseMove={(e) => { const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); const mx = ((e.clientX - r.left) / r.width) * W; const i = Math.round(((mx - PADL) / (W - PADL)) * span / step); const v = vals[i]; setTip({ x: e.clientX - r.left, y: (y0 / total) * r.height + 8, t: `${s.key} ${hm(isoAt(ov.shift.start, i * step))}: ${v === null || v === undefined ? "no data" : `${v.toFixed(2)} ${s.unit}`}` }); }}>
            <rect x={0} y={si * H} width={W} height={H - 4} fill={sel ? "var(--accent-wash)" : "transparent"} onClick={() => setRecord(`sensor:${s.key}`)} style={{ cursor: "pointer" }} />
            <text x={4} y={si * H + 12} fontSize="12" fontWeight="600">{s.key} · {s.unit}</text>
            {s.gaps.map((g: any, i: number) => <g key={`g${i}`}><rect x={X(min(g.start))} y={y0 - 4} width={Math.max(2, X(min(g.end)) - X(min(g.start)))} height={h + 8} fill="url(#hatch)" stroke="var(--line-strong)" />
              <text x={X(min(g.end)) + 4} y={y0 + h + 2} fontSize="11" fontWeight="700" style={{ fill: "var(--text)" }}>No data {hm(g.start)}–{hm(g.end)}</text></g>)}
            {s.anomalies.map((a: any, i: number) => <g key={`a${i}`}><rect x={X(min(a.start))} y={y0 - 4} width={Math.max(3, X(min(a.end)) - X(min(a.start)))} height={h + 8} fill="url(#dots)" opacity=".55" stroke="var(--warn)" strokeDasharray="4 3" />
              <text x={X(min(a.start)) + 4} y={y0 - 8} fontSize="11" fontWeight="700" style={{ fill: "var(--warn)" }}>▲ Anomaly from {hm(a.start)}</text></g>)}
            <path d={d} fill="none" stroke={`var(--c${(si % 5) + 1})`} strokeWidth="1.8" strokeLinejoin="round" />
          </g>);
        })}
      </svg>
      {tip && <div className="tip" style={{ left: tip.x, top: tip.y }}>{tip.t}</div>}
    </div>
    <div className="legend"><span><i style={{ background: "repeating-linear-gradient(135deg,var(--line-strong) 0 2px,transparent 2px 6px)" }} />No data (missing telemetry)</span>
      <span><i style={{ background: "radial-gradient(var(--warn) 1.4px,transparent 1.6px) 0 0/6px 6px", borderStyle: "dashed", borderColor: "var(--warn)" }} />▲ Anomaly (scored on present samples only)</span>
      <button className="btn sm ghost" aria-expanded={table} onClick={() => setTable(!table)} data-testid="strip-table-toggle">{table ? "Hide data table" : "View as data table"}</button></div>
    {table && <div className="tablewrap"><table data-testid="strip-table"><caption>Telemetry summary for {ov.machine.name}, {hm(ov.shift.start)}–{hm(ov.shift.end)}. Baseline trained only on samples before {ov.shift.start.replace("T", " ")}.</caption>
      <thead><tr><th>Sensor</th><th className="num">Samples</th><th className="num">Expected</th><th>Missing telemetry</th><th>Anomaly windows</th><th>Fixed-limit alarms</th><th>Baseline</th></tr></thead>
      <tbody>{sensors.map((s: any) => <tr key={s.key}><td>{s.key} ({s.unit})</td><td className="num">{s.samples}</td><td className="num">{s.expected_samples}</td>
        <td>{s.gaps.length ? s.gaps.map((g: any) => `${hm(g.start)}–${hm(g.end)} (${g.minutes} min)`).join(", ") : "none"}</td>
        <td>{s.anomalies.length ? s.anomalies.map((a: any) => `from ${hm(a.start)}, confirmed ${hm(a.confirmed)}, to ${hm(a.end)}`).join("; ") : "none"}</td>
        <td>{s.fixed_limit === null ? "no limit set" : `${s.fixed_alarms.length} at ≥ ${s.fixed_limit} ${s.unit}`}</td><td>{s.baseline_status}</td></tr>)}</tbody></table></div>}
  </div>);
}

function Losses() {
  const { ov } = useApp(); const r = ov.kpi.result; if (r.status !== "ok") return <p className="small">Cycle losses need a defined OEE: {r.reasons?.join("; ")}</p>;
  const planned = ov.kpi.inputs.planned_min; const L = r.losses_min; const good = planned - L.availability - L.performance - L.quality;
  const parts: [string, number, string, string][] = [["Good output", good, "var(--ok)", ""], ["Stopped", L.availability, "var(--bad)", "repeating-linear-gradient(135deg,transparent 0 4px,rgba(0,0,0,.28) 4px 6px)"],
    ["Slow cycles", L.performance, "var(--warn)", "repeating-linear-gradient(90deg,transparent 0 4px,rgba(0,0,0,.28) 4px 6px)"], ["Rejects", L.quality, "var(--info)", "radial-gradient(rgba(0,0,0,.35) 1px,transparent 1.5px) 0 0/5px 5px"]];
  return (<div data-testid="losses"><h4>Cycle losses · {ov.machine.name}</h4>
    <div className="lossbar" role="img" aria-label={parts.map(([n, v]) => `${n} ${fmt(v, 0)} minutes`).join(", ")}>{parts.map(([n, v, c, pat]) => <div key={n} title={`${n}: ${fmt(v)} min`} style={{ flexBasis: `${(v / planned) * 100}%`, background: pat ? `${pat}, ${c}` : c }} />)}</div>
    <div className="legend">{parts.map(([n, v, c, pat]) => <span key={n}><i style={{ background: pat ? `${pat}, ${c}` : c }} />{n} <b style={{ color: "var(--text)" }}>{fmt(v)} min</b></span>)}</div>
    <p className="small" style={{ marginTop: ".3rem" }}>Availability {r.availability.pct}% · performance {r.performance?.pct ?? "n/a"}% · quality {r.quality?.pct ?? "n/a"}%. Cross-check (good × ideal cycle ÷ planned): {r.identity.pct}% {r.cross_check_ok ? "✓ agrees" : "✕ differs"}.</p></div>);
}

/** Shift calendar with candidate windows and one draggable proposal. Dragging only asks the server
 * to check a window; nothing is saved until it is added as a candidate through a previewed action. */
export function Calendar({ compact }: { compact?: boolean }) {
  const { ov, ws, can, toast, reload, record, setRecord } = useApp();
  const t0 = min(ov.shift.start), t1 = min(ov.shift.end), span = Math.max(1, t1 - t0); const STEP = 15, DUR = 60;
  const [start, setStart] = useState<number>(() => Math.min(span - DUR, Math.max(0, Math.round((span * 0.55) / STEP) * STEP)));
  const [verdict, setVerdict] = useState<any>(null); const [busy, setBusy] = useState(false); const [pending, setPending] = useState<any>(null);
  const track = useRef<HTMLDivElement>(null); const drag = useRef<{ dx: number } | null>(null); const seq = useRef(0);
  const pct = (m: number) => `${(m / span) * 100}%`;
  const check = useCallback(async (s: number) => {
    const n = ++seq.current;
    try { const v = await api(`/workspaces/${ws.id}/plan/evaluate`, { body: { machine: ov.machine.key, shift: ov.shift.key, start: isoAt(ov.shift.start, s), end: isoAt(ov.shift.start, s + DUR) } }); if (n === seq.current) setVerdict(v); }
    catch (e: any) { if (n === seq.current) setVerdict({ error: e.detail }); }
  }, [ws.id, ov.machine.key, ov.shift.key, ov.shift.start]);
  useEffect(() => { check(start); }, [ov.input_hash]); // eslint-disable-line
  const move = (s: number, commit: boolean) => { const c = Math.max(0, Math.min(span - DUR, Math.round(s / STEP) * STEP)); setStart(c); setPending(null); if (commit) check(c); return c; };
  const onDown = (e: React.PointerEvent) => { const r = track.current!.getBoundingClientRect(); drag.current = { dx: e.clientX - (r.left + (start / span) * r.width) }; (e.target as HTMLElement).setPointerCapture(e.pointerId); };
  const onMove = (e: React.PointerEvent) => { if (!drag.current) return; const r = track.current!.getBoundingClientRect(); const c = move(((e.clientX - drag.current.dx - r.left) / r.width) * span, false); check(c); };
  const onUp = () => { if (drag.current) { drag.current = null; check(start); } };
  const onKey = (e: React.KeyboardEvent) => { const k: Record<string, number> = { ArrowLeft: -STEP, ArrowRight: STEP, PageDown: -60, PageUp: 60 }; if (e.key in k) { e.preventDefault(); move(start + k[e.key], true); } else if (e.key === "Home") { e.preventDefault(); move(0, true); } else if (e.key === "End") { e.preventDefault(); move(span, true); } };
  const propose = async () => { setBusy(true); try { setPending(await api(`/workspaces/${ws.id}/actions`, { body: { kind: "add_slot", payload: { machine: ov.machine.key, start: isoAt(ov.shift.start, start), end: isoAt(ov.shift.start, start + DUR) } } })); } catch (e: any) { toast(e.detail); } finally { setBusy(false); } };
  const apply = async () => { setBusy(true); try { await api(`/workspaces/${ws.id}/actions/${pending.id}/apply`, { method: "POST" }); setPending(null); toast("Window added as a candidate. Undo is available under Inspection planner."); await reload(); } catch (e: any) { toast(e.detail); setPending(null); } finally { setBusy(false); } };
  const hours = hourTicks(ov.shift.start, span);
  const part = ov.plan.part; const eta = part?.eta ? min(part.eta) - t0 : null; const label = `${hm(isoAt(ov.shift.start, start))}–${hm(isoAt(ov.shift.start, start + DUR))}`;
  const slots = ov.plan.slots || [];
  return (<div data-testid="calendar">
    <div className="row between"><h4>Shift calendar · {hm(ov.shift.start)}–{hm(ov.shift.end)}</h4><span className="small muted">Drag the proposal, or focus it and use ← → (15 min), Page Up/Down (1 h)</span></div>
    <div className="cal" ref={track}>
      {hours.map((m) => <span key={m}><span className="tick" style={{ left: pct(m) }}>{hm(isoAt(ov.shift.start, m))}</span><span className="tickline" style={{ left: pct(m) }} /></span>)}
      {(ov.plan.stops || []).map((s: any, i: number) => <div key={i} className="stop" title={`Stopped ${hm(s.start)}–${hm(s.end)}`} style={{ left: pct(min(s.start) - t0), width: pct(min(s.end) - min(s.start)) }} />)}
      {eta !== null && eta >= 0 && eta <= span && <div className={`eta ${eta > span * 0.6 ? "flip" : ""}`} style={{ left: pct(eta) }}><span>Spare arrives {hm(part.eta)}</span></div>}
      {slots.map((s: any) => { const a = min(s.start) - t0, w = min(s.end) - min(s.start); if (a > span) return null;
        return <button key={s.key} className={`slot ${s.feasible ? "ok" : "bad"}`} aria-pressed={record === `slot:${s.key}`} style={{ left: pct(Math.max(0, a)), width: pct(Math.min(w, span - a)) }} onClick={() => setRecord(`slot:${s.key}`)}
          aria-label={`Window ${s.key} ${s.label}: ${s.feasible ? "feasible" : `blocked, ${s.violations[0].message}`}`} data-testid={`slot-${s.key}`}><span aria-hidden="true">{s.feasible ? "✓" : "✕"}</span>{s.key}</button>; })}
      <div className={`drag ${verdict && verdict.feasible === false ? "bad" : ""}`} role="slider" tabIndex={0} aria-label="Proposed inspection start" aria-valuemin={0} aria-valuemax={span - DUR} aria-valuenow={start}
        aria-valuetext={`${label}, ${verdict?.feasible ? "feasible" : verdict?.violations?.[0]?.message || "checking"}`} style={{ left: pct(start), width: pct(DUR) }}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp} onKeyDown={onKey} data-testid="drag-proposal">⇔ {label}</div>
    </div>
    <div className={`conflict ${verdict?.feasible ? "ok" : ""}`} role="status" aria-live="polite" data-testid="drag-verdict">
      {!verdict ? "Checking the proposal…" : verdict.error ? `Could not check: ${verdict.error}` : verdict.feasible
        ? <><b>✓ {label} is feasible.</b> It costs {fmt(verdict.lost_units)} planned units ({fmt(verdict.lost_minutes)} productive minutes){verdict.technician ? `; technician ${verdict.technician} is free` : ""}.</>
        : <><b>✕ {label} conflicts.</b> {verdict.violations.map((v: any) => v.message).join(" ")}</>}
      {can("edit") && verdict && !verdict.error && !pending && <> <button className="btn sm" onClick={propose} disabled={busy} data-testid="add-slot">Add as candidate…</button></>}
    </div>
    {pending && <div className="diff" data-testid="add-slot-preview"><b>Preview: nothing has changed yet</b>{pending.diff.map((d: any, i: number) => <div key={i}>{d.record}: <ins>{d.to}</ins></div>)}
      <div className="row"><button className="btn sm primary" onClick={apply} disabled={busy}>Apply</button><button className="btn sm" onClick={() => setPending(null)}>Cancel</button></div></div>}
    {!compact && <div className="tablewrap"><table data-testid="schedule-table"><caption>Schedule table: every candidate window with its constraint result (the same data as the calendar).</caption>
      <thead><tr><th>Window</th><th>Time</th><th>Result</th><th>Reason</th><th>Technician</th><th className="num">Planned units lost</th></tr></thead>
      <tbody>{slots.length === 0 && <tr><td colSpan={6} className="muted">No candidate windows yet.</td></tr>}
        {slots.map((s: any) => <tr key={s.key}><td>{s.key}{ov.plan.recommended === s.key && <> <span className="tag info">Recommended</span></>}</td><td className="nowrap">{s.label}</td>
          <td><span className={`tag ${s.feasible ? "ok" : "bad"}`}>{s.feasible ? "✓ Feasible" : "✕ Removed"}</span></td><td>{s.feasible ? "All constraints pass" : s.violations.map((v: any) => v.message).join(" ")}</td>
          <td>{s.technician_name || s.technician || "–"}</td><td className="num">{fmt(s.lost_units)}</td></tr>)}</tbody></table></div>}
  </div>);
}

const ROLE_LABEL: Record<string, string> = { monitor: "Monitor", diagnostic: "Diagnostic assistant", planner: "Planner", quality_reviewer: "Quality reviewer" };

/** Runs the pipeline and shows its real events as they arrive. There is no simulated progress:
 * each row changes only when the server emits the matching event. */
export function RunPanel() {
  const { ws, ov, can, reload, toast, go } = useApp();
  const [run, setRun] = useState<any>(null); const [steps, setSteps] = useState<Record<string, any>>({}); const [busy, setBusy] = useState(false); const [live, setLive] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const follow = useCallback(async (id: string) => {
    abort.current?.abort(); const ac = new AbortController(); abort.current = ac;
    const onEvent = (e: RunEvent) => {
      const s = e.payload?.step;
      if (e.type === "step.started") { setLive(s); setSteps((p) => ({ ...p, [s]: { s: "running", tools: [] } })); }
      else if (e.type === "tool.called") setSteps((p) => ({ ...p, [s]: { ...(p[s] || {}), tools: [...(p[s]?.tools || []), e.payload.tool] } }));
      else if (e.type === "step.completed") { setLive(null); setSteps((p) => ({ ...p, [s]: { ...(p[s] || { tools: [] }), s: e.payload.status === "ok" ? "done" : e.payload.status, summary: e.payload.summary, ms: e.payload.ms } })); }
    };
    try { const status = await followRun(ws.id, id, onEvent, ac.signal); if (status !== "aborted") { const r = await api(`/workspaces/${ws.id}/runs/${id}`); setRun(r); if (r.status === "completed" || r.status === "failed") await reload(); } }
    catch (e: any) { toast(e.detail || "Lost the live connection"); }
  }, [ws.id, reload, toast]);
  useEffect(() => () => abort.current?.abort(), []);
  const busyRef = useRef(false); busyRef.current = busy;
  useEffect(() => { // show the last saved run's steps (stored results, not a replayed animation); forget a run that no longer exists
    if (busyRef.current) return;
    if (!ov.run) { setRun(null); setSteps({}); return; }
    if (run?.id === ov.run.id) return;
    let alive = true;
    api(`/workspaces/${ws.id}/runs/${ov.run.id}`).then((r) => { if (!alive) return; setRun(r); setSteps(Object.fromEntries((r.steps || []).map((s: any) => [s.name, { s: s.output?.status === "ok" ? "done" : s.output?.status, summary: s.output?.summary || s.output?.reason, ms: s.ms, tools: [] }]))); if (["running", "queued"].includes(r.status)) follow(r.id); }).catch(() => undefined);
    return () => { alive = false; };
  }, [ov.run?.id]); // eslint-disable-line
  const start = async (stepMode: boolean) => {
    setBusy(true); busyRef.current = true; setSteps({}); setRun({ status: "running", step_mode: stepMode });
    try { const r = await api(`/workspaces/${ws.id}/runs`, { body: { machine: ov.machine.key, shift: ov.shift.key, step_mode: stepMode }, headers: { "Idempotency-Key": crypto.randomUUID() } }); setRun({ id: r.id, status: "running", step_mode: stepMode }); await follow(r.id); }
    catch (e: any) { toast(e.detail); setRun(null); } finally { setBusy(false); }
  };
  const op = async (name: string) => { setBusy(true); try { await api(`/workspaces/${ws.id}/runs/${run.id}/${name}`, { method: "POST" }); if (name === "cancel") { setRun(await api(`/workspaces/${ws.id}/runs/${run.id}`)); } else await follow(run.id); } catch (e: any) { toast(e.detail); } finally { setBusy(false); } };
  const order = ["monitor", "diagnostic", "planner", "quality_reviewer"]; const st = run?.status;
  return (<div data-testid="run-panel"><div className="row between"><h4>Analysis run</h4>{run && <span className={`tag ${st === "completed" ? (run.result?.state === "partial" ? "warn" : "ok") : st === "failed" ? "bad" : "info"}`} data-testid="run-status">{st === "completed" && run.result?.state === "partial" ? "completed · partial" : st}</span>}</div>
    <ol className="steps" aria-live="polite">{order.map((n) => { const s = steps[n]; return (<li key={n} data-s={s?.s || "pending"} className={live === n ? "live" : ""}>
      <span className="dot" aria-hidden="true">{!s ? "○" : s.s === "running" ? "◐" : s.s === "done" ? "✓" : "!"}</span>
      <span><b>{ROLE_LABEL[n]}</b> <span className="muted">{!s ? "not run" : s.s === "running" ? "working" : s.s === "done" ? "done" : s.s}</span>{s?.ms !== undefined && <span className="muted"> · {fmt(s.ms, 0)} ms</span>}
        {s?.summary && <><br /><span className="small">{s.summary}</span></>}{s?.tools?.length > 0 && <><br /><span className="small mono muted">{s.tools.join(" → ")}</span></>}</span></li>); })}</ol>
    {run?.error && <p className="banner bad" role="alert">{run.error}</p>}
    {run?.result?.blocked?.length > 0 && <p className="banner" role="status">Partial result: {run.result.blocked.map((b: any) => `${ROLE_LABEL[b.step]} blocked (${b.reason})`).join("; ")}</p>}
    {can("edit") ? <div className="row" style={{ marginTop: ".6rem" }}>
      {st === "paused" || st === "interrupted" ? <><button className="btn primary" onClick={() => op(st === "paused" ? "advance" : "resume")} disabled={busy} data-testid="run-advance">{st === "paused" ? "Next step" : "Resume"}</button><button className="btn" onClick={() => op("cancel")} disabled={busy}>Cancel run</button></>
        : <><button className="btn primary" onClick={() => start(false)} disabled={busy || st === "running"} data-testid="run-start">{ov.run ? "Run analysis again" : "Run analysis"}</button>
          <button className="btn" onClick={() => start(true)} disabled={busy || st === "running"} data-testid="run-step">Step through</button></>}
      {run?.id && <a className="btn ghost sm" href={`#/runs/${run.id}`}>Trace</a>}
      {run?.result?.draft_id && ov.run?.current && <button className="btn sm" onClick={() => go("order")} data-testid="open-draft">Open draft</button>}
    </div> : <p className="small">Your role can read results but cannot start a run.</p>}
  </div>);
}

export function LinePage() {
  const { ov, setMachine, openAsk, record } = useApp(); const note = useMemo(() => decisionNote(ov), [ov]);
  const [sugg, setSugg] = useState<string[]>([]); const { ws } = useApp();
  useEffect(() => { let on = true; api(`/workspaces/${ws.id}/ask/suggestions?record=${encodeURIComponent(record || `machine:${ov.machine.key}`)}`).then((r) => on && setSugg(r.questions)).catch(() => undefined); return () => { on = false; }; }, [record, ws.id, ov.machine.key]);
  return (<>
    <PageHead title="Production line" /><StaleBanner /><Kpis />
    <div className="layout">
      <div className="panel">
        <div className="row between"><h2>Shift telemetry</h2><span className="pill">Evidence view</span></div>
        <div className="canvas">
          <div className="lineflow" style={{ ["--n" as any]: ov.line.length }} role="group" aria-label="Production line: select a machine">
            {ov.line.map((m: any) => <button key={m.key} className="node" aria-pressed={m.selected} onClick={() => setMachine(m.key)} data-testid={`machine-${m.key}`}>
              <b>{m.name}</b><span>{String(m.position).padStart(2, "0")}{m.selected ? " / selected" : ""} · OEE {m.oee_pct ? `${m.oee_pct}%` : m.oee_status}</span></button>)}
          </div>
          <Strips />
        </div>
        <div style={{ marginTop: "1rem" }}><Calendar /></div>
        <div style={{ marginTop: "1.2rem" }}><Losses /></div>
      </div>
      <div className="stack">
        <div className="panel"><div className="eyebrow">Decision note</div><h3 style={{ margin: ".5rem 0" }} data-testid="decision-title">{note.title}</h3><p data-testid="decision-text">{note.text}</p>
          <div className="ask"><div className="eyebrow">Ask TITAN</div>{sugg.slice(0, 3).map((q) => <button key={q} className="btn" style={{ justifyContent: "flex-start", textAlign: "left", height: "auto", padding: ".5rem .8rem" }} onClick={() => openAsk(q)} data-testid="ask-suggestion">{q}</button>)}</div></div>
        <div className="panel"><RunPanel /></div>
      </div>
    </div>
  </>);
}
