// UI walkthrough evidence (issue #4). Drives the REAL operator UI in headless Chrome: starts each scenario from the
// Command center, then clicks through the lifecycle as the role the page asks for, screenshotting every state.
// Nothing is faked: the UI calls the real API; this script only reads incident state to know which button to press.
//
// Run (stack up via scripts/demo-up.sh):
//   cd <scratch> && npm i playwright-core@1.49.1
//   NODE_PATH=<scratch>/node_modules node tools/ui-walkthrough/walkthrough.cjs [dataset ...]
// Env: UI=http://localhost:5174  API=http://localhost:8080  CHROME=<chrome.exe>  OUT=artifacts/evidence/ui-walkthrough
//      REUSE=1  resume the latest incident of each dataset instead of starting a run (no new model call)
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright-core");

const UI = process.env.UI || "http://localhost:5174";
const API = process.env.API || "http://localhost:8080";
const OUT = process.env.OUT || "artifacts/evidence/ui-walkthrough";
const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const H = { "X-Demo-User": "alice.sre", "X-Demo-Role": "sre" };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const slug = (d) => d.replace(/\//g, "-");
const CORRECTIONS = JSON.parse(fs.readFileSync(path.join(__dirname, "corrections.json"), "utf8"));
const api = async (p) => (await fetch(API + p, { headers: H })).json();

async function waitFor(fn, ms, step = 1000) {
  const end = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > end) return null;
    await sleep(step);
  }
}

async function setRole(page, role) {
  if ((await page.evaluate(() => localStorage.getItem("role"))) === role) return;
  await page.evaluate((r) => localStorage.setItem("role", r), role);
  await page.reload({ waitUntil: "networkidle" });
}

async function run(browser, dataset, group) {
  const dir = path.join(OUT, slug(dataset));
  fs.mkdirSync(dir, { recursive: true });
  if (!process.env.REUSE) for (const f of fs.readdirSync(dir)) if (/.(png|jpg)$/.test(f)) fs.unlinkSync(path.join(dir, f)); // a fresh run replaces old images
  const m = { dataset, started_at: new Date().toISOString(), steps: [], notes: [], via: "real UI (headless Chrome), role switched per step" };
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
  const page = await ctx.newPage();
  let n = 0;
  const shot = async (label) => {
    n += 1;
    const f = `${String(n).padStart(2, "0")}-${label}.png`;
    await page.screenshot({ path: path.join(dir, f), fullPage: true });
    return f;
  };
  await page.addInitScript(() => { if (!localStorage.getItem("role")) localStorage.setItem("role", "sre"); });
  await page.goto(UI + "/#home", { waitUntil: "networkidle" });
  let started;
  if (process.env.REUSE) {
    started = ((await api("/runs?limit=200")).runs || []).find((r) => r.dataset === dataset && r.incident_id);
    m.notes.push("resumed the incident of an earlier UI run (REUSE=1): no new model call");
  } else {
    const before = new Set(((await api("/runs?limit=200")).runs || []).map((r) => r.run_id));
    await page.getByRole("button", { name: group }).click();
    const label = dataset.replace("advanced/variants/", "variant/");
    const row = page.locator("ul.scenarios li").filter({ has: page.locator("code", { hasText: label, exact: true }) });
    await row.getByRole("button", { name: /Run/ }).click();
    m.steps.push({ step: "run", file: await shot("command-center-run") });
    started = await waitFor(async () => (await api("/runs?limit=200")).runs.find((r) => !before.has(r.run_id) && r.dataset === dataset && (r.stage === "done" || r.stage === "failed")), 180000, 2000);
  }
  if (!started || !started.incident_id) { m.notes.push(`no incident: run ${started ? started.stage : "missing"}`); m.final = "NO_INCIDENT"; return finish(m, dir, ctx); }
  const id = (m.incident_id = started.incident_id);
  await page.goto(`${UI}/#incidents/${id}`, { waitUntil: "networkidle" });
  const state = async () => api(`/incidents/${id}`);
  let last = "", still = 0;
  for (let i = 0; i < 80; i++) {
    const inc = await state();
    const st = inc.status;
    const p = inc.plan, req = inc.approval_request;
    const approved = p && (inc.approvals || []).some((a) => a.plan_digest === p.digest);
    const key = `${st}|${p ? p.digest : ""}|${approved}|${JSON.stringify(Object.values(inc.sagas || {}).map((s) => s.status))}`;
    if (key !== last) { await page.reload({ waitUntil: "networkidle" }); m.steps.push({ step: st, file: await shot(st.toLowerCase()) }); last = key; still = 0; }
    // the agent loop may wait on rate-limited model calls, so attribution gets more patience than the other steps
    else if (++still > (st === "DETECTED" || st === "ATTRIBUTING" ? 60 : 15)) { m.notes.push(`no state change for a while in ${st}: stopped here`); m.final = m.final || st; break; }
    const why = async (t) => page.locator(".next .rationale input").first().fill(t);
    const click = async (re) => page.locator(".next").getByRole("button", { name: re }).first().click();
    if (st === "RESOLVED") break;
    if (st === "DETECTED" || (st === "ATTRIBUTING" && !(inc.attribution.proposals || []).length)) { await sleep(2500); continue; }
    if (st === "ATTRIBUTING" || st === "NEEDS_REVIEW") {
      const cands = ((inc.attribution.proposals || []).at(-1) || {}).candidates || [];
      const fix = CORRECTIONS[dataset];
      if (!cands.length && fix && !m.corrected) { // the operator types the cause into the "Correct the cause" form
        m.corrected = fix; m.notes.push("agent declined; operator entered the cause in the Correct-the-cause form (tools/ui-walkthrough/corrections.json)");
        await setRole(page, "sre");
        const form = page.locator("details.correct");
        if ((await form.getAttribute("open")) === null) await form.locator("summary").click();
        await form.getByLabel("Target kind").fill(fix.kind); await form.getByLabel("Target name").fill(fix.name);
        await form.getByLabel("Mechanism").selectOption(fix.mechanism);
        if (fix.field) { await form.getByLabel("Field (optional)").fill(fix.field); await form.getByLabel("Value before").fill(fix.before); await form.getByLabel("Value after").fill(fix.after); }
        const re = new RegExp(fix.evidence, "i");
        const chips = form.locator(".refs .chips button");
        let picked = 0;
        for (let k = 0; k < (await chips.count()); k++) { const b = chips.nth(k); if (re.test((await b.getAttribute("title")) || "")) { await b.click(); picked++; } }
        if (!picked) await chips.first().click();
        await form.getByLabel(/Ruled out/).fill(fix.ruled_out);
        await why(fix.rationale);
        m.steps.push({ step: "correction-form", file: await shot("correction-form") });
        await form.getByRole("button", { name: /Correct to this/ }).click();
        await sleep(1500); continue;
      }
      if (!cands.length) { m.notes.push("agent declined with no listed candidate: needs the Correct-the-cause form"); m.final = st; break; }
      await setRole(page, "sre"); await why("walkthrough: confirm the top-ranked cause, evidence reviewed");
      await click(/Confirm cause/);
    } else if (st === "ATTRIBUTED") { await setRole(page, "sre"); await click(/Propose plan/); }
    else if (st === "PLANNING" || st === "AWAITING_APPROVAL") {
      const offer = p.combined === "REFUSED" && p.guard_results[0].results.map((r) => r.offer).find(Boolean);
      if (offer && !m.took_offer) { m.took_offer = offer; m.notes.push(`guard refused the out-of-band rung; took the offered rung ${offer} from the UI`); await setRole(page, "sre"); await click(/Plan the offered rung/); }
      else if (p.combined === "REFUSED") { m.notes.push("guard chain refused the plan: " + JSON.stringify(p.guard_results[0].results.filter((r) => r.outcome === "REFUSE").map((r) => r.guard + ": " + r.reason))); m.final = "PLAN_REFUSED"; break; }
      else if (st === "PLANNING" && (inc.executions || {})[p.actions[0].action_id]) {
        if (m.replans >= 2) { m.notes.push("verification failed twice; stopped re-planning"); m.final = st; break; }
        m.replans = (m.replans || 0) + 1; m.notes.push("verification failed; proposed a new plan from the UI (rung suggested by the page)");
        await setRole(page, "sre"); await click(/Propose new plan/);
      }
      else if (st === "PLANNING" && !req && p.combined === "AWAITING_APPROVAL") { await setRole(page, "sre"); await click(/Re-propose plan/); }
      else if (req && !approved) { await setRole(page, req.approver_role === "platform" ? "platform" : "sre"); await why("walkthrough: reviewed field diff and blast radius"); await click(/Approve digest/); }
      else { await setRole(page, "sre"); await click(/Execute/); }
    } else if (st === "EXECUTING") {
      const sg = Object.values(inc.sagas || {})[0];
      if (sg && sg.status === "awaiting_review" && sg.pr && !sg.review && m.prReviewed !== sg.pr.pr_id) {
        m.prReviewed = sg.pr.pr_id; /* one review per PR; the saga needs a moment to move on */ await setRole(page, "platform"); await why("walkthrough: PR diff matches the plan"); await click(/Approve PR/); }
    } else if (st === "VERIFYING") {
      if (inc.verification) { await setRole(page, "sre"); await why("walkthrough: cause removed, symptom resolved, hold met"); await click(/Close incident/); }
    } else if (st === "ESCALATED" && /approval/i.test((inc.escalation || {}).reason || "") && !m.resumed) { // only an expired approval is resumed; a real escalation stays with humans
      m.resumed = true; m.notes.push("approval window expired (policy: on_timeout escalate); resumed planning from the UI"); await setRole(page, "sre"); await why("walkthrough: approval window expired, resume planning"); await click(/Resume planning/);
    } else if (st === "ESCALATED") { m.notes.push("escalated to humans: " + (inc.escalation || {}).reason); m.final = "ESCALATED"; break; }
    await sleep(1500);
    const er = await page.locator(".next .err").allInnerTexts().catch(() => []);
    if (er.length) { m.notes.push(er[0]); await shot("error"); m.final = "BLOCKED_BY_API"; break; }
  }
  const inc = await state();
  await page.reload({ waitUntil: "networkidle" });
  m.steps.push({ step: "final", file: await shot("final-" + inc.status.toLowerCase()) });
  m.final = m.final && inc.status !== "RESOLVED" ? m.final : inc.status;
  m.lifecycle = inc.history.filter((e) => e.payload && e.payload.to).map((e) => e.payload.to);
  m.confirmed_cause = inc.attribution && inc.attribution.confirmed ? { target: inc.attribution.confirmed.target_label, mechanism: inc.attribution.confirmed.mechanism } : null;
  m.plan_rung = inc.plan ? inc.plan.actions[0].rung : null;
  m.plan_result = inc.plan ? inc.plan.combined : null;
  m.verification = inc.verification ? { cause_removed: inc.verification.cause_removed, symptom_resolved: inc.verification.symptom_resolved, hold: inc.verification.hold, provenance: inc.verification.provenance } : null;
  m.closure = inc.closure ? { actor: inc.closure.actor, role: inc.closure.role } : null;
  m.severity = inc.severity;
  await page.setViewportSize({ width: 400, height: 800 });
  await page.reload({ waitUntil: "networkidle" });
  m.phone_400px = await page.evaluate(() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth, overflow: document.documentElement.scrollWidth > window.innerWidth + 1 }));
  m.steps.push({ step: "phone-400px", file: await shot("phone-400px") });
  return finish(m, dir, ctx);
}

async function finish(m, dir, ctx) {
  m.finished_at = new Date().toISOString();
  fs.writeFileSync(path.join(dir, "manifest.json"), JSON.stringify(m, null, 2));
  await ctx.close();
  return m;
}

(async () => {
  const ds = (await api("/datasets?fixtures=official")).datasets;
  const groupOf = (d) => (d.startsWith("corrected/") ? /corrected reading/ : /^advanced\/[I-Q]$/.test(d) ? /advanced scenarios/ : d.startsWith("advanced/variants/") ? /variants/ : /legacy reading/);
  const want = process.argv.slice(2);
  const list = want.length ? ds.filter((d) => want.includes(d)) : ds.filter((d) => /^(corrected\/|advanced\/)/.test(d));
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const rows = [];
  for (const d of list) {
    try {
      const m = await run(browser, d, groupOf(d));
      rows.push({ dataset: d, final: m.final, incident: m.incident_id, rung: m.plan_rung, cause: m.confirmed_cause && m.confirmed_cause.mechanism, notes: m.notes, overflow400: m.phone_400px && m.phone_400px.overflow });
      console.log(d, m.final, m.plan_rung || "-", m.notes.join(" | "));
    } catch (e) { rows.push({ dataset: d, final: "DRIVER_ERROR", notes: [String(e).slice(0, 300)] }); console.log(d, "DRIVER_ERROR", String(e).slice(0, 200)); }
  }
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(path.join(OUT, `summary-${Date.now()}.json`), JSON.stringify({ at: new Date().toISOString(), ui: UI, api: API, quota_note: process.env.QUOTA_NOTE || null, rows }, null, 2));
  await browser.close();
})();
