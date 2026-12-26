// Runs before first paint (blocking, same origin). Applies the cached theme so a reload never
// flashes another palette. It only reads values this app wrote earlier; it derives nothing.
(function () {
  try {
    var raw = JSON.parse(localStorage.getItem("titan.theme.v1") || "null");
    if (!raw || !raw.settings || !raw.vars) return;
    var s = raw.settings, el = document.documentElement;
    var light = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
    var mode = s.mode === "system" ? (light ? "light" : "dark") : s.mode;
    var vars = raw.vars[mode] || {};
    for (var k in vars) if (/^--[a-z0-9-]+$/.test(k) && typeof vars[k] === "string" && vars[k].length < 200 && !/[;{}<>]|url\(/i.test(vars[k])) el.style.setProperty(k, vars[k]);
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.dataset.preset = s.preset; el.dataset.mode = mode; el.dataset.density = s.density; el.dataset.contrast = s.contrast;
    el.dataset.motion = s.motion === "system" ? (reduce ? "reduced" : "full") : s.motion;
    el.dataset.texture = vars["--texture"] || "none";
    if (typeof s.fontScale === "number" && s.fontScale >= 0.85 && s.fontScale <= 1.4) el.style.fontSize = 16 * s.fontScale + "px";
    el.style.colorScheme = mode;
  } catch (e) { /* fall back to the stylesheet defaults */ }
})();
