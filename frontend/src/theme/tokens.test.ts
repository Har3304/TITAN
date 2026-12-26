import { describe, expect, it } from "vitest";
import { accentOutcome, contrast, contrastReport, DEFAULT_THEME, derive, PRESETS, validateTheme } from "./tokens";

const variants = PRESETS.flatMap((p) => (["light", "dark"] as const).flatMap((mode) => (["normal", "high"] as const).map((c) => ({ p, mode, c }))));

describe("token contrast across every variant", () => {
  it("covers 6 presets x 2 modes x 2 contrast levels", () => expect(variants.length).toBe(24));
  for (const { p, mode, c } of variants) {
    it(`${p.id} / ${mode} / ${c}`, () => {
      const failures = contrastReport(derive({ preset: p.id, contrast: c, accent: null }, mode)).filter((r) => r.ratio < r.min);
      expect(failures.map((f) => `${f.pair} = ${f.ratio.toFixed(2)} (needs ${f.min})`)).toEqual([]);
    });
  }
  it("keeps the published swatches in each preset's native mode", () => {
    for (const p of PRESETS) {
      const t = derive({ preset: p.id, contrast: "normal", accent: null }, p.native);
      expect([t["--bg"], t["--surface"], t["--accent"]]).toEqual([p.canvas, p.surface, p.accent]);
      expect(contrast(t["--text"], p.text)).toBeLessThan(1.35);
    }
  });
  it("high contrast reaches 7:1 for text and accent", () => {
    for (const p of PRESETS) for (const mode of ["light", "dark"] as const) {
      const t = derive({ preset: p.id, contrast: "high", accent: null }, mode);
      expect(contrast(t["--text"], t["--surface"])).toBeGreaterThanOrEqual(7);
      expect(contrast(t["--accent"], t["--surface"])).toBeGreaterThanOrEqual(7);
    }
  });
});

describe("custom accent", () => {
  for (const accent of ["#FFFF00", "#000000", "#FFFFFF", "#808080", "#FF0080", "#123456"]) {
    it(`${accent} stays readable in all variants`, () => {
      for (const { p, mode, c } of variants) {
        const failures = contrastReport(derive({ preset: p.id, contrast: c, accent }, mode)).filter((r) => r.ratio < r.min);
        expect(failures).toEqual([]);
      }
    });
  }
  it("reports when the accent had to be adjusted", () => {
    expect(accentOutcome({ ...DEFAULT_THEME, preset: "porcelain", accent: "#FFFF00" }, "light").adjusted).toBe(true);
    expect(accentOutcome({ ...DEFAULT_THEME, preset: "porcelain", accent: "#2949B5" }, "light").adjusted).toBe(false);
  });
});

describe("theme import validation", () => {
  it("accepts a valid file", () => expect(validateTheme({ ...DEFAULT_THEME, preset: "orchid", accent: "#AA33CC" }).ok).toBe(true));
  it.each([
    [{ ...DEFAULT_THEME, version: 2 }], [{ ...DEFAULT_THEME, preset: "matrix" }], [{ ...DEFAULT_THEME, accent: "red" }],
    [{ ...DEFAULT_THEME, accent: "#FFF;background:url(x)" }], [{ ...DEFAULT_THEME, fontScale: 4 }], [{ ...DEFAULT_THEME, fontScale: "1" }],
    [{ ...DEFAULT_THEME, tokens: { "--bg": "url(javascript:alert(1))" } }], [{ ...DEFAULT_THEME, motion: "warp" }], [[]], ["x"], [null],
  ])("rejects %j", (bad) => expect(validateTheme(bad).ok).toBe(false));
});
