// Decides, frame by frame, whether a person has fallen. Pure logic (no camera, no
// React) so it can be tested. Times are in milliseconds, so a slow laptop and a
// fast one behave the same.

export const FALL = {
  minVisibility: 35,   // % – below this the posture is not trusted
  horizontal: 0.5,     // torso within 30° of flat (0 = flat, 1 = upright)
  upright: 0.7,
  hipLow: 0.6,         // hips in the lower part of the picture…
  hipDrop: 0.15,       // …or clearly lower than when this person was last upright
  rapidDrop: 0.15,     // shoulders fall this much of the picture height…
  dropWindowMs: 900,   // …within this time
  suspectMs: 3500,     // how long a sudden drop stays suspicious
  confirmDropMs: 400,  // flat on the ground after a sudden drop
  confirmFlatMs: 1300, // flat on the ground without one
  goneMs: 2000,        // sudden drop, then out of the camera's view
};

const MAX_STEP = 400; // a stalled tab must not count as time spent on the floor

export function createFallState() {
  return { t: null, vr: null, flatMs: 0, goneMs: 0, suspectUntil: 0, downUntil: 0, heights: [], standHip: null };
}

const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

/**
 * @param s       state from createFallState(), changed in place
 * @param lm      pose landmarks for one person, or null when nobody is seen
 * @param aspect  picture width / height, so angles are true to life
 * @param now     time in ms
 */
export function updateFall(s, lm, aspect, now) {
  const dt = s.t == null ? 0 : Math.min(MAX_STEP, Math.max(0, now - s.t));
  s.t = now;

  let confidence = 0;
  if (lm) {
    // Someone lying on their side hides one shoulder and one hip, so the clearer
    // side of each pair counts for more.
    const v = (i) => lm[i]?.visibility ?? 0;
    const pair = (a, b) => 0.75 * Math.max(v(a), v(b)) + 0.25 * Math.min(v(a), v(b));
    confidence = Math.round(((pair(11, 12) + pair(23, 24)) / 2) * 100);
  }
  const reliable = confidence >= FALL.minVisibility;
  const suspect = () => now < s.suspectUntil;
  const out = { confidence, reliable, horizontal: false, upright: false, grounded: false, verticalRatio: s.vr ?? 1, hipY: null, fell: null };

  // The shoulders are tracked even when the hips are out of the picture, as
  // they are for someone close to a laptop.
  const shouldersSeen = lm && Math.max(lm[11]?.visibility ?? 0, lm[12]?.visibility ?? 0) > 0.5;
  if (shouldersSeen) {
    const { x, y } = mid(lm[11], lm[12]);
    // Half out of the side of the picture, the pose is a guess: someone is leaving.
    const inFrame = [11, 12].every((i) => lm[i].x > 0.03 && lm[i].x < 0.97);
    s.heights = s.heights.filter((h) => now - h.t <= FALL.dropWindowMs);
    if (!inFrame) { s.heights = []; s.downUntil = 0; }
    else {
      const from = s.heights.reduce((a, h) => (!a || h.y < a.y ? h : a), null);
      if (s.heights.length >= 2 && y - from.y > FALL.rapidDrop) {
        s.suspectUntil = now + FALL.suspectMs;
        if (Math.abs(x - from.x) * aspect < y - from.y) s.downUntil = s.suspectUntil; // mostly downwards
      }
      s.heights.push({ t: now, x, y });
    }
  }

  if (!reliable) {
    s.flatMs = Math.max(0, s.flatMs - dt);
    // Dropped suddenly, then left the picture: most likely on the floor below it.
    const gone = !shouldersSeen && (now < s.downUntil || s.goneMs > 0);
    s.goneMs = gone ? s.goneMs + dt : 0;
    if (s.goneMs >= FALL.goneMs) out.fell = "out_of_view";
  } else {
    s.goneMs = 0;
    const sh = mid(lm[11], lm[12]), hp = mid(lm[23], lm[24]);
    const dx = (sh.x - hp.x) * aspect, dy = hp.y - sh.y; // dy > 0: shoulders above hips
    const raw = dy / (Math.hypot(dx, dy) || 1e-3);
    s.vr = s.vr == null ? raw : s.vr + (raw - s.vr) * 0.5; // smooth out jitter
    out.verticalRatio = s.vr;
    out.hipY = hp.y;
    out.horizontal = s.vr < FALL.horizontal;
    out.upright = s.vr > FALL.upright;
    if (out.upright && !suspect()) s.standHip = s.standHip == null ? hp.y : s.standHip + (hp.y - s.standHip) * 0.1;
    out.grounded = hp.y > FALL.hipLow || (s.standHip != null && hp.y - s.standHip > FALL.hipDrop);

    // One bad frame slows the count down instead of starting it again.
    s.flatMs = out.horizontal && out.grounded ? s.flatMs + dt : Math.max(0, s.flatMs - 2 * dt);
    if (s.flatMs >= FALL.confirmFlatMs || (suspect() && s.flatMs >= FALL.confirmDropMs)) out.fell = "on_ground";
  }

  out.suspect = suspect() || s.goneMs > 0;
  if (out.fell) { s.flatMs = 0; s.goneMs = 0; s.suspectUntil = 0; s.downUntil = 0; s.heights = []; }
  return out;
}
