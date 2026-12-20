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
const near = (a, b, d = 3) => assert.ok(Math.abs(a - b) <= d, `${a} is not near ${b}`);

test("there is always a number once a face was measured", () => {
  for (const samples of [[], api([63, 64, 63]), api([45, 113, 52, 110]), api([80, 81], 0.1)])
    for (const p of [0, 0.0005, 0.004]) {
      const s = summariseScan(samples, { pulse: estimatePulse(scan(113, { pulse: p })) });
      assert.equal(s.ok, true);
      assert.ok(s.heart_rate.value > 0);
    }
  assert.equal(summariseScan([], { pulse: null }).reason, "no_face");
});
test("both agree: normal reading, even when VitalLens is only 56% sure", () => {
  const pulse = estimatePulse(scan(113));
  for (const c of [0.56, 0.95]) {
    const s = summariseScan(api([112, 113, 114], c), { pulse });
    near(s.heart_rate.value, 113); assert.equal(s.unconfirmed, false);
  }
});
test("VitalLens wrong (63 or double) and ours clear: ours is shown, marked unsure", () => {
  const a = summariseScan(api([63, 63, 64]), { pulse: estimatePulse(scan(113)) });
  near(a.heart_rate.value, 113); assert.equal(a.unconfirmed, true);
  const b = summariseScan(api([126, 126, 127]), { pulse: estimatePulse(scan(63)) });
  near(b.heart_rate.value, 63); assert.equal(b.unconfirmed, true);
});
test("unsure readings stay under the server's 60% limit for alerts", () => {
  for (const pulse of [null, estimatePulse(scan(80, { pulse: 0 }))]) {
    const s = summariseScan(api([45, 44, 45], 0.98), { pulse });
    assert.equal(s.unconfirmed, true); assert.ok(s.heart_rate.confidence < 0.6);
  }
  const alone = summariseScan([], { pulse: estimatePulse(scan(80, { pulse: 0 })) });
  assert.equal(alone.unconfirmed, true); assert.ok(alone.heart_rate.confidence < 0.6);
});
test("VitalLens out of quota: ours is used", () => {
  const s = summariseScan([], { pulse: estimatePulse(scan(113)) });
  near(s.heart_rate.value, 113); assert.equal(s.source, "pos-fallback"); assert.equal(s.unconfirmed, false);
});
test("a very slow camera still gives the right rate", () => {
  for (const bpm of [63, 113]) near(estimatePulse(scan(bpm, { fps: 10 })).value, bpm);
});
test("dark skin, dim light and blue light all count as a face", () => {
  for (const c of [[45, 30, 25], [12, 10, 11], [90, 110, 160], [235, 200, 180]]) {
    const px = []; for (let i = 0; i < 500; i++) px.push(...c, 255);
    assert.deepEqual(skinColour(px), { r: c[0], g: c[1], b: c[2] });
  }
});
test("the live number waits until readings settle", () => {
  assert.equal(liveReading(api([181, 150, 114])), null);
  assert.equal(liveReading(api([181, 114, 113, 115])).heart_rate.value, 115);
});
test("a pulse that calms down during the scan is followed", () => {
  const r = rng(5), frames = []; let phase = 0;
  for (let t = 0; t < 30; t += 1 / 30) {
    phase += (2 * Math.PI * (100 - t * 0.6)) / 60 / 30;
    const p = 0.003 * Math.sin(phase);
    frames.push({ t, r: 200 * (1 + 0.3 * p + 0.0015 * gauss(r)), g: 155 * (1 + p + 0.0015 * gauss(r)), b: 140 * (1 + 0.5 * p + 0.0015 * gauss(r)) });
  }
  const { line, value } = estimatePulse(frames);
  near(value, 90, 4); assert.ok(line[0] > line[line.length - 1] + 5);
});
test("VitalLens wandering 41 to 64 to 60 (a real scan) does not beat a clear own reading", () => {
  const s = summariseScan(api([41, 42, 41, 43, 59, 62, 64, 62, 60, 59], 0.9), { pulse: estimatePulse(scan(88)) });
  near(s.heart_rate.value, 88); assert.equal(s.ignored, true); assert.equal(s.unconfirmed, false);
});
test("a sudden halving or doubling is a best guess, always marked unsure", () => {
  const cases = [
    [[97, 98, 96, 94, 94, 96, 50, 49, 49, 50, 51], 96, 51], // from a real scan
    [[63, 64, 63, 63, 126, 127, 126], 63, 126],
    [[126, 125, 126, 127, 63, 63, 64], 63, 126],
  ];
  // Our own check may find nothing, make the same slip, or be right.
  for (const [values, want, slip] of cases) for (const pulse of [null, estimatePulse(scan(slip)), estimatePulse(scan(want))]) {
    near(liveReading(api(values, 0.88), pulse).heart_rate.value, want);
    const s = summariseScan(api(values, 0.88), { pulse });
    near(s.heart_rate.value, want); assert.ok(s.unconfirmed || s.ignored);
    if (s.unconfirmed) assert.ok(s.heart_rate.confidence < 0.6);
  }
});
test("a steady slow pulse of 50 is left alone", () => {
  const s = summariseScan(api([50, 51, 50, 49, 50, 51]), { pulse: estimatePulse(scan(50)) });
  near(s.heart_rate.value, 50); assert.equal(s.unconfirmed, false);
});
