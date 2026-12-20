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

// Camera frames arrive unevenly; put them on an even 30-per-second grid.
function resample(frames) {
  const out = { r: [], g: [], b: [] };
  const end = frames[frames.length - 1].t;
  let j = 0;
  for (let t = frames[0].t; t <= end; t += 1 / FPS) {
    while (j < frames.length - 2 && frames[j + 1].t < t) j++;
    const a = frames[j], b = frames[j + 1], k = clamp01((t - a.t) / (b.t - a.t || 1));
    for (const c of ["r", "g", "b"]) out[c].push(a[c] + (b[c] - a[c]) * k);
  }
  return out;
}

// POS: combine the colour channels so that light and movement cancel out.
function pulseWave({ r, g, b }) {
  const n = r.length, w = Math.round(1.6 * FPS), out = new Array(n).fill(0);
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
const peak = (p) => BINS[p.indexOf(Math.max(...p))];
const share = (p, bpm, width) => p.reduce((a, v, i) => a + (Math.abs(BINS[i] - bpm) <= width ? v : 0), 0);

/**
 * @param frames [{t (seconds), r, g, b}] average skin colour of each video frame
 * @returns null when there is too little data, else {value, confidence, wave, fps}
 */
export function estimatePulse(frames) {
  if (frames.length < 2 || frames[frames.length - 1].t - frames[0].t < PULSE_MIN_SECONDS) return null;
  if (frames.length / (frames[frames.length - 1].t - frames[0].t) < 12) return null; // too few pictures per second
  const wave = pulseWave(resample(frames));
  const parts = [];
  for (let s = 0; s + SEGMENT <= wave.length; s += HOP) parts.push(spectrum(wave.slice(s, s + SEGMENT)));
  if (!parts.length) return null;
  const average = BINS.map((_, i) => mean(parts.map((p) => p[i])));
  const top = peak(average);
  const agreeing = parts.map(peak).filter((b) => Math.abs(b - top) <= 7);
  const value = agreeing.length ? median(agreeing) : top;
  // Clear pulse: most of the energy sits at one rate (and its echo at double the
  // rate), and every part of the scan finds that same rate.
  const clarity = share(average, top, 8) + (2 * top <= MAX_BPM ? share(average, 2 * top, 8) : 0);
  const steady = agreeing.length / parts.length;
  const confidence = MAX_LOCAL_CONFIDENCE * Math.sqrt(clamp01((clarity - 0.25) / 0.3) * clamp01((steady - 0.35) / 0.5));
  return { value, confidence, wave, fps: FPS };
}

/**
 * Average skin colour inside a face box, skipping pixels that are not lit skin
 * (hair, glasses, glare). Returns null when too little skin is visible.
 */
export function skinColour(data) {
  let r = 0, g = 0, b = 0, n = 0;
  for (let i = 0; i < data.length; i += 4) {
    const R = data[i], G = data[i + 1], B = data[i + 2];
    if (R < 50 || R > 250 || R <= G || G <= B * 0.8) continue;
    r += R; g += G; b += B; n++;
  }
  return n < 200 || n < data.length / 4 / 10 ? null : { r: r / n, g: g / n, b: b / n };
}

/** The forehead-to-cheeks part of a detected face box [x0, y0, x1, y1]. */
export function skinBox([x0, y0, x1, y1]) {
  const w = x1 - x0, h = y1 - y0;
  return { x: x0 + w * 0.2, y: y0 + h * 0.12, w: w * 0.6, h: h * 0.63 };
}
