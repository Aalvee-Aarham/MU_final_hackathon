// R8 / R1 / R3 UI evidence (issue #4): screenshot the "SLO & impact" page for each dataset and record what the API
// returned (severity, no-data, gaps, unknowns). Read-only: no runs, no model calls. Also checks 400 px overflow on the
// main pages. Usage: NODE_PATH=<scratch>/node_modules node tools/ui-walkthrough/slo-pages.cjs
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright-core");

const UI = process.env.UI || "http://localhost:5174";
const API = process.env.API || "http://localhost:8080";
const OUT = process.env.OUT || "artifacts/evidence/ui-walkthrough/_slo";
const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const H = { "X-Demo-User": "alice.sre", "X-Demo-Role": "sre" };
const api = async (p) => (await fetch(API + p, { headers: H })).json();

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const rows = [];
  const sets = ["corrected/A", "corrected/B", "corrected/C", "corrected/D", "corrected/E", ...["I", "J", "K", "L", "M", "N", "O", "P", "Q"].map((x) => `advanced/${x}`)];
  for (const d of sets) {
    const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
    await ctx.addInitScript((ds) => { localStorage.setItem("role", "sre"); localStorage.setItem("dataset", ds); }, d);
    const page = await ctx.newPage();
    await page.goto(UI + "/#overview", { waitUntil: "networkidle" });
    await page.waitForTimeout(800);
    const file = `${d.replace(/\//g, "-")}.png`;
    await page.screenshot({ path: path.join(OUT, file), fullPage: true });
    const shownZeroForUnknown = await page.evaluate(() => /\bNaN\b|undefined/.test(document.body.innerText));
    const kind = d.startsWith("advanced/") ? "counters" : "slo";
    const r = (await api(`/preview/${kind}?dataset=${encodeURIComponent(d)}&fixtures=official`));
    const row = { dataset: d, view: kind === "counters" ? "R8 72 h evaluator" : "R1 + R3", file, severity: r.severity, ui_has_NaN_or_undefined: shownZeroForUnknown };
    if (kind === "counters") Object.assign(row, { no_data_firing: r.no_data && r.no_data.firing, gaps: (r.gaps || []).length, latency_valid: r.latency && r.latency.validity.valid, triggers: (r.triggers || []).map((t) => `${t.kind}:${t.decision}`) });
    else Object.assign(row, { error_rate: r.slo && r.slo.error_rate, burn: r.slo && r.slo.burn, blast_services: r.blast && r.blast.services, load_amplification: r.blast && r.blast.internal.load_amplification, attempts_per_failed: r.blast && r.blast.internal.attempts_per_failed });
    rows.push(row);
    console.log(d, JSON.stringify(row.severity && row.severity.level), row.ui_has_NaN_or_undefined ? "NaN/undefined shown!" : "ok");
    await ctx.close();
  }
  // phone width: no horizontal page overflow on the main pages
  const ctx = await browser.newContext({ viewport: { width: 400, height: 800 } });
  await ctx.addInitScript(() => { localStorage.setItem("role", "sre"); localStorage.setItem("dataset", "advanced/I"); });
  const page = await ctx.newPage();
  const phone = {};
  for (const p of ["home", "incidents", "overview", "agent", "platform", "learn", "slo"]) {
    await page.goto(`${UI}/#${p}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(500);
    phone[p] = await page.evaluate(() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
      unlabelled: [...document.querySelectorAll("input,select,textarea")].filter((el) => !(el.labels && el.labels.length) && !el.getAttribute("aria-label") && el.type !== "radio" && el.type !== "hidden").length }));
    await page.screenshot({ path: path.join(OUT, `phone-400px-${p}.png`), fullPage: true });
    console.log("400px", p, JSON.stringify(phone[p]));
  }
  await browser.close();
  fs.writeFileSync(path.join(OUT, "manifest.json"), JSON.stringify({ at: new Date().toISOString(), ui: UI, api: API, rows, phone_400px: phone }, null, 2));
})();
