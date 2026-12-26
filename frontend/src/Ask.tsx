import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useApp } from "./App";

/** Ask panel. Answers are verified statements with evidence links; any change is only proposed and
 * shown as a diff. Opening or re-theming the panel never discards a question being typed. */
export function AskPanel({ initial, onClose }: { initial?: string; onClose: () => void }) {
  const { ws, ov, record, openEvidence, toast, reload, can } = useApp();
  const [q, setQ] = useState(initial || ""); const [busy, setBusy] = useState(false); const [res, setRes] = useState<any>(null); const [err, setErr] = useState(""); const [sugg, setSugg] = useState<string[]>([]);
  const [showTrace, setShowTrace] = useState(false); const input = useRef<HTMLInputElement>(null); const asked = useRef(false);
  const rec = record || (ov && !ov.empty ? `machine:${ov.machine.key}` : null);
  useEffect(() => { input.current?.focus(); const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  useEffect(() => { api(`/workspaces/${ws.id}/ask/suggestions${rec ? `?record=${encodeURIComponent(rec)}` : ""}`).then((r) => setSugg(r.questions)).catch(() => undefined); }, [ws.id, rec]);
  const ask = async (question: string) => {
    if (!question.trim()) return; setBusy(true); setErr(""); setQ(question);
    try { setRes(await api(`/workspaces/${ws.id}/ask`, { body: { question, machine: ov?.machine?.key, shift: ov?.shift?.key, record: rec, draft_id: ov?.draft?.id } })); }
    catch (e: any) { setErr(e.detail); } finally { setBusy(false); }
  };
  useEffect(() => { if (initial && !asked.current) { asked.current = true; ask(initial); } }, []); // eslint-disable-line
  const act = async (id: string, op: string) => { try { await api(`/workspaces/${ws.id}/actions/${id}/${op}`, { method: "POST" }); toast(op === "apply" ? "Applied. Undo is under Inspection planner." : "Discarded."); setRes((r: any) => ({ ...r, proposed: r.proposed.map((p: any) => (p.id === id ? { ...p, status: op === "apply" ? "applied" : "rejected" } : p)) })); await reload(); } catch (e: any) { toast(e.detail); } };
  const who: Record<string, string> = { "deterministic-policy": "Deterministic policy (no model)", model: "Model-selected tools, verified", replay: "Replayed recording (not a live model)" };
  return (<><div className="scrim" onClick={onClose} /><aside className="drawer" role="dialog" aria-modal="true" aria-label="Ask TITAN" data-testid="ask-panel">
    <header><div><div className="eyebrow">Ask TITAN</div><span className="small muted">About {rec ? rec.replace(":", " ") : "this workspace"} · mode {ws.mode}</span></div><button className="btn sm" onClick={onClose}>Close</button></header>
    <div className="body">
      <form className="row" onSubmit={(e) => { e.preventDefault(); ask(q); }}><label className="grow"><span className="sr">Question</span><input ref={input} type="text" style={{ width: "100%" }} maxLength={500} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about this record" data-testid="ask-input" /></label>
        <button className="btn primary" disabled={busy || q.trim().length < 2} data-testid="ask-send">{busy ? "Checking…" : "Ask"}</button></form>
      <div className="stack tight"><span className="small muted">Suggested for this record</span>{sugg.map((s) => <button key={s} className="btn sm" style={{ justifyContent: "flex-start", height: "auto", padding: ".4rem .7rem", textAlign: "left" }} onClick={() => ask(s)} disabled={busy}>{s}</button>)}</div>
      {err && <div className="banner bad" role="alert"><span>{err}</span><button className="btn sm" onClick={() => ask(q)}>Retry</button></div>}
      {res && <div className="stack tight" aria-live="polite" data-testid="ask-result">
        <div className="row"><span className={`tag ${res.investigator === "model" ? "warn" : "plain"}`} data-testid="ask-investigator">{who[res.investigator] || res.investigator}</span>{res.feasible && <span className="tag ok" data-testid="ask-feasible">Feasible: {res.feasible.join(", ") || "none"}</span>}</div>
        {res.notice && <p className="banner" role="status">{res.notice}</p>}
        {res.answer.map((c: any, i: number) => <div className="claim" key={i}><span>{c.text}</span><span className="row">{c.evidence.map((e: string) => <button key={e} className="chip" onClick={() => openEvidence(e)} title="Open the evidence this statement rests on">evidence {e.slice(0, 6)}</button>)}</span></div>)}
        {res.answer.length === 0 && <p className="muted">No statement could be supported by evidence.</p>}
        {res.challenged.length > 0 && <><h4>Challenged by the verifier</h4>{res.challenged.map((c: any, i: number) => <div className="claim chal" key={i} data-testid="ask-challenged"><span><s>{c.text}</s></span><span className="small">Not shown as an answer: {c.reason}.</span></div>)}</>}
        {res.proposed.map((p: any) => <div className="diff" key={p.id} data-testid="ask-proposal"><b>{p.auto_applied ? "Applied automatically (allowlisted, reversible)" : p.status === "proposed" ? "Proposed change: preview only, nothing has changed" : `Change ${p.status}`}</b>
          {p.diff.map((d: any, i: number) => <div key={i}>{d.record} · {d.field}: {d.from && <><del>{d.from}</del> → </>}<ins>{d.to}</ins></div>)}
          {p.status === "proposed" && !p.auto_applied && can("edit") && <div className="row"><button className="btn sm primary" onClick={() => act(p.id, "apply")}>Apply</button><button className="btn sm" onClick={() => act(p.id, "reject")}>Discard</button></div>}</div>)}
        <button className="btn sm ghost" aria-expanded={showTrace} onClick={() => setShowTrace(!showTrace)} data-testid="ask-trace-toggle">{showTrace ? "Hide" : "Show"} how this was answered ({res.tools.length} tool call(s))</button>
        {showTrace && <ol className="steps" data-testid="ask-trace">{res.trace.map((t: any) => <li key={t.seq} data-s="done"><span className="dot">{t.seq}</span><span><span className="tag plain">{t.label}</span> {t.tool && <code>{t.tool}</code>} {t.decision}
          {t.cost?.provider && <><br /><span className="small muted">{t.cost.provider} · {t.cost.model} · {t.cost.input_tokens ?? "?"}+{t.cost.output_tokens ?? "?"} tokens · ${String(t.cost.usd)} · {t.cost.latency_ms} ms</span></>}</span></li>)}</ol>}
        {res.usage?.provider && <p className="small">Model usage: {res.usage.requests} request(s), {res.usage.input_tokens}+{res.usage.output_tokens} tokens, cost {String(res.usage.usd)}, stopped: {res.usage.stopped}.</p>}
        <a className="small" href={`#/runs/${res.run_id}`} onClick={onClose}>Open the saved trace</a>
      </div>}
      <p className="small">TITAN answers from stored records and calculations. It does not control equipment, give repair procedures or estimate remaining life.</p>
    </div></aside></>);
}
