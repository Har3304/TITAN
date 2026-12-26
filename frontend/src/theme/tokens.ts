// Semantic tokens derived from four swatches per preset (canvas, surface, text, accent).
// Every variant (preset x light/dark x normal/high contrast) is produced by the same function and
// checked by the automated contrast test. No colour here is chosen by hand per variant.

export type PresetId = "neural-nexus" | "porcelain" | "blueprint" | "copper-atelier" | "orchid" | "field-notes";
export type Mode = "light" | "dark";
export interface ThemeSettings {
  version: 1;
  preset: PresetId;
  mode: "system" | Mode;
  contrast: "normal" | "high";
  density: "compact" | "comfortable" | "spacious";
  motion: "system" | "full" | "reduced" | "off";
  fontScale: number;
  accent: string | null;
}
export const DEFAULT_THEME: ThemeSettings = { version: 1, preset: "blueprint", mode: "system", contrast: "normal", density: "comfortable", motion: "system", fontScale: 1, accent: null };

interface Preset { id: PresetId; name: string; native: Mode; canvas: string; surface: string; text: string; accent: string; radius: number; head: string; label: string; texture: "none" | "grid" | "contour"; note: string }
const SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
const SERIF = 'Georgia, "Iowan Old Style", "Times New Roman", serif';
const MONO = 'ui-monospace, "SF Mono", "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace';
export const PRESETS: Preset[] = [
  { id: "neural-nexus", name: "Neural Nexus", native: "dark", canvas: "#0B1120", surface: "#151F35", text: "#EEF4FF", accent: "#81E6D9", radius: 10, head: SANS, label: SANS, texture: "none", note: "Ink navy, luminous paths, geometric sans" },
  { id: "porcelain", name: "Porcelain", native: "light", canvas: "#F4F5F8", surface: "#FFFFFF", text: "#19273A", accent: "#2949B5", radius: 14, head: SERIF, label: SANS, texture: "none", note: "White planes, cobalt rules, editorial headings" },
  { id: "blueprint", name: "Blueprint", native: "dark", canvas: "#062B46", surface: "#103B59", text: "#F2FAFF", accent: "#80DEFF", radius: 0, head: SANS, label: MONO, texture: "grid", note: "Technical grid on canvases, square corners, tabular labels" },
  { id: "copper-atelier", name: "Copper Atelier", native: "light", canvas: "#F8F0E5", surface: "#FFFBF5", text: "#36241B", accent: "#993D18", radius: 6, head: SERIF, label: SANS, texture: "none", note: "Warm paper, serif titles, copper annotations" },
  { id: "orchid", name: "Orchid", native: "dark", canvas: "#211633", surface: "#32244A", text: "#FCF6FF", accent: "#E4B6FF", radius: 18, head: SANS, label: SANS, texture: "none", note: "Plum surfaces, violet focus halos, rounded inspectors" },
  { id: "field-notes", name: "Field Notes", native: "light", canvas: "#EAF2EB", surface: "#FAFFFA", text: "#16392E", accent: "#086149", radius: 12, head: SANS, label: MONO, texture: "contour", note: "Sage canvas, forest ink, compact field labels" },
];
export const presetById = (id: PresetId) => PRESETS.find((p) => p.id === id) ?? PRESETS[2];

// ---- colour maths ------------------------------------------------------------------------------
type RGB = [number, number, number];
export const HEX = /^#[0-9a-fA-F]{6}$/;
export function rgb(hex: string): RGB { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
export function hex([r, g, b]: RGB): string { return "#" + [r, g, b].map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("").toUpperCase(); }
export function luminance(h: string): number {
  const [r, g, b] = rgb(h).map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
export function contrast(a: string, b: string): number { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); }
export function mix(a: string, b: string, t: number): string { const A = rgb(a), B = rgb(b); return hex([0, 1, 2].map((i) => A[i] + (B[i] - A[i]) * t) as RGB); }
function toHsl(h: string): [number, number, number] {
  const [r, g, b] = rgb(h).map((v) => v / 255); const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2; const d = mx - mn;
  if (!d) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1)); let hue = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; hue *= 60; if (hue < 0) hue += 360;
  return [hue, s, l];
}
function fromHsl(h: number, s: number, l: number): string {
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2;
  const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return hex([(r + m) * 255, (g + m) * 255, (b + m) * 255]);
}
/** Moves a colour's lightness (away from the backgrounds) until it reaches the target contrast on all of them. */
export function ensure(fg: string, bgs: string[], target: number): string {
  if (bgs.every((b) => contrast(fg, b) >= target)) return fg;
  const [h, s, l] = toHsl(fg); const darkBg = bgs.reduce((a, b) => a + luminance(b), 0) / bgs.length < 0.4;
  for (let i = 1; i <= 100; i++) {
    const nl = darkBg ? l + (1 - l) * (i / 100) : l * (1 - i / 100);
    const c = fromHsl(h, s, nl);
    if (bgs.every((b) => contrast(c, b) >= target)) return c;
  }
  return darkBg ? "#FFFFFF" : "#000000";
}

// ---- derivation ------------------------------------------------------------------------------------
export type Tokens = Record<string, string>;
const STATUS = { ok: "#2E9E6B", warn: "#C98A12", bad: "#D4483B", info: "#3B82C4" };
const CHART = ["#3B82C4", "#D97A2B", "#2E9E6B", "#B455B6", "#C9A227"];

function base(p: Preset, mode: Mode): { canvas: string; surface: string; text: string; accent: string } {
  if (mode === p.native) return { canvas: p.canvas, surface: p.surface, text: p.text, accent: p.accent };
  const [hc, sc] = toHsl(p.canvas); const [ht, st] = toHsl(p.text);
  if (mode === "light") return { canvas: fromHsl(hc, Math.min(sc, 0.32), 0.955), surface: fromHsl(hc, Math.min(sc, 0.3), 0.992), text: fromHsl(hc, Math.max(0.35, Math.min(sc, 0.6)), 0.15), accent: p.accent };
  return { canvas: fromHsl(ht, Math.min(Math.max(st, 0.25), 0.45), 0.085), surface: fromHsl(ht, Math.min(Math.max(st, 0.22), 0.4), 0.135), text: fromHsl(hc, Math.min(sc, 0.4), 0.95), accent: p.accent };
}

export function derive(settings: Pick<ThemeSettings, "preset" | "contrast" | "accent">, mode: Mode): Tokens {
  const p = presetById(settings.preset); const hc = settings.contrast === "high"; const b = base(p, mode);
  const bg = b.canvas, surface = b.surface;
  const text = hc ? (mode === "dark" ? "#FFFFFF" : "#000000") : ensure(b.text, [bg, surface], 7);
  const surface2 = mix(surface, text, mode === "dark" ? 0.07 : 0.045);
  const all = [bg, surface, surface2];
  const accentIn = settings.accent && HEX.test(settings.accent) ? settings.accent : b.accent;
  const washOf = (c: string) => mix(surface, c, hc ? 0.1 : 0.14);
  let accent = ensure(accentIn, all, hc ? 7 : 4.5);
  for (let i = 0; i < 8 && contrast(accent, washOf(accent)) < (hc ? 7 : 4.5); i++) accent = ensure(accent, [...all, washOf(accent)], (hc ? 7 : 4.5) + 0.15 * (i + 1));
  const wash = washOf(accent);
  const bgs = [...all, wash];
  const muted = hc ? text : ensure(mix(text, surface, 0.3), bgs, 4.5);
  const t: Tokens = {
    "--bg": bg, "--surface": surface, "--surface-2": surface2, "--text": text, "--muted": muted,
    "--line": mix(surface, text, hc ? 0.55 : 0.18), "--line-strong": ensure(mix(surface, text, hc ? 0.8 : 0.45), [bg, surface], 3),
    "--accent": accent, "--accent-wash": wash, "--accent-ink": contrast("#FFFFFF", accent) >= contrast("#0B0F14", accent) ? "#FFFFFF" : "#0B0F14",
    "--focus": ensure(accent, [bg, surface], 3), "--radius": `${p.radius}px`, "--radius-sm": `${Math.min(p.radius, 8)}px`,
    "--font-head": p.head, "--font-body": SANS, "--font-label": p.label, "--font-mono": MONO,
    "--shadow": mode === "dark" ? "0 8px 28px rgba(0,0,0,.45)" : "0 8px 28px rgba(20,30,50,.14)",
    "--focus-halo": p.id === "orchid" ? `0 0 0 4px ${mix(surface, accent, 0.35)}` : "0 0 0 0 transparent",
    "--code-bg": mix(surface, text, 0.08), "--tooltip-bg": text, "--tooltip-text": ensure(bg, [text], 7),
    "--scrim": mode === "dark" ? "rgba(0,0,0,.6)" : "rgba(15,20,30,.45)", "--texture": p.texture,
  };
  for (const [k, v] of Object.entries(STATUS)) {
    let c = ensure(v, bgs, hc ? 7 : 4.5);
    for (let i = 0; i < 8 && contrast(c, mix(surface, c, 0.14)) < 4.5; i++) c = ensure(c, [...bgs, mix(surface, c, 0.14)], (hc ? 7 : 4.5) + 0.15 * (i + 1));
    t[`--${k}`] = c; t[`--${k}-wash`] = mix(surface, c, 0.14);
  }
  CHART.forEach((c, i) => { t[`--c${i + 1}`] = ensure(i === 0 ? accent : c, [bg, surface, surface2], 3); });
  return t;
}

/** Pairs that must hold for normal text (4.5:1) and for graphics and focus (3:1). Used by the tests and the studio. */
export function contrastReport(t: Tokens): { pair: string; ratio: number; min: number }[] {
  const out: { pair: string; ratio: number; min: number }[] = [];
  const bgs = ["--bg", "--surface", "--surface-2", "--accent-wash"];
  for (const fg of ["--text", "--muted", "--accent", "--ok", "--warn", "--bad", "--info"]) for (const b of bgs) out.push({ pair: `${fg} on ${b}`, ratio: contrast(t[fg], t[b]), min: 4.5 });
  for (const s of ["ok", "warn", "bad", "info"]) out.push({ pair: `--text on --${s}-wash`, ratio: contrast(t["--text"], t[`--${s}-wash`]), min: 4.5 }, { pair: `--${s} on --${s}-wash`, ratio: contrast(t[`--${s}`], t[`--${s}-wash`]), min: 4.5 });
  out.push({ pair: "--accent-ink on --accent", ratio: contrast(t["--accent-ink"], t["--accent"]), min: 4.5 }, { pair: "--tooltip-text on --tooltip-bg", ratio: contrast(t["--tooltip-text"], t["--tooltip-bg"]), min: 4.5 },
    { pair: "--text on --code-bg", ratio: contrast(t["--text"], t["--code-bg"]), min: 4.5 });
  for (const g of ["--focus", "--line-strong", "--c1", "--c2", "--c3", "--c4", "--c5"]) for (const b of ["--bg", "--surface"]) out.push({ pair: `${g} on ${b}`, ratio: contrast(t[g], t[b]), min: 3 });
  return out;
}

/** Strict validation for imported JSON: only known keys and values, nothing else passes. */
export function validateTheme(raw: unknown): { ok: true; theme: ThemeSettings } | { ok: false; error: string } {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return { ok: false, error: "The file is not a theme object." };
  const o = raw as Record<string, unknown>; const allowed = Object.keys(DEFAULT_THEME);
  const extra = Object.keys(o).filter((k) => !allowed.includes(k));
  if (extra.length) return { ok: false, error: `Unknown setting: ${extra[0].slice(0, 30)}` };
  if (o.version !== 1) return { ok: false, error: "Only theme version 1 is supported." };
  const t = { ...DEFAULT_THEME, ...o } as ThemeSettings;
  if (!PRESETS.some((p) => p.id === t.preset)) return { ok: false, error: "Unknown preset." };
  if (!["system", "light", "dark"].includes(t.mode)) return { ok: false, error: "Mode must be system, light or dark." };
  if (!["normal", "high"].includes(t.contrast)) return { ok: false, error: "Contrast must be normal or high." };
  if (!["compact", "comfortable", "spacious"].includes(t.density)) return { ok: false, error: "Unknown density." };
  if (!["system", "full", "reduced", "off"].includes(t.motion)) return { ok: false, error: "Unknown motion setting." };
  if (typeof t.fontScale !== "number" || !(t.fontScale >= 0.85 && t.fontScale <= 1.4)) return { ok: false, error: "Type size must be between 85 % and 140 %." };
  if (t.accent !== null && (typeof t.accent !== "string" || !HEX.test(t.accent))) return { ok: false, error: "Accent must be a colour like #2949B5." };
  return { ok: true, theme: t };
}

/** A custom accent is accepted as typed, and shown as adjusted when it had to move to stay readable. */
export function accentOutcome(settings: ThemeSettings, mode: Mode): { used: string; adjusted: boolean } {
  const used = derive(settings, mode)["--accent"];
  return { used, adjusted: !!settings.accent && used.toUpperCase() !== settings.accent.toUpperCase() };
}
