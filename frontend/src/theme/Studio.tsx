import { useEffect, useRef, useState } from "react";
import { useApp } from "../App";
import { resolveMode } from "./apply";
import { accentOutcome, contrastReport, DEFAULT_THEME, derive, HEX, PRESETS, type ThemeSettings, validateTheme } from "./tokens";

function Seg<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (<div className="stack tight"><span className="small muted" id={`seg-${label}`}>{label}</span><div className="seg" role="group" aria-labelledby={`seg-${label}`}>
    {options.map(([v, text]) => <button key={v} aria-pressed={value === v} onClick={() => onChange(v)} data-testid={`theme-${label.toLowerCase().replace(/\s+/g, "-")}-${v}`}>{text}</button>)}</div></div>);
}

/** Live appearance studio. Changes preview immediately; "Save" makes them personal and persistent.
 * Because a theme is only CSS variables on <html>, nothing on the page is re-mounted. */
export function Studio({ compact }: { compact?: boolean }) {
  const { theme, setTheme, themeSaved, toast } = useApp(); const [hist, setHist] = useState<ThemeSettings[]>([]); const [accent, setAccent] = useState(theme.accent || ""); const file = useRef<HTMLInputElement>(null);
  const dirty = JSON.stringify(theme) !== JSON.stringify(themeSaved);
  const change = (patch: Partial<ThemeSettings>) => { setHist((h) => [...h.slice(-19), theme]); setTheme({ ...theme, ...patch }, { preview: true }); };
  useEffect(() => { setAccent(theme.accent || ""); }, [theme.accent]);
  const mode = resolveMode(theme); const tokens = derive(theme, mode); const worst = contrastReport(tokens).reduce((a, b) => (b.ratio / b.min < a.ratio / a.min ? b : a));
  const acc = accentOutcome(theme, mode);
  const applyAccent = (v: string) => { setAccent(v); if (v === "") change({ accent: null }); else if (HEX.test(v)) change({ accent: v.toUpperCase() }); };
  const exportJson = () => { const blob = new Blob([JSON.stringify(theme, null, 2)], { type: "application/json" }); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "titan-theme.json"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1500); };
  const importJson = async (f?: File) => { if (!f) return; if (f.size > 4096) { toast("That file is too large to be a theme."); return; }
    try { const v = validateTheme(JSON.parse(await f.text())); if (!v.ok) { toast(`Theme not imported: ${v.error}`); return; } setHist((h) => [...h, theme]); setTheme(v.theme, { preview: true }); toast("Theme loaded as a preview. Save to keep it."); } catch { toast("Theme not imported: the file is not valid JSON."); } finally { if (file.current) file.current.value = ""; } };
  return (<div className="stack" data-testid="studio">
    <div><div className="eyebrow">Appearance studio</div><h3 style={{ margin: ".4rem 0" }} data-testid="studio-preset-name">{PRESETS.find((p) => p.id === theme.preset)!.name}</h3>
      <p className="small">{PRESETS.find((p) => p.id === theme.preset)!.note}. Applies to every screen; your open work stays as it is.</p></div>
    <div className="themes" role="group" aria-label="Preset">{PRESETS.map((p) => { const t = derive({ ...theme, preset: p.id, accent: null }, mode);
      return <button key={p.id} className={`btn swatch ${theme.preset === p.id ? "on" : ""}`} aria-pressed={theme.preset === p.id} onClick={() => change({ preset: p.id })} data-testid={`preset-${p.id}`}>
        <span className="pal" aria-hidden="true">{[t["--bg"], t["--surface"], t["--text"], t["--accent"]].map((c, i) => <i key={i} style={{ background: c }} />)}</span>{p.name}</button>; })}</div>
    <Seg label="Mode" value={theme.mode} options={[["system", "System"], ["light", "Light"], ["dark", "Dark"]]} onChange={(v) => change({ mode: v })} />
    {!compact && <>
      <Seg label="Contrast" value={theme.contrast} options={[["normal", "Normal"], ["high", "High"]]} onChange={(v) => change({ contrast: v })} />
      <Seg label="Density" value={theme.density} options={[["compact", "Compact"], ["comfortable", "Comfortable"], ["spacious", "Spacious"]]} onChange={(v) => change({ density: v })} />
      <Seg label="Motion" value={theme.motion} options={[["system", "System"], ["full", "Full"], ["reduced", "Reduced"], ["off", "Off"]]} onChange={(v) => change({ motion: v })} />
      <label className="field">Type size · {Math.round(theme.fontScale * 100)}%<input type="range" min={0.85} max={1.4} step={0.05} value={theme.fontScale} onChange={(e) => change({ fontScale: Number(e.target.value) })} data-testid="theme-fontscale" /></label>
      <div className="stack tight"><label className="field">Custom accent (hex, optional)<span className="row"><input type="text" value={accent} placeholder="#2949B5" maxLength={7} onChange={(e) => applyAccent(e.target.value.trim())} aria-describedby="accent-help" data-testid="theme-accent" style={{ width: "8rem" }} />
        <span aria-hidden="true" style={{ width: "2rem", height: "2rem", background: tokens["--accent"], border: "1px solid var(--line-strong)", borderRadius: "var(--radius-sm)" }} />{theme.accent && <button type="button" className="btn sm" onClick={() => applyAccent("")}>Clear</button>}</span></label>
        <span id="accent-help" className="small" data-testid="accent-help">{accent && !HEX.test(accent) ? "Not a colour yet: use six hex digits, like #2949B5." : acc.adjusted ? `Adjusted to ${acc.used} so text in this colour stays readable (4.5:1).` : theme.accent ? "Used as entered." : "Using the preset's accent."}</span></div>
      <p className="small" data-testid="contrast-readout">Lowest contrast in this variant: {worst.pair.replace(/--/g, "")} at {worst.ratio.toFixed(2)}:1 (needs {worst.min}:1). {worst.ratio >= worst.min ? "✓ passes" : "✕ fails"}</p>
      <div className="canvas" aria-label="Preview of chart colours, status and code"><div className="row">{[1, 2, 3, 4, 5].map((i) => <span key={i} style={{ width: "2.2rem", height: "1.2rem", background: `var(--c${i})` }} title={`Chart colour ${i}`} />)}
        <span className="tag ok">✓ ok</span><span className="tag warn">▲ warn</span><span className="tag bad">✕ blocked</span><span className="tag info">info</span><code>code 12:00→15:00</code></div></div></>}
    <div className="row"><button className="btn primary" disabled={!dirty} onClick={() => { setTheme(theme); setHist([]); toast("Appearance saved for you."); }} data-testid="theme-save">Save</button>
      <button className="btn" disabled={!hist.length} onClick={() => { const prev = hist[hist.length - 1]; setHist(hist.slice(0, -1)); setTheme(prev, { preview: true }); }} data-testid="theme-undo">Undo</button>
      <button className="btn" disabled={!dirty} onClick={() => { setHist([]); setTheme(themeSaved, { preview: true }); }} data-testid="theme-cancel">Discard preview</button>
      <button className="btn" onClick={() => { setHist((h) => [...h, theme]); setTheme(DEFAULT_THEME, { preview: true }); }} data-testid="theme-reset">Reset to default</button></div>
    {dirty && <p className="small" role="status" data-testid="theme-dirty">Previewing. Not saved yet: a reload brings back your saved appearance.</p>}
    {!compact && <div className="row"><button className="btn sm" onClick={exportJson} data-testid="theme-export">Export JSON</button><button className="btn sm" onClick={() => file.current?.click()}>Import JSON</button>
      <input ref={file} type="file" accept="application/json,.json" className="sr" aria-label="Import theme JSON" onChange={(e) => importJson(e.target.files?.[0])} data-testid="theme-import" /></div>}
  </div>);
}

export function ThemeDrawer({ onClose }: { onClose: () => void }) {
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  return (<><div className="scrim" onClick={onClose} style={{ background: "transparent" }} /><aside className="drawer" role="dialog" aria-modal="true" aria-label="Appearance" data-testid="theme-drawer">
    <header><h2>Appearance</h2><button className="btn sm" onClick={onClose} data-testid="theme-close">Close</button></header><div className="body"><Studio /></div></aside></>);
}
