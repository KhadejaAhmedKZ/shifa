import test from "node:test";
import assert from "node:assert/strict";
import { estimatePulse, skinColour } from "../src/lib/pulse.js";
import { liveReading, readSample, summariseScan, RETRY_CONFIDENCE } from "../src/lib/vitalsSummary.js";

// Repeatable random numbers, so a failure can be reproduced.
const rng = (seed) => () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const gauss = (r) => Math.sqrt(-2 * Math.log(r() || 1e-9)) * Math.cos(2 * Math.PI * r());

// 30 s of skin colour: a faint pulse, light drift, small movements, camera noise, uneven frames.
function scan(bpm, { seed = 7, pulse = 0.004, noise = 0.0015, fps = 30, sway = 0.01 } = {}) {
  const r = rng(seed), frames = [];
  let phase = 0, t = 0;
  while (t < 30) {
    const dt = (1 / fps) * (0.8 + 0.4 * r());
    t += dt; phase += (2 * Math.PI * bpm * (1 + 0.02 * Math.sin(t / 2)) * dt) / 60;
    const p = pulse * (Math.sin(phase) + 0.3 * Math.sin(2 * phase));
    const light = 1 + sway * Math.sin(2 * Math.PI * 0.25 * t) + 0.02 * Math.sin(t / 9);
    frames.push({ t, r: 170 * light * (1 + 0.3 * p + noise * gauss(r)), g: 120 * light * (1 + p + noise * gauss(r)), b: 95 * light * (1 + 0.5 * p + noise * gauss(r)) });
  }
  return frames;
}

test("finds the right heart rate from slow to fast, including 63 and 113", () => {
  for (const bpm of [50, 63, 78, 95, 113, 135, 160]) {
    const p = estimatePulse(scan(bpm, { seed: bpm }));
    assert.ok(Math.abs(p.value - bpm) <= 3, `${bpm} read as ${p.value}`);
    assert.ok(p.confidence >= RETRY_CONFIDENCE, `${bpm}: confidence ${p.confidence}`);
  }
});
test("still right on a slow camera", () => {
  assert.ok(Math.abs(estimatePulse(scan(113, { fps: 18 })).value - 113) <= 3);
});
test("no pulse in the picture never passes as a reading", () => {
  let passed = 0;
  for (let seed = 1; seed <= 40; seed++) if (estimatePulse(scan(80, { seed, pulse: 0 })).confidence >= RETRY_CONFIDENCE) passed++;
  assert.equal(passed, 0);
});
test("when it is confident about a weak pulse, it is right", () => {
  for (let seed = 1; seed <= 40; seed++) {
    const bpm = 55 + seed * 2.5, p = estimatePulse(scan(bpm, { seed, pulse: 0.0012 }));
    if (p.confidence >= RETRY_CONFIDENCE) assert.ok(Math.abs(p.value - bpm) <= 5, `${bpm} read as ${p.value} at ${p.confidence}`);
  }
});
test("too short a scan gives nothing", () => assert.equal(estimatePulse(scan(70).slice(0, 200)), null));

const api = (values, confidence = 0.95) => values.map((value, i) => readSample({ vitals: { heart_rate: { value, confidence } } }, 16 + i));
test("the two methods must agree", () => {
  const pulse = estimatePulse(scan(113));
  assert.equal(summariseScan(api([63, 63, 64, 63]), { pulse }).reason, "disagree");
  assert.equal(summariseScan(api([112, 113, 114, 113]), { pulse }).ok, true);
});
test("jumping readings are not averaged into a made-up number", () => {
  const s = summariseScan(api([45, 113, 52, 110, 47, 120]));
  assert.equal(s.ok, false);
});
test("the fallback uses our measurement, not the library's fixed 100%", () => {
  const s = summariseScan(api([63, 63, 63], 1), { source: "pos-fallback", pulse: estimatePulse(scan(113)) });
  assert.ok(Math.abs(s.heart_rate.value - 113) <= 3);
  assert.equal(summariseScan(api([63, 63], 1), { source: "pos-fallback", pulse: null }).ok, false);
});
test("skin colour ignores dark hair and grey walls", () => {
  const px = []; for (let i = 0; i < 1000; i++) px.push(...(i % 2 ? [180, 130, 100, 255] : [20, 20, 20, 255]));
  assert.deepEqual(skinColour(px), { r: 180, g: 130, b: 100 });
  assert.equal(skinColour(new Array(4000).fill(128)), null);
});
test("the live number waits until readings settle", () => {
  assert.equal(liveReading(api([181, 150, 114])), null);
  assert.equal(liveReading(api([181, 114, 113, 115])).heart_rate.value, 115);
});
test("an unsure VitalLens reading counts only when our measurement agrees", () => {
  const pulse = estimatePulse(scan(113));
  assert.equal(summariseScan(api([112, 113, 114], 0.56), { pulse }).ok, true);
  assert.equal(summariseScan(api([63, 63, 64], 0.56), { pulse }).ok, false);
  assert.equal(summariseScan(api([112, 113, 114], 0.56)).ok, false);
  assert.equal(summariseScan(api([112, 113, 114], 0.3), { pulse }).ok, false);
});
test("a very slow camera still gives the right rate", () => {
  for (const bpm of [63, 113]) assert.ok(Math.abs(estimatePulse(scan(bpm, { fps: 10 })).value - bpm) <= 3);
});
test("a confident number our own check cannot confirm is shown as unsure and kept out of alerts", () => {
  for (const pulse of [null, estimatePulse(scan(80, { pulse: 0 }))]) {
    const s = summariseScan(api([45, 44, 45, 46], 0.98), { pulse });
    assert.equal(s.ok, true);
    assert.equal(s.unconfirmed, true);
    assert.ok(s.heart_rate.confidence < 0.6); // the server's limit for baselines and alerts
  }
  assert.ok(!summariseScan(api([112, 113, 114]), { pulse: estimatePulse(scan(113)) }).unconfirmed);
});
test("a VitalLens reading of exactly double is replaced by our own, marked unsure", () => {
  const s = summariseScan(api([126, 126, 127], 0.97), { pulse: estimatePulse(scan(63)) });
  assert.ok(Math.abs(s.heart_rate.value - 63) <= 3);
  assert.equal(s.unconfirmed, true);
});
