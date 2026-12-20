// Item 27: one policy, the same in vercel.json and in the GitHub Pages build.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { cspString, cspDirectives } from "../csp.js";

test("vercel.json sends exactly the shared policy", () => {
  const cfg = JSON.parse(readFileSync(new URL("../../vercel.json", import.meta.url)));
  const header = cfg.headers[0].headers.find((h) => h.key === "Content-Security-Policy");
  assert.equal(header.value, cspString());
});

test("policy blocks framing, plugins and script eval", () => {
  const d = cspDirectives();
  assert.deepEqual(d["frame-ancestors"], ["'none'"]);
  assert.deepEqual(d["object-src"], ["'none'"]);
  assert.ok(!d["script-src"].includes("'unsafe-eval'"));
  assert.ok(!d["script-src"].includes("'unsafe-inline'"));
  assert.ok(!Object.values(d).flat().includes("*"));
});

test("meta version leaves out frame-ancestors (ignored in meta) and adds the API site", () => {
  const meta = cspString("https://api.example.com", { meta: true });
  assert.ok(!meta.includes("frame-ancestors"));
  assert.match(meta, /connect-src 'self' https:\/\/api\.example\.com/);
});

test("face scan can load the model and WebAssembly built into its own file", () => {
  // VitalLens fetches these from data:/blob: addresses; without them every scan
  // fails with "Failed to fetch".
  const d = cspDirectives();
  assert.ok(d["connect-src"].includes("data:"));
  assert.ok(d["connect-src"].includes("blob:"));
  assert.ok(d["worker-src"].includes("blob:"));
  assert.ok(!d["script-src"].includes("data:"));
});
