import { DEFAULT_THEME, derive, type Mode, type ThemeSettings, type Tokens, validateTheme } from "./tokens";

const KEY = "titan.theme.v1"; // read by public/theme-boot.js before first paint

export function systemMode(): Mode { return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark"; }
export function resolveMode(s: ThemeSettings): Mode { return s.mode === "system" ? systemMode() : s.mode; }
export function resolveMotion(s: ThemeSettings): "full" | "reduced" | "off" {
  if (s.motion !== "system") return s.motion;
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "reduced" : "full";
}

export function loadLocal(): ThemeSettings | null {
  try { const raw = JSON.parse(localStorage.getItem(KEY) || "null"); const v = validateTheme(raw?.settings); return v.ok ? v.theme : null; } catch { return null; }
}

function setVars(vars: Tokens) { const st = document.documentElement.style; for (const [k, v] of Object.entries(vars)) st.setProperty(k, v); }

/** Applies a theme by setting CSS variables and data attributes on <html>. Nothing re-mounts, so
 * selection, filters, scroll, unsaved input and running work are untouched. */
export function applyTheme(s: ThemeSettings, persist: boolean) {
  const vars = { light: derive(s, "light"), dark: derive(s, "dark") };
  const mode = resolveMode(s); const el = document.documentElement;
  setVars(vars[mode]);
  const attrs = { preset: s.preset, mode, density: s.density, motion: resolveMotion(s), contrast: s.contrast, texture: vars[mode]["--texture"] };
  for (const [k, v] of Object.entries(attrs)) el.dataset[k] = v;
  el.style.fontSize = `${Math.round(16 * s.fontScale * 100) / 100}px`;
  el.style.colorScheme = mode;
  if (persist) { try { localStorage.setItem(KEY, JSON.stringify({ settings: s, vars, fontScale: s.fontScale })); } catch { /* private mode: theme still applies for this page */ } }
}
export function clearLocal() { try { localStorage.removeItem(KEY); } catch { /* ignore */ } }
export { DEFAULT_THEME };
