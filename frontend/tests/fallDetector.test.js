import test from "node:test";
import assert from "node:assert/strict";
import { createFallState, updateFall } from "../src/lib/fallDetector.js";

// A torso: hip centre (x, y), length and lean in degrees (0 = upright, 90 = flat), 16:9 picture.
const A = 16 / 9;
const body = (x, y, deg, len = 0.3, vis = 0.9, hipVis = vis) => {
  const r = (deg * Math.PI) / 180, lm = [];
  const sx = x + (Math.sin(r) * len) / A, sy = y - Math.cos(r) * len;
  lm[11] = { x: sx, y: sy, visibility: vis }; lm[12] = { x: sx, y: sy, visibility: vis };
  lm[23] = { x, y, visibility: hipVis }; lm[24] = { x, y, visibility: hipVis };
  return lm;
};
const run = (phases, step = 125) => {
  const s = createFallState(); let t = 0; const hits = [];
  for (const [ms, f] of phases) for (let k = 0; k < ms; k += step) { t += step; const r = updateFall(s, f(Math.min(1, (k + step) / ms)), A, t); if (r.fell) hits.push(r.fell); }
  return hits;
};
const stand = [3000, () => body(0.5, 0.5, 0)];

test("detects a quick fall, at fast and slow frame rates", () => {
  const p = [stand, [600, (k) => body(0.5, 0.5 + 0.3 * k, 85 * k)], [1500, () => body(0.5, 0.8, 85)]];
  for (const step of [125, 250, 330]) assert.equal(run(p, step)[0], "on_ground", `step ${step}`);
});
test("detects a fall at an angle, which the old check missed", () =>
  assert.equal(run([stand, [600, (k) => body(0.5, 0.5 + 0.25 * k, 65 * k)], [2000, () => body(0.5, 0.75, 65)]])[0], "on_ground"));
test("detects a slow slide to the floor", () =>
  assert.equal(run([stand, [4000, (k) => body(0.5, 0.5 + 0.3 * k, 88 * k)], [2500, () => body(0.5, 0.8, 88)]])[0], "on_ground"));
test("detects lying far from the camera, hips not low in the picture", () =>
  assert.equal(run([[3000, () => body(0.5, 0.38, 0, 0.15)], [600, (k) => body(0.5, 0.38 + 0.18 * k, 85 * k, 0.15)], [2000, () => body(0.5, 0.56, 85, 0.15)]])[0], "on_ground"));
test("detects one side hidden and flickering frames", () => {
  let n = 0;
  const side = () => { if (++n % 5 === 0) return null; const b = body(0.5, 0.8, 85); b[12].visibility = 0.05; b[24].visibility = 0.05; return b; };
  assert.equal(run([stand, [600, (k) => body(0.5, 0.5 + 0.3 * k, 85 * k)], [2500, side]])[0], "on_ground");
});
test("detects dropping out of the picture, also close to a laptop with hips unseen", () => {
  const close = (y) => body(0.5, y + 0.5, 0, 0.5, 0.95, 0.05);
  assert.equal(run([[3000, () => close(0.6)], [400, (k) => close(0.6 + 0.35 * k)], [3000, () => null]])[0], "out_of_view");
});
test("stays quiet for everyday movement", () => {
  const quiet = {
    "sitting down quickly": [stand, [600, (k) => body(0.5, 0.5 + 0.25 * k, 0)], [6000, () => body(0.5, 0.75, 8)]],
    "bending to pick something up": [stand, [700, (k) => body(0.5, 0.5, 80 * k)], [900, () => body(0.5, 0.52, 80)], [700, (k) => body(0.5, 0.5, 80 * (1 - k))], stand],
    "walking out of view": [stand, [1500, (k) => body(0.5 + 0.5 * k, 0.5, 5)], [6000, () => null]],
    "walking off close to the camera, pose sagging at the edge": [[3000, () => body(0.5, 0.95, 0, 0.5)], [900, (k) => body(0.5 + 0.5 * k, 0.95 + 0.3 * k * k, 0, 0.5)], [6000, () => null]],
    "leaning back in a chair": [[8000, () => body(0.5, 0.75, 40)]],
    "ducking out of view and back": [stand, [400, (k) => body(0.5, 0.5 + 0.4 * k, 10)], [1000, () => null], stand],
    "nobody there": [[5000, () => null]],
  };
  for (const [name, p] of Object.entries(quiet)) assert.deepEqual(run(p), [], name);
});
test("one fall raises one alert", () =>
  assert.equal(run([stand, [600, (k) => body(0.5, 0.5 + 0.3 * k, 85 * k)], [1200, () => body(0.5, 0.8, 85)]]).length, 1));
