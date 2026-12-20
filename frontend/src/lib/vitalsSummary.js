// Pure helpers that turn a stream of VitalLens results into ONE check-in
// reading with a confidence value. No DOM, no network — unit-tested.

export const SCAN_SECONDS = 30;
// Below this confidence we do not save the reading — we ask for a retry.
export const RETRY_CONFIDENCE = 0.7;
// Our own measurement (lib/pulse.js) was right 23 times in 24 at 60-70% on
// simulated scans, and always above that.
const PULSE_CONFIDENCE = 0.6;
// Below RETRY_CONFIDENCE, VitalLens still counts when our measurement agrees.
const AGREED_CONFIDENCE = 0.5, AGREED_PULSE = 0.4;
// A camera estimate is never certain — we never show more than 98%.
export const MAX_CONFIDENCE = 0.98;
const capConf = (c) => (c == null ? null : Math.min(MAX_CONFIDENCE, Math.max(0, c)));

// VitalLens reports confidence either as a number or as a per-sample array.
export function lastConfidence(vital) {
  const c = vital?.confidence;
  if (Array.isArray(c)) return c.length ? Number(c[c.length - 1]) : null;
  return typeof c === "number" && Number.isFinite(c) ? c : null;
}

// Pull the fields we care about out of one `vitals` event.
export function readSample(result, atSeconds) {
  const v = result?.vitals || {};
  const pick = (vital) =>
    vital && typeof vital.value === "number" && Number.isFinite(vital.value)
      ? { value: vital.value, confidence: lastConfidence(vital) }
      : null;
  const ppg = v.ppg_waveform;
  const wave = ppg && Array.isArray(ppg.data) && ppg.data.length > 30
    ? { data: ppg.data.map(Number), fps: Number(result?.fps) || 30 }
    : null;
  return {
    t: atSeconds,
    heart_rate: pick(v.heart_rate),
    respiratory_rate: pick(v.respiratory_rate),
    hrv_sdnn: pick(v.hrv_sdnn),
    wave,
  };
}

// Only the most recent readings count: the first ones of a scan can be far off.
const SETTLED_SECONDS = 12;
// One value for the settled end of the scan: the confidence-weighted
// median, so a few wild readings cannot drag the number. Readings that jump
// around lower the confidence, whatever the engine says about itself.
const STEADY = { heart_rate: 8, respiratory_rate: 4, hrv_sdnn: 25 };
function settle(samples, key) {
  const all = samples.filter((s) => s[key]);
  if (!all.length) return null;
  const pool = all.filter((s) => s.t >= all[all.length - 1].t - SETTLED_SECONDS);
  const known = pool.filter((s) => s[key].confidence != null);
  if (!known.length) return { value: pool[pool.length - 1][key].value, confidence: null };
  const sorted = known.map((s) => ({ v: s[key].value, w: Math.max(s[key].confidence, 0.01) })).sort((x, y) => x.v - y.v);
  const half = sorted.reduce((x, s) => x + s.w, 0) / 2;
  let sum = 0;
  const value = sorted.find((s) => (sum += s.w) >= half).v;
  const steady = sorted.filter((s) => Math.abs(s.v - value) <= STEADY[key]).length / sorted.length;
  const confidence = (known.reduce((x, s) => x + s[key].confidence, 0) / known.length) * Math.min(1, steady / 0.6);
  return { value, confidence };
}

const round1 = (n) => Math.round(n * 10) / 10;
const fmt = (m) =>
  m ? { value: round1(m.value), confidence: m.confidence == null ? null : Math.round(capConf(m.confidence) * 100) / 100 } : null;

const sd = (xs) => {
  const mean = xs.reduce((a, b) => a + b, 0) / xs.length;
  return Math.sqrt(xs.reduce((a, b) => a + (b - mean) ** 2, 0) / (xs.length - 1));
};

/**
 * HRV (SDNN, ms) from a pulse waveform: find beats, take the gaps between
 * them, drop implausible gaps, and measure their spread.
 * Returns null when there are too few clean beats.
 */
export function hrvFromWaveform(data, fps = 30) {
  if (!Array.isArray(data) || data.length < fps * 6) return null;
  // light smoothing (3-sample moving average)
  const x = data.map((_, i) => (data[Math.max(0, i - 1)] + data[i] + data[Math.min(data.length - 1, i + 1)]) / 3);
  const mean = x.reduce((a, b) => a + b, 0) / x.length;
  const minGap = Math.round(fps * 0.33); // ≤ 180 bpm
  const peaks = [];
  for (let i = 1; i < x.length - 1; i++) {
    if (x[i] > mean && x[i] >= x[i - 1] && x[i] > x[i + 1]) {
      if (peaks.length && i - peaks[peaks.length - 1] < minGap) {
        if (x[i] > x[peaks[peaks.length - 1]]) peaks[peaks.length - 1] = i;
      } else peaks.push(i);
    }
  }
  const ibis = peaks.slice(1).map((p, i) => ((p - peaks[i]) / fps) * 1000).filter((ms) => ms >= 330 && ms <= 1500);
  if (ibis.length < 6) return null;
  const sorted = [...ibis].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)];
  const clean = ibis.filter((ms) => Math.abs(ms - median) <= median * 0.25);
  if (clean.length < 6) return null;
  const quality = clean.length / ibis.length; // share of beats that looked clean
  return { value: sd(clean), confidence: Math.min(MAX_CONFIDENCE, 0.55 + 0.4 * quality) };
}

// Last resort: spread of the beat-to-beat interval implied by the heart-rate
// readings across the scan. Coarser, so its confidence is kept modest.
function hrvFromHeartRates(samples, hrConfidence) {
  const rr = samples.filter((s) => s.heart_rate?.value > 30).map((s) => 60000 / s.heart_rate.value);
  if (rr.length < 4) return null;
  const value = Math.min(120, Math.max(15, sd(rr) * 4));
  return { value, confidence: Math.min(0.75, (hrConfidence ?? 0.8) * 0.8) };
}

// Two methods this far apart (beats per minute) cannot both be right.
export const MAX_DISAGREEMENT = 10;
const agrees = (pulse, hr) => Math.abs(pulse.value - hr.value) <= MAX_DISAGREEMENT;

// VitalLens can be very sure and still wrong, so a number our own measurement
// cannot confirm is capped here. The server ignores readings under 60% for
// baselines and alerts.
export const UNCONFIRMED_CONFIDENCE = 0.55;

const MAX_WANDER = 15;
function erratic(samples) {
  const v = samples.filter((s) => s.heart_rate && s.t >= 8).map((s) => s.heart_rate.value);
  return v.length >= 4 && Math.max(...v) - Math.min(...v) > MAX_WANDER;
}

// A known slip: VitalLens suddenly halves (every second beat missed) or doubles.
// Returns the more likely of the two rates, or null when there was no such jump.
// Neither can be proven, so this is only a best guess: the one in the usual
// resting range, else the one that was steady first.
const usual = (bpm) => bpm >= 60 && bpm <= 110;
function afterJump(samples) {
  const hr = samples.filter((s) => s.heart_rate && s.t >= 8);
  const mid = (xs) => xs.map((s) => s.heart_rate.value).sort((a, b) => a - b)[xs.length >> 1];
  const steady = (xs, m) => xs.length >= 3 && xs.filter((s) => Math.abs(s.heart_rate.value - m) <= 6).length >= 0.8 * xs.length;
  for (let i = 3; i <= hr.length - 2; i++) {
    const a = hr.slice(0, i), b = hr.slice(i), before = mid(a), after = mid(b);
    const jump = [2, 0.5].some((k) => Math.abs(after / before / k - 1) < 0.1);
    if (jump && steady(a, before) && b.every((s) => Math.abs(s.heart_rate.value - after) <= 10)) return usual(after) && !usual(before) ? after : before;
  }
  return null;
}

/**
 * Summarise a finished scan. Whenever a face was measured there is a number;
 * its confidence says how far to trust it, and `unconfirmed` adds a warning.
 * `pulse` is our own on-device measurement (lib/pulse.js); null when it found
 * nothing, left out when it was not run.
 * @returns {{heart_rate, respiratory_rate, hrv_sdnn, source, ok, reason, unconfirmed}}
 *   reason: null | "no_face"
 */
export function summariseScan(samples, { source = "vitallens", pulse } = {}) {
  const settled = fmt(settle(samples, "heart_rate"));
  const ours = pulse ? fmt(pulse) : null;
  // VitalLens can jump between numbers and still claim 96%. A heart does not.
  const ignored = !!settled && ours?.confidence >= PULSE_CONFIDENCE && erratic(samples) && !agrees(ours, settled);
  const theirs = ignored ? null : settled;
  const none = { respiratory_rate: null, hrv_sdnn: null };
  if (!theirs && !ours) return { heart_rate: null, ...none, source, ok: false, reason: "no_face", unconfirmed: false };

  // Our own check can make the same slip, so it settles this only when it found
  // a rate unrelated to both.
  const likely = afterJump(samples);
  const unrelated = ignored && ![0.5, 1, 2].some((k) => Math.abs(ours.value / likely / k - 1) < 0.1);
  if (likely != null && !unrelated) {
    return { heart_rate: { value: round1(likely), confidence: UNCONFIRMED_CONFIDENCE }, ...none, source, ok: true, reason: null, unconfirmed: true, jumped: true };
  }

  const unchecked = pulse === undefined && theirs?.confidence >= RETRY_CONFIDENCE;
  if (unchecked || (theirs && ours && ours.confidence >= AGREED_PULSE && agrees(ours, theirs))) {
    const wave = samples.filter((s) => s.wave).pop()?.wave || (pulse && { data: pulse.wave, fps: pulse.fps });
    const hrv = settle(samples, "hrv_sdnn") || (wave && hrvFromWaveform(wave.data, wave.fps)) || hrvFromHeartRates(samples.slice(-10), theirs.confidence);
    return { heart_rate: theirs, respiratory_rate: fmt(settle(samples, "respiratory_rate")), hrv_sdnn: fmt(hrv), source, ok: true, reason: null, unconfirmed: !unchecked && (erratic(samples) || !(theirs.confidence >= AGREED_CONFIDENCE)) };
  }
  if (!theirs) {
    const sure = ours.confidence >= PULSE_CONFIDENCE;
    return { heart_rate: ours, ...none, hrv_sdnn: sure ? fmt(hrvFromWaveform(pulse.wave, pulse.fps)) : null, source: "pos-fallback", ok: true, reason: null, unconfirmed: !sure, ignored };
  }
  // They differ, or ours is unclear: use the better supported one, marked unsure.
  const useOurs = ours && (ours.confidence >= RETRY_CONFIDENCE || ours.confidence > (theirs.confidence ?? 0));
  const pick = useOurs ? ours : theirs;
  return { heart_rate: { ...pick, confidence: Math.min(pick.confidence ?? 0, UNCONFIRMED_CONFIDENCE) }, ...none, source, ok: true, reason: null, unconfirmed: true };
}

/** The number to show while scanning: ours once it is clear, else VitalLens once three in a row agree. */
export function liveReading(samples, pulse) {
  if (pulse?.confidence >= PULSE_CONFIDENCE) {
    const s = summariseScan(samples, { pulse });
    return s.unconfirmed && !s.jumped ? null : { heart_rate: s.heart_rate };
  }
  const likely = afterJump(samples);
  if (likely != null) return { heart_rate: { value: likely, confidence: UNCONFIRMED_CONFIDENCE } };
  const last = samples.filter((s) => s.heart_rate).slice(-3);
  const v = last.map((s) => s.heart_rate.value);
  const settled = last.length === 3 && Math.max(...v) - Math.min(...v) <= 8 && last[2].t >= 8 && last[2].heart_rate.confidence >= RETRY_CONFIDENCE;
  return settled ? last[2] : null;
}

// Shape the summary for POST /checkin. Low-confidence secondary vitals are
// dropped rather than stored.
export function toCheckinPayload(summary) {
  const keep = (m) => (m && (m.confidence == null || m.confidence >= RETRY_CONFIDENCE) ? m : null);
  const rr = keep(summary.respiratory_rate);
  const hrv = keep(summary.hrv_sdnn);
  return {
    heart_rate: summary.heart_rate?.value ?? null,
    heart_rate_conf: summary.heart_rate?.confidence ?? null,
    respiratory_rate: rr?.value ?? null,
    respiratory_rate_conf: rr?.confidence ?? null,
    hrv_sdnn: hrv?.value ?? null,
    hrv_conf: hrv?.confidence ?? null,
    source: summary.source,
  };
}
