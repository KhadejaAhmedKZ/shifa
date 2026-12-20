// Heart rate from the tiny colour changes of facial skin, measured on the device
// over the whole scan (POS method, Wang et al. 2017). Pure maths: no camera, no
// network. Unlike the library's built-in fallback, it reports an honest
// confidence, so an unclear scan asks for a retry instead of showing a guess.

const FPS = 30;
const MIN_BPM = 42, MAX_BPM = 200, STEP = 0.5;
const SEGMENT = 10 * FPS, HOP = 2.5 * FPS;
export const PULSE_MIN_SECONDS = 12;
const MAX_LOCAL_CONFIDENCE = 0.92;

const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
const clamp01 = (x) => Math.min(1, Math.max(0, x));
export const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

// Cameras adjust their brightness for the first few seconds; skip that part.
const WARM_UP_SECONDS = 3;

// Put the frames on an even 30-per-second grid. Faster cameras give several
// frames per step: averaging them lowers the noise.
function resample(frames) {
  const t0 = frames[0].t, n = Math.floor((frames[frames.length - 1].t - t0) * FPS);
  const out = { r: new Array(n), g: new Array(n), b: new Array(n) };
  let j = 0;
  for (let i = 0; i < n; i++) {
    const from = t0 + i / FPS, to = from + 1 / FPS;
    let r = 0, g = 0, b = 0, c = 0;
    while (j < frames.length && frames[j].t < to) { const f = frames[j++]; r += f.r; g += f.g; b += f.b; c++; }
    if (c) { out.r[i] = r / c; out.g[i] = g / c; out.b[i] = b / c; continue; }
    const a = frames[Math.max(0, j - 1)], z = frames[Math.min(j, frames.length - 1)];
    const k = clamp01((from + 0.5 / FPS - a.t) / (z.t - a.t || 1));
    for (const ch of ["r", "g", "b"]) out[ch][i] = a[ch] + (z[ch] - a[ch]) * k;
  }
  return out;
}

// POS: combine the colour channels so that light and movement cancel out.
function pulseWave({ r, g, b }) {
  const n = r.length, w = Math.round(2.5 * FPS), out = new Array(n).fill(0);
  for (let s = 0; s + w <= n; s++) {
    const R = r.slice(s, s + w), G = g.slice(s, s + w), B = b.slice(s, s + w);
    const mr = mean(R) || 1, mg = mean(G) || 1, mb = mean(B) || 1;
    const x = [], y = [];
    for (let i = 0; i < w; i++) {
      const cr = R[i] / mr, cg = G[i] / mg, cb = B[i] / mb;
      x.push(cg - cb); y.push(cg + cb - 2 * cr);
    }
    const sd = (a) => { const m = mean(a); return Math.sqrt(mean(a.map((v) => (v - m) ** 2))); };
    const alpha = sd(x) / (sd(y) || 1e-9);
    const h = x.map((v, i) => v + alpha * y[i]), mh = mean(h);
    for (let i = 0; i < w; i++) out[s + i] += h[i] - mh;
  }
  // Remove slow drift (breathing, light) with a one-second moving average.
  const half = FPS / 2;
  return out.map((v, i) => v - mean(out.slice(Math.max(0, i - half), Math.min(n, i + half + 1))));
}

const BINS = Array.from({ length: (MAX_BPM - MIN_BPM) / STEP + 1 }, (_, i) => MIN_BPM + i * STEP);

function spectrum(x) {
  const n = x.length, m = mean(x);
  const w = x.map((v, i) => (v - m) * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (n - 1))));
  const p = BINS.map((bpm) => {
    const c = 2 * Math.cos((2 * Math.PI * bpm) / 60 / FPS);
    let a = 0, b = 0;
    for (const v of w) { const s = v + c * a - b; b = a; a = s; }
    return Math.max(0, a * a + b * b - c * a * b);
  });
  const total = p.reduce((a, b) => a + b, 0) || 1;
  return p.map((v) => v / total);
}
const share = (p, bpm, width) => p.reduce((a, v, i) => a + (Math.abs(BINS[i] - bpm) <= width ? v : 0), 0);

// A pulse changes gradually, noise jumps about. Find the heart-rate line through
// all parts of the scan that is strongest while moving smoothly (Viterbi).
const MAX_STEP = 10 / STEP; // at most 10 bpm between parts that are 2.5 s apart
function follow(parts) {
  const rel = parts.map((p) => { const m = Math.max(...p) || 1; return p.map((v) => v / m); });
  let score = rel[0];
  const back = [];
  for (let k = 1; k < rel.length; k++) {
    const from = [], next = [];
    for (let i = 0; i < BINS.length; i++) {
      let best = -1, at = i;
      for (let q = Math.max(0, i - MAX_STEP); q <= Math.min(BINS.length - 1, i + MAX_STEP); q++) {
        const v = score[q] - 0.01 * Math.abs(q - i);
        if (v > best) { best = v; at = q; }
      }
      from.push(at); next.push(best + rel[k][i]);
    }
    back.push(from); score = next;
  }
  let i = score.indexOf(Math.max(...score));
  const line = [i];
  for (let k = back.length - 1; k >= 0; k--) line.unshift(i = back[k][i]);
  // 1 = the line is the strongest rhythm in every part of the scan.
  return { line: line.map((b) => BINS[b]), strength: mean(line.map((b, k) => rel[k][b])) };
}

/**
 * @param frames [{t (seconds), r, g, b}] average skin colour of each video frame
 * @returns null when there is too little data, else {value, confidence, line, wave, fps}
 */
export function estimatePulse(all) {
  const frames = all.length ? all.filter((f) => f.t >= all[0].t + WARM_UP_SECONDS) : [];
  const seconds = frames.length < 2 ? 0 : frames[frames.length - 1].t - frames[0].t;
  if (seconds < PULSE_MIN_SECONDS || frames.length / seconds < 5) return null;
  const wave = pulseWave(resample(frames));
  const parts = [];
  for (let s = 0; s + SEGMENT <= wave.length; s += HOP) parts.push(spectrum(wave.slice(s, s + SEGMENT)));
  if (!parts.length) return null;
  const { line, strength } = follow(parts);
  const clarity = mean(parts.map((p, k) => share(p, line[k], 6) + (2 * line[k] <= MAX_BPM ? share(p, 2 * line[k], 6) : 0)));
  return { value: median(line), confidence: confidenceOf(strength, clarity, line.length), strength, clarity, line, wave, fps: FPS };
}

// Set from simulated scans with and without a pulse (tests/pulse.test.js).
function confidenceOf(strength, clarity, parts) {
  if (parts < 3) return 0.2;
  const c = Math.sqrt(clamp01((strength - 0.6) / 0.35) * clamp01((clarity - 0.12) / 0.3));
  // Middling scans were right less often than this score suggests, so mark them down.
  return MAX_LOCAL_CONFIDENCE * (c < 0.95 ? c * 0.85 : 1);
}

/**
 * Average colour of the face area. No "is this skin?" test: such tests fail on
 * darker skin, in dim light and in coloured light, and then there is no reading.
 */
export function skinColour(data) {
  let r = 0, g = 0, b = 0;
  const n = data.length / 4;
  for (let i = 0; i < data.length; i += 4) { r += data[i]; g += data[i + 1]; b += data[i + 2]; }
  return n ? { r: r / n, g: g / n, b: b / n } : null;
}

/** The forehead-to-cheeks part of a detected face box [x0, y0, x1, y1]. */
export function skinBox([x0, y0, x1, y1]) {
  const w = x1 - x0, h = y1 - y0;
  return { x: x0 + w * 0.2, y: y0 + h * 0.12, w: w * 0.6, h: h * 0.63 };
}
