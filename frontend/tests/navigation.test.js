// Navigation tests: every button/link goes to a real page, sections are coherent.
// Run with:  npm test
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { NAV, SECTIONS, isItemActive, sectionFor, flatNav } from "../src/nav.js";

const SRC = path.resolve(import.meta.dirname, "../src");
const read = (f) => fs.readFileSync(path.join(SRC, f), "utf8");

// All route paths declared in App.jsx (nested children are joined to their parent).
function declaredRoutes() {
  const app = read("App.jsx");
  const routes = new Set();
  const stack = [];
  for (const line of app.split("\n")) {
    const m = line.match(/<Route\s+path="([^"]+)"/);
    if (m) {
      const p = m[1];
      const full = p.startsWith("/") || p === "*" ? p : `${stack.at(-1) || ""}/${p}`;
      routes.add(full);
      if (!/\/>\s*$/.test(line) && !line.includes("</Route>")) stack.push(full);
    }
    if (/<\/Route>/.test(line) && !m) stack.pop();
  }
  return routes;
}
const ROUTES = declaredRoutes();
const exists = (to) => {
  if (ROUTES.has(to)) return true;
  // dynamic segments, e.g. /care/:moduleId
  return [...ROUTES].some((r) => r.includes(":") && new RegExp(`^${r.replace(/:[^/]+/g, "[^/]+")}$`).test(to));
};

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((d) =>
    d.isDirectory() ? walk(path.join(dir, d.name)) : /\.jsx?$/.test(d.name) ? [path.join(dir, d.name)] : []);
}

test("App declares the core routes", () => {
  for (const r of ["/", "/login", "/check-in", "/exercise", "/appointments", "/find-care", "/medications", "/deliveries", "/care/:moduleId"]) {
    assert.ok(ROUTES.has(r), `missing route ${r}`);
  }
});

test("every sidebar item and section tab points at a real page", () => {
  for (const [role, groups] of Object.entries(NAV)) {
    for (const item of groups.flatMap((g) => g.items)) assert.ok(exists(item.to), `${role}: ${item.label} → ${item.to}`);
  }
  for (const s of Object.values(SECTIONS)) for (const t of s.tabs) assert.ok(exists(t.to), `${s.label} › ${t.label} → ${t.to}`);
});

test("every Link / navigate() target in the code points at a real page", () => {
  const bad = [];
  for (const file of walk(SRC)) {
    const code = fs.readFileSync(file, "utf8");
    const targets = [
      ...code.matchAll(/\bto="(\/[^"#?]*)"/g),
      ...code.matchAll(/navigate\(\s*["'`](\/[^"'`#?$]*)["'`]/g),
      ...code.matchAll(/<Navigate\s+to="(\/[^"]*)"/g),
    ].map((m) => m[1]);
    for (const t of targets) if (!exists(t)) bad.push(`${path.relative(SRC, file)} → ${t}`);
  }
  assert.deepEqual(bad, [], `links to pages that don't exist:\n${bad.join("\n")}`);
});

test("no sidebar has two entries leading to the same page", () => {
  for (const [role, groups] of Object.entries(NAV)) {
    const tos = groups.flatMap((g) => g.items.map((i) => i.to));
    assert.equal(new Set(tos).size, tos.length, `${role} has duplicate destinations`);
  }
  // Carers and doctors no longer get a "Home" that just redirects to their portal.
  for (const role of ["caregiver", "provider"]) {
    assert.ok(!NAV[role].flatMap((g) => g.items).some((i) => i.to === "/"), `${role} still has a redirecting Home item`);
  }
});

test("the patient sidebar stays short", () => {
  const main = NAV.patient.find((g) => g.label === "Main").items;
  assert.ok(main.length <= 9, `patient main nav has ${main.length} items`);
});

test("a section stays highlighted on all of its tabs", () => {
  const visits = NAV.patient[0].items.find((i) => i.label === "Visits");
  for (const p of ["/appointments", "/find-care", "/home-care"]) assert.ok(isItemActive(visits, p), p);
  assert.ok(!isItemActive(visits, "/medications"));
  const care = NAV.patient[1].items.find((i) => i.to === "/care");
  assert.ok(isItemActive(care, "/care/memory"));
  assert.ok(!isItemActive(care, "/care/rehabilitation"), "VR rehab belongs to Exercise, not Specialized Care");
  const home = NAV.patient[0].items[0];
  assert.ok(isItemActive(home, "/") && !isItemActive(home, "/check-in"));
});

test("every page belongs to at most one section", () => {
  const seen = new Map();
  for (const s of Object.values(SECTIONS)) for (const t of s.tabs) {
    assert.ok(!seen.has(t.to), `${t.to} is in both ${seen.get(t.to)} and ${s.label}`);
    seen.set(t.to, s.label);
  }
  assert.equal(sectionFor("/find-care").label, "Visits");
  assert.equal(sectionFor("/deliveries"), null, "Delivery is its own main item");
  assert.equal(sectionFor("/monitoring"), null);
});

test("search covers every reachable page once", () => {
  const items = flatNav("patient");
  const tos = items.map((i) => i.to);
  assert.equal(new Set(tos).size, tos.length, "duplicate search entries");
  for (const p of ["/find-care", "/deliveries", "/labs", "/coordinator", "/accessibility", "/privacy"]) assert.ok(tos.includes(p), p);
});

test("Find a doctor and Body Map book in place instead of jumping to Appointments", () => {
  for (const f of ["pages/FindCare.jsx", "pages/BodyMap.jsx"]) {
    const code = read(f);
    assert.ok(!/navigate\(\s*["']\/appointments/.test(code), `${f} still navigates to /appointments`);
    assert.ok(code.includes("<BookVisitDialog"), `${f} should use BookVisitDialog`);
  }
});

test("Care Coordinator is a main section; AI chat lives in the floating assistant", () => {
  const main = NAV.patient.find((g) => g.label === "Main").items;
  assert.equal(main[1].to, "/coordinator", "Care Coordinator should come right after Home");
  assert.ok(!main.some((i) => i.to === "/chat"), "Ask AI should not be a sidebar section");
  assert.ok(!Object.values(SECTIONS).some((s) => s.tabs.some((t) => t.to === "/chat")), "/chat is not a section tab");
  assert.ok(!NAV.caregiver.flatMap((g) => g.items).some((i) => i.to === "/chat"), "carers chat via the assistant");
  const layout = read("components/Layout.jsx");
  assert.ok(layout.includes("<AssistantWidget"), "the assistant is mounted on every page");
  assert.ok(!/navigate\("\/chat"\)/.test(read("components/TopBar.jsx")), "Ask AI opens the assistant, not a page");
});
