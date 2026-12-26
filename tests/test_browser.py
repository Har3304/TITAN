"""Browser tests against the REAL server and the BUILT client, at 390, 768 and 1440 px.

They need frontend/dist (npm run build) and a Chrome/Chromium binary. If either is missing the tests
are skipped with the reason, and the completion report must then list them as not run.
Screenshots are written to docs/screenshots/ and are actual captures of the running application.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screenshots"
PRESETS = ["neural-nexus", "porcelain", "blueprint", "copper-atelier", "orchid", "field-notes"]
NATIVE_BG = {"neural-nexus": ("dark", "#0B1120"), "porcelain": ("light", "#F4F5F8"), "blueprint": ("dark", "#062B46"),
             "copper-atelier": ("light", "#F8F0E5"), "orchid": ("dark", "#211633"), "field-notes": ("light", "#EAF2EB")}
pytestmark = pytest.mark.browser


def _chrome() -> str | None:
    if os.environ.get("TITAN_CHROME"):
        return os.environ["TITAN_CHROME"]
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    return None


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        pytest.skip("frontend/dist is missing: run `npm run build` in frontend/")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "TITAN_DB_URL": f"sqlite:///{tmp_path_factory.mktemp('e2e') / 'e2e.db'}", "TITAN_SYNC_RUNS": "0", "TITAN_LLM_PROVIDER": "none",
           "PYTHONPATH": str(ROOT / "backend")}
    env.pop("TITAN_FRONTEND_DIST", None)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "titan.main:app", "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield base
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="session")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        exe = _chrome()
        try:
            b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch()
        except Exception as exc:  # no browser available on this machine
            pytest.skip(f"no Chrome/Chromium could be launched: {str(exc)[:120]}")
        yield b
        b.close()


@pytest.fixture()
def page(browser, server):
    # bypass_csp only lets the TEST TOOL evaluate its probes; test_app_runs_under_its_own_csp checks the app with CSP enforced
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark", accept_downloads=True, bypass_csp=True)
    pg = ctx.new_page()
    pg.errors = []  # type: ignore[attr-defined]
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))  # type: ignore[attr-defined]
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)  # type: ignore[attr-defined]
    pg.base = server  # type: ignore[attr-defined]
    yield pg
    ctx.close()


def demo(pg, width: int = 1440):
    pg.set_viewport_size({"width": width, "height": 900})
    pg.goto(pg.base + "/")
    pg.click("[data-testid=demo-start]")
    pg.wait_for_selector("[data-testid=kpi-oee]")


def api(pg, path: str):
    """Reads the API with the page's own session, to compare what is drawn with what is stored."""
    return pg.evaluate("""async (path) => { const me = await (await fetch('/api/me', {headers: {Authorization: 'Bearer ' + sessionStorage.getItem('titan.token')}})).json();
        const r = await fetch('/api/workspaces/' + me.workspaces[0].id + path, {headers: {Authorization: 'Bearer ' + sessionStorage.getItem('titan.token')}}); return r.json(); }""", path)


def contrast_failures(pg) -> list:
    pg.wait_for_timeout(280)  # colour transitions last 160 ms; measure the settled colours, not a blend
    return pg.evaluate(CONTRAST_JS)


def no_overflow(pg, what: str):
    w = pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    assert w[0] <= w[1] + 1, f"horizontal overflow on {what}: {w}"


def shot(pg, name: str):
    SHOTS.mkdir(parents=True, exist_ok=True)
    pg.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)


def run_analysis(pg):
    pg.click("[data-testid=run-start]")
    pg.wait_for_function("document.querySelector('[data-testid=run-status]')?.textContent.startsWith('completed')", timeout=20000)


CONTRAST_JS = """() => {
  const lum = (c) => { const v = c.map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }); return 0.2126*v[0] + 0.7152*v[1] + 0.0722*v[2]; };
  const parse = (s) => { const m = /rgba?\\(([^)]+)\\)/.exec(s); if (!m) return null; const p = m[1].split(',').map(Number); return {c: p.slice(0,3), a: p.length > 3 ? p[3] : 1}; };
  const bgOf = (el) => { for (let e = el; e; e = e.parentElement) { const st = getComputedStyle(e); const b = parse(st.backgroundColor); if (b && b.a === 1 && st.backgroundImage === 'none') return b.c; if (b && b.a === 1) return b.c; } return [255,255,255]; };
  const out = [];
  for (const el of document.querySelectorAll('h1,h2,h3,h4,p,td,th,.btn,.tag,.pill,.eyebrow,.kv span,.kv b,label,nav a,.kpi strong,.kpi span,.small,code,caption,.claim,.steps li span')) {
    const r = el.getBoundingClientRect(); if (!r.width || !r.height || !el.textContent.trim()) continue;
    const st = getComputedStyle(el); if (st.visibility === 'hidden' || Number(st.opacity) < 1) continue;
    const fg = parse(st.color); if (!fg || fg.a < 1) continue;
    const a = lum(fg.c), b = lum(bgOf(el)); const ratio = (Math.max(a,b) + 0.05) / (Math.min(a,b) + 0.05);
    const size = parseFloat(st.fontSize), bold = Number(st.fontWeight) >= 700; const need = (size >= 24 || (size >= 18.66 && bold)) ? 3 : 4.5;
    if (ratio < need - 0.02) out.push(`${el.tagName}.${el.className} "${el.textContent.trim().slice(0,30)}" ${ratio.toFixed(2)} < ${need}`);
  }
  return out;
}"""


@pytest.mark.parametrize("width", [390, 768, 1440])
def test_acceptance_flow_ui_to_export(page, width):
    demo(page, width)
    ov = api(page, "/overview?series=false")
    # what is drawn equals what is stored
    assert page.inner_text("[data-testid=kpi-oee]") == f"{ov['kpi']['result']['oee']['pct']}%" == "79.17%"
    assert page.inner_text("[data-testid=kpi-running]") == "420 min" and page.inner_text("[data-testid=kpi-good]") == "380"
    page.click("[data-testid=strip-table-toggle]")
    vib = next(s for s in ov["telemetry"]["sensors"] if s["key"] == "PRESS-VIB")
    row = page.inner_text("[data-testid=strip-table] tbody tr:nth-child(2)")
    assert f"{vib['gaps'][0]['start'][11:16]}–{vib['gaps'][0]['end'][11:16]}" in row and f"from {vib['anomalies'][0]['start'][11:16]}" in row and str(vib["samples"]) in row
    sched = page.locator("[data-testid=schedule-table] tbody tr").all_inner_texts()
    assert len(sched) == len(ov["plan"]["slots"]) == 2 and all("Feasible" in r for r in sched)
    assert page.inner_text("[data-testid=decision-title]") == "2 windows open"
    no_overflow(page, "line")
    shot(page, f"{width}_01_line_before_delay")
    run_analysis(page)
    assert page.locator("[data-testid=run-panel] li[data-s=done]").count() == 4
    # delay the part through the editable assumption, with a preview first
    page.goto(page.base + "/#/planner")
    page.wait_for_selector("[data-testid=eta-input]")
    assert page.input_value("[data-testid=eta-input]") == "15:00"  # suggested from the scenario INPUTS, not an outcome
    page.click("[data-testid=eta-preview]")
    prev = page.inner_text("[data-testid=action-preview]")
    assert "12:00" in prev and "15:00" in prev and "window W-A" in prev and "preview · not applied" in prev
    assert "On time" in page.inner_text("[data-testid=planner-table]"), "the preview changed nothing"
    page.click("[data-testid=action-apply]")
    page.wait_for_function("document.querySelector('[data-testid=planner-table]').innerText.includes('Delayed')")
    table = page.inner_text("[data-testid=planner-table]")
    assert "✕ Remove" in table and "arrives 15:00, after the window starts 13:00" in table and "✓ Review" in table and "Preserve" in table
    assert page.is_visible("[data-testid=stale-banner]")
    ov2 = api(page, "/overview?series=false")
    assert [s["feasible"] for s in ov2["plan"]["slots"]] == [False, True]
    assert page.get_attribute("[data-testid=slot-W-A]", "aria-label").startswith("Window W-A 13:00–14:00: blocked")
    no_overflow(page, "planner")
    shot(page, f"{width}_02_planner_after_delay")
    run_analysis(page)
    page.wait_for_selector("[data-testid=stale-banner]", state="detached")
    # work order: proposed window, evidence, review by another persona, export
    page.goto(page.base + "/#/order")
    page.wait_for_selector("[data-testid=draft-window]")
    assert page.inner_text("[data-testid=draft-window]") == "W-B · 15:30–16:30" and "Draft" in page.inner_text("[data-testid=draft-status]")
    assert page.locator("[data-testid=draft-evidence] .chip").count() >= 8
    page.locator("[data-testid=draft-evidence] .chip").first.click()
    page.wait_for_selector("[role=dialog] pre")
    page.keyboard.press("Escape")
    page.click("[data-testid=draft-submit]")
    page.wait_for_selector("[data-testid=await-review]")
    page.select_option("[data-testid=persona]", "operator")
    page.wait_for_selector("[data-testid=draft-approve]")
    shot(page, f"{width}_03_work_order_in_review")
    page.click("[data-testid=draft-approve]")
    page.wait_for_function("document.querySelector('[data-testid=draft-status]').textContent === 'approved'")
    with page.expect_download() as dl:
        page.click("[data-testid=export-csv]")
    text = Path(dl.value.path()).read_text(encoding="utf-8")
    assert "PROPOSED" in text and "W-B 15:30–16:30" in text and "Removed window,W-A 13:00–14:00" in text and "OEE,OEE %,79.17" in text
    no_overflow(page, "order")
    shot(page, f"{width}_04_work_order_approved")
    # stale approval: change the data again as the planner
    page.select_option("[data-testid=persona]", "planner")
    page.goto(page.base + "/#/planner")
    page.wait_for_selector("[data-testid=eta-input]")
    page.fill("[data-testid=eta-input]", "16:00")
    page.click("[data-testid=eta-preview]")
    page.click("[data-testid=action-apply]")
    page.wait_for_selector("[data-testid=stale-banner]")
    page.goto(page.base + "/#/order")
    page.wait_for_selector("[data-testid=draft-stale]")
    assert "Stale" in page.inner_text("[data-testid=draft-status]") and page.is_disabled("[data-testid=export-csv]")
    assert "no longer valid" in page.inner_text("main")
    shot(page, f"{width}_05_work_order_stale")
    # one-click reset
    page.goto(page.base + "/#/planner")
    page.click("[data-testid=demo-reset]")
    page.wait_for_function("document.querySelector('[data-testid=planner-table]').innerText.includes('On time')")
    assert page.errors == []


def test_ask_two_contrasting_runs_and_evidence_links(page):
    demo(page)
    page.click("[data-testid=ask-suggestion] >> nth=0")
    page.wait_for_selector("[data-testid=ask-result]")
    assert page.inner_text("[data-testid=ask-feasible]") == "Feasible: W-A, W-B" and "Deterministic policy" in page.inner_text("[data-testid=ask-investigator]")
    page.click("[data-testid=ask-trace-toggle]")
    first = page.inner_text("[data-testid=ask-trace]")
    assert "get_commitments" in first and "get_technician_availability" not in first
    page.fill("[data-testid=ask-input]", "Delay the spare arrival to 15:00")
    page.click("[data-testid=ask-send]")
    page.wait_for_selector("[data-testid=ask-proposal]")
    assert "preview only, nothing has changed" in page.inner_text("[data-testid=ask-proposal]")
    page.click("[data-testid=ask-proposal] .btn.primary")
    page.wait_for_function("document.querySelector('[data-testid=ask-proposal]').innerText.includes('applied')")
    page.fill("[data-testid=ask-input]", "Which slot remains feasible after the delay?")
    page.click("[data-testid=ask-send]")
    page.wait_for_function("document.querySelector('[data-testid=ask-feasible]')?.textContent === 'Feasible: W-B'")
    assert page.is_visible("[data-testid=ask-trace]"), "the trace stays open between questions"
    second = page.inner_text("[data-testid=ask-trace]")
    assert "get_technician_availability" in second and "get_commitments" not in second and "Arrival moved from 12:00 to 15:00" in second
    page.locator("[data-testid=ask-result] .chip").first.click()
    page.wait_for_selector(".dialog pre")
    shot(page, "1440_06_ask_after_delay_evidence")
    assert page.errors == []


@pytest.mark.parametrize("preset", PRESETS)
def test_theme_matrix_with_a_review_open(page, preset):
    """Six presets x light/dark, on the work order while a review is open. Checks the native swatch,
    measures text contrast in the rendered page, and captures a screenshot of each variant."""
    demo(page)
    run_analysis(page)
    page.goto(page.base + "/#/order")
    page.click("[data-testid=draft-submit]")
    page.wait_for_selector("[data-testid=await-review]")
    page.fill("[data-testid=draft-notes]", "") if not page.is_disabled("[data-testid=draft-notes]") else None
    page.click(f"[data-testid=preset-{preset}]")
    for mode in ("light", "dark"):
        page.click(f"[data-testid=theme-mode-{mode}]")
        assert page.evaluate("document.documentElement.dataset.preset") == preset and page.evaluate("document.documentElement.dataset.mode") == mode
        bg = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()")
        if NATIVE_BG[preset][0] == mode:
            assert bg == NATIVE_BG[preset][1]
        failures = contrast_failures(page)
        assert failures == [], f"{preset}/{mode}: {failures[:5]}"
        assert page.is_visible("[data-testid=await-review]"), "the open review survives the theme change"
        no_overflow(page, f"{preset}/{mode}")
        shot(page, f"theme_{preset}_{mode}")
    page.goto(page.base + "/#/settings")
    page.wait_for_selector("[data-testid=theme-contrast-high]")
    page.click("[data-testid=theme-contrast-high]")
    assert "✓ passes" in page.inner_text("[data-testid=contrast-readout]") and contrast_failures(page) == []
    assert page.errors == []


def test_switching_every_preset_during_a_run_preserves_state(page):
    demo(page)
    page.click("[data-testid=machine-PACK]")
    page.wait_for_function("document.querySelector('[data-testid=machine-PACK]').getAttribute('aria-pressed') === 'true'")
    page.click("[data-testid=machine-PRESS]")
    page.wait_for_function("document.querySelector('[data-testid=kpi-oee]').textContent === '79.17%'")
    page.click("[data-testid=run-step]")
    page.wait_for_function("document.querySelector('[data-testid=run-status]')?.textContent === 'paused'")
    page.click("[data-testid=strip-table-toggle]")
    page.focus("[data-testid=drag-proposal]")
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    page.click("[data-testid=ask-open]")
    page.fill("[data-testid=ask-input]", "unsaved question text")
    before = page.evaluate("""() => ({ask: document.querySelector('[data-testid=ask-input]').value, machine: document.querySelector('[data-testid=machine-PRESS]').getAttribute('aria-pressed'),
        run: document.querySelector('[data-testid=run-status]').textContent, done: document.querySelectorAll('[data-testid=run-panel] li[data-s=done]').length,
        table: !!document.querySelector('[data-testid=strip-table]'), drag: document.querySelector('[data-testid=drag-proposal]').getAttribute('aria-valuenow')})""")
    assert before == {"ask": "unsaved question text", "machine": "true", "run": "paused", "done": 1, "table": True, "drag": before["drag"]}
    page.keyboard.press("Escape")
    page.evaluate("window.scrollTo(0, 320)")
    seen = set()
    for preset in PRESETS:
        page.select_option("[data-testid=preset-select]", preset)
        seen.add(page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()"))
        after = page.evaluate("""() => ({machine: document.querySelector('[data-testid=machine-PRESS]').getAttribute('aria-pressed'), run: document.querySelector('[data-testid=run-status]').textContent,
            done: document.querySelectorAll('[data-testid=run-panel] li[data-s=done]').length, table: !!document.querySelector('[data-testid=strip-table]'),
            drag: document.querySelector('[data-testid=drag-proposal]').getAttribute('aria-valuenow'), y: window.scrollY})""")
        assert after == {"machine": "true", "run": "paused", "done": 1, "table": True, "drag": before["drag"], "y": 320}, preset
    assert len(seen) == 6
    for _ in range(3):
        page.click("[data-testid=run-advance]")
        page.wait_for_function("['paused','completed'].some(s => document.querySelector('[data-testid=run-status]').textContent.startsWith(s))")
        page.wait_for_timeout(150)
    page.wait_for_function("document.querySelector('[data-testid=run-status]').textContent.startsWith('completed')")
    assert page.locator("[data-testid=run-panel] li[data-s=done]").count() == 4 and page.errors == []


def test_theme_persists_without_a_flash_and_preview_does_not(page):
    demo(page)
    page.click("[data-testid=theme-open]")
    page.click("[data-testid=preset-orchid]")
    page.click("[data-testid=theme-mode-dark]")
    page.click("[data-testid=theme-density-compact]")
    assert page.is_visible("[data-testid=theme-dirty]")
    page.click("[data-testid=theme-save]")
    page.click("[data-testid=preset-porcelain]")  # preview only, never saved
    page.click("[data-testid=theme-undo]")
    assert page.evaluate("document.documentElement.dataset.preset") == "orchid"
    page.click("[data-testid=preset-copper-atelier]")
    # reload with the application bundle BLOCKED: only the tiny boot script can have applied the theme
    page.route("**/assets/*.js", lambda r: r.abort())
    page.reload()
    page.wait_for_load_state("domcontentloaded")
    boot = page.evaluate("[document.documentElement.dataset.preset, document.documentElement.dataset.mode, document.documentElement.dataset.density, getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()]")
    assert boot == ["orchid", "dark", "compact", "#211633"], "saved theme applied before the app loaded; the unsaved preview is gone"
    page.unroute("**/assets/*.js")
    page.reload()
    page.wait_for_selector("[data-testid=kpi-oee]")
    assert page.input_value("[data-testid=preset-select]") == "orchid"
    assert api(page, "/overview?series=false")["workspace"]["id"] and page.evaluate("fetch('/api/me',{headers:{Authorization:'Bearer '+sessionStorage.getItem('titan.token')}}).then(r=>r.json()).then(m=>m.theme.preset)") == "orchid"
    # custom accent is validated; reset; import of a hostile file is refused
    page.click("[data-testid=theme-open]")
    page.fill("[data-testid=theme-accent]", "#FFFF0")
    assert "Not a colour yet" in page.inner_text("[data-testid=accent-help]")
    page.click("[data-testid=theme-mode-light]")
    page.fill("[data-testid=theme-accent]", "#FFFF00")
    assert "Adjusted to" in page.inner_text("[data-testid=accent-help]") and contrast_failures(page) == []
    page.set_input_files("[data-testid=theme-import]", {"name": "t.json", "mimeType": "application/json", "buffer": b'{"version":1,"preset":"orchid","tokens":{"--bg":"url(javascript:1)"}}'})
    page.wait_for_selector(".toast")
    assert "Unknown setting" in page.inner_text(".toast")
    with page.expect_download() as dl:
        page.click("[data-testid=theme-export]")
    assert '"preset": "orchid"' in Path(dl.value.path()).read_text()
    page.click("[data-testid=theme-reset]")
    assert page.evaluate("document.documentElement.dataset.preset") == "blueprint"
    assert page.errors == []


def test_keyboard_operation_and_visible_focus(page):
    demo(page)
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.className") == "skip"
    page.keyboard.press("Enter")
    for sel in ("[data-testid=machine-FEED]", "[data-testid=drag-proposal]", "[data-testid=run-start]", "[data-testid=slot-W-A]", "nav.main a"):
        page.focus(sel)
        st = page.evaluate("(() => { const s = getComputedStyle(document.activeElement); return [s.outlineStyle, parseFloat(s.outlineWidth)]; })()")
        assert st[0] != "none" and st[1] >= 2, f"no visible focus on {sel}"
    page.focus("[data-testid=machine-FEED]")
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelector('[data-testid=machine-FEED]').getAttribute('aria-pressed') === 'true'")
    assert "Feed" in page.inner_text("[data-testid=losses]") and page.inner_text("[data-testid=kpi-oee]") != "79.17%"
    page.focus("[data-testid=machine-PRESS]")
    page.keyboard.press("Space")
    page.wait_for_function("document.querySelector('[data-testid=kpi-oee]').textContent === '79.17%'")
    page.focus("[data-testid=drag-proposal]")
    v0 = int(page.get_attribute("[data-testid=drag-proposal]", "aria-valuenow"))
    page.keyboard.press("ArrowLeft")
    assert int(page.get_attribute("[data-testid=drag-proposal]", "aria-valuenow")) == v0 - 15
    page.keyboard.press("End")
    page.wait_for_function("document.querySelector('[data-testid=drag-verdict]').innerText.includes('15:30–16:30 is feasible')")
    page.keyboard.press("Home")
    page.wait_for_function("document.querySelector('[data-testid=drag-verdict]').innerText.includes('08:30–09:30')")
    assert "feasible" in page.get_attribute("[data-testid=drag-proposal]", "aria-valuetext") or "arrives" in page.get_attribute("[data-testid=drag-proposal]", "aria-valuetext")
    page.focus("[data-testid=ask-open]")
    page.keyboard.press("Enter")
    page.wait_for_selector("[data-testid=ask-panel]")
    assert page.evaluate("document.activeElement.dataset.testid") == "ask-input"
    page.keyboard.press("Escape")
    page.wait_for_selector("[data-testid=ask-panel]", state="detached")
    small = page.evaluate("[...document.querySelectorAll('button,a.btn,select,nav.main a,input')].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.height < 24 || r.width < 24) && !e.classList.contains('sr') && e.type !== 'radio' && e.type !== 'checkbox'; }).map(e => e.outerHTML.slice(0,60))")
    assert small == [], "every control meets the 24 px minimum target size"
    assert page.errors == []


def test_pointer_drag_shows_conflicts_inline(page):
    demo(page)
    page.goto(page.base + "/#/planner")
    page.wait_for_selector("[data-testid=eta-preview]")
    page.click("[data-testid=eta-preview]")
    page.click("[data-testid=action-apply]")
    page.wait_for_function("document.querySelector('[data-testid=planner-table]').innerText.includes('Delayed')")
    page.goto(page.base + "/#/line")
    page.wait_for_selector("[data-testid=drag-proposal]")
    page.locator("[data-testid=drag-proposal]").scroll_into_view_if_needed()
    box = page.locator("[data-testid=drag-proposal]").bounding_box()
    track = page.locator(".cal").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(track["x"] + track["width"] * 0.40, box["y"] + 5, steps=8)
    page.mouse.up()
    page.wait_for_function("document.querySelector('[data-testid=drag-verdict]').innerText.includes('conflicts')")
    assert "arrives 15:00" in page.inner_text("[data-testid=drag-verdict]") and "bad" in page.get_attribute("[data-testid=drag-proposal]", "class")
    page.mouse.move(*[v for v in (page.locator("[data-testid=drag-proposal]").bounding_box()["x"] + 20, box["y"] + 10)])
    page.mouse.down()
    page.mouse.move(track["x"] + track["width"] * 0.97, box["y"] + 5, steps=8)
    page.mouse.up()
    page.wait_for_function("document.querySelector('[data-testid=drag-verdict]').innerText.includes('is feasible')")
    assert len(api(page, "/overview?series=false")["plan"]["slots"]) == 2, "dragging saves nothing"
    page.click("[data-testid=add-slot]")
    assert "nothing has changed yet" in page.inner_text("[data-testid=add-slot-preview]")
    shot(page, "1440_07_drag_conflict_checked")
    assert page.errors == []


def test_reduced_motion_and_motion_off(browser, server):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce", bypass_csp=True)
    pg = ctx.new_page()
    pg.base = server  # type: ignore[attr-defined]
    demo(pg)
    assert pg.evaluate("document.documentElement.dataset.motion") == "reduced"
    assert pg.evaluate("getComputedStyle(document.querySelector('.btn')).transitionDuration.split(',').every(d => parseFloat(d) <= 0.06)")
    pg.click("[data-testid=theme-open]")
    pg.click("[data-testid=theme-motion-off]")
    assert pg.evaluate("getComputedStyle(document.querySelector('.drawer')).animationName") == "none"
    assert pg.evaluate("getComputedStyle(document.querySelector('.btn')).transitionDuration.split(',').every(d => parseFloat(d) === 0)")
    pg.click("[data-testid=theme-motion-full]")
    assert pg.evaluate("parseFloat(getComputedStyle(document.querySelector('.btn')).transitionDuration)") == pytest.approx(0.16)
    ctx.close()


def test_empty_denied_partial_offline_and_retry_states(page):
    # empty: a registered user's workspace has no sample data
    page.goto(page.base + "/")
    page.click("text=Create an account")
    page.fill("input[type=text]", "Asha")
    page.fill("input[type=email]", f"asha{int(time.time() * 1000)}@example.com")
    page.fill("input[type=password]", "correct-horse-9")
    page.click("button:has-text('Create workspace')")
    page.wait_for_selector("text=No plant data yet")
    assert "never filled with sample records" in page.inner_text("main")
    shot(page, "1440_08_state_empty_workspace")
    page.click("text=Import data")
    page.wait_for_selector("[data-testid=import-dataset]")
    page.fill("[data-testid=import-content]", "key,name,kind,parent_key\nP1,Plant,plant,\nL1,Line,line,P1\nM1,Mixer,machine,NOPE\nM2,=cmd,machine,L1\n")
    page.click("[data-testid=import-preview]")
    page.wait_for_selector("[data-testid=import-stats]")
    assert "4 rows: 3 accepted, 1 rejected" in page.inner_text("[data-testid=import-stats]") and "unknown parent 'NOPE'" in page.inner_text("[data-testid=import-batch]")
    shot(page, "1440_09_import_preview_rejected_row")
    page.click("text=Sign out")
    # denied + redacted: presenter persona
    demo(page)
    run_analysis(page)
    assert "A. Rao" in page.inner_text("[data-testid=schedule-table]")
    page.select_option("[data-testid=persona]", "presenter")
    page.wait_for_selector("text=Presenter view.")
    page.wait_for_function("!document.querySelector('[data-testid=schedule-table]').innerText.includes('A. Rao')")
    assert "Technician 1" in page.inner_text("[data-testid=schedule-table]") and "cannot start a run" in page.inner_text("[data-testid=run-panel]")
    page.goto(page.base + "/#/settings")
    page.wait_for_selector("[data-testid=modes]")
    assert page.is_disabled("[data-testid=mode-assisted]") and "Model unavailable" in page.inner_text("[data-testid=modes]")
    page.goto(page.base + "/#/import")
    page.wait_for_selector("text=cannot import")
    shot(page, "1440_10_state_presenter_denied")
    # partial: no history means no baseline, and the run says so
    page.select_option("[data-testid=persona]", "planner")
    page.goto(page.base + "/#/planner")
    page.wait_for_selector("[data-testid=scenario-input]")
    sc = page.input_value("[data-testid=scenario-input]").replace('"history_shifts": 3', '"history_shifts": 0')
    page.fill("[data-testid=scenario-input]", sc)
    page.click("[data-testid=scenario-apply]")
    page.wait_for_selector(".toast >> text=rebuilt")
    run_analysis(page)
    assert page.inner_text("[data-testid=run-status]") == "completed · partial" and "unavailable" in page.inner_text("[data-testid=run-panel]")
    page.fill("[data-testid=scenario-input]", sc.replace('"planned_min": 480', '"planned_min": 0').replace('"running_min": 420', '"running_min": 0').replace('"total": 400', '"total": 0').replace('"good": 380', '"good": 0'))
    page.click("[data-testid=scenario-apply]")
    page.wait_for_function("document.querySelector('[data-testid=kpi-oee]').textContent === 'Undefined'")
    shot(page, "1440_11_state_zero_planned_undefined")
    # offline and retry
    page.goto(page.base + "/#/line")
    page.route("**/api/**", lambda r: r.abort())
    page.click("[data-testid=machine-FEED]")
    page.wait_for_selector("text=Offline.")
    assert page.is_visible("[data-testid=kpi-oee]"), "the last good data stays on screen"
    shot(page, "1440_12_state_offline")
    page.unroute("**/api/**")
    page.click("button:has-text('Retry')")
    page.wait_for_selector("text=Offline.", state="detached")
    assert [e for e in page.errors if "ERR_FAILED" not in e and "Failed to fetch" not in e] == []


def test_mobile_layout_390(page):
    demo(page, 390)
    for route, sel in (("line", "[data-testid=calendar]"), ("planner", "[data-testid=planner-table]"), ("order", "h2"), ("runs", "h2"), ("evidence", "h2"), ("reviews", "h2"), ("settings", "[data-testid=studio]"), ("import", "h2")):
        page.goto(page.base + f"/#/{route}")
        page.wait_for_selector(sel)
        no_overflow(page, route)
    page.goto(page.base + "/#/line")
    page.wait_for_selector("[data-testid=calendar]")
    overlaps = page.evaluate("""() => { const els = [...document.querySelectorAll('header.top .tools > *, nav.main a, .kpi, .node')].map(e => [e, e.getBoundingClientRect()]).filter(([, r]) => r.width);
        const bad = []; for (let i = 0; i < els.length; i++) for (let j = i + 1; j < els.length; j++) { const a = els[i][1], b = els[j][1];
          if (els[i][0].contains(els[j][0]) || els[j][0].contains(els[i][0])) continue;
          const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top); if (w > 2 && h > 2) bad.push(els[i][0].textContent.slice(0,15) + ' x ' + els[j][0].textContent.slice(0,15)); }
        return bad; }""")
    assert overlaps == []
    assert page.errors == []


def test_app_runs_under_its_own_csp(browser, server):
    """No bypass here: the shipped Content-Security-Policy is enforced while the app loads, runs and opens its panels."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    pg = ctx.new_page()
    problems = []
    pg.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: problems.append(str(e)))
    resp = pg.goto(server + "/")
    assert "default-src 'self'" in resp.headers["content-security-policy"] and resp.headers["x-frame-options"] == "DENY"
    pg.click("[data-testid=demo-start]")
    pg.wait_for_selector("[data-testid=kpi-oee]")
    pg.click("[data-testid=run-start]")
    pg.wait_for_selector("[data-testid=run-panel] li[data-s=done] >> nth=3", timeout=20000)
    pg.click("[data-testid=theme-open]")
    pg.click("[data-testid=preset-orchid]")
    pg.click("[data-testid=theme-save]")
    pg.reload()
    pg.wait_for_selector("[data-testid=kpi-oee]")
    assert pg.get_attribute("html", "data-preset") == "orchid"
    assert problems == []
    ctx.close()
