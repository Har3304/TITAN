import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { derive } from "./tokens";

// The stylesheet carries the Blueprint defaults so a first visit paints the right palette before any
// script runs. They must stay identical to what the derivation produces.
describe("stylesheet defaults", () => {
  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  it.each([["dark", /^:root\{([^}]+)\}/m], ["light", /prefers-color-scheme: light\)\{:root\{([^}]+)\}/m]] as const)("%s block equals derive()", (mode, rx) => {
    const block = rx.exec(css)![1];
    for (const [k, v] of Object.entries(derive({ preset: "blueprint", contrast: "normal", accent: null }, mode))) expect(block).toContain(`${k}:${v}`);
  });
});
