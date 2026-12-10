// The scorecard shown in the app must be a real, consistent run. Run with:  npm test
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const report = JSON.parse(readFileSync(new URL("../src/data/agentScorecard.json", import.meta.url)));
const backend = JSON.parse(readFileSync(new URL("../../backend/data/agent_scorecard.json", import.meta.url)));

test("app copy matches the backend run", () => {
  assert.deepEqual(report, backend);
});

test("totals add up", () => {
  const { summary, scenarios } = report;
  assert.equal(summary.total, scenarios.length);
  assert.equal(summary.passed, scenarios.filter((s) => s.ok).length);
  assert.equal(summary.checks_total, scenarios.reduce((n, s) => n + s.checks.length, 0));
  assert.equal(summary.categories.reduce((n, c) => n + c.total, 0), scenarios.length);
  for (const s of scenarios) assert.equal(s.ok, s.checks.every((c) => c.ok), s.title);
});

test("covers emergencies, approval and sources", () => {
  const keys = report.summary.categories.map((c) => c.key);
  for (const k of ["safety", "approval", "source", "honest"]) assert.ok(keys.includes(k), k);
  assert.ok(report.summary.total >= 30);
});
