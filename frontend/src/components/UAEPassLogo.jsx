// UAE PASS fingerprint mark: broken concentric ridges around a small spiral,
// with a few loose dots, drawn in light grey for the dark sign-in button.
// Built from arcs so every ridge is even and round-capped.

const CX = 50;
const CY = 52;

// Point on a circle; angles in degrees, 0° = right, increasing clockwise (screen y is down).
function pt(r, deg) {
  const a = (deg * Math.PI) / 180;
  return [CX + r * Math.cos(a), CY + r * Math.sin(a)];
}

function arc(r, from, to) {
  const [x1, y1] = pt(r, from);
  const [x2, y2] = pt(r, to);
  const sweep = ((to - from) % 360 + 360) % 360;
  return `M${x1.toFixed(2)} ${y1.toFixed(2)} A${r} ${r} 0 ${sweep > 180 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

// [radius, startDeg, endDeg] — gaps between segments give the fingerprint look.
const RIDGES = [
  [42, 150, 196], [42, 214, 258], [42, 268, 322], [42, 336, 372],
  [33, 168, 244], [33, 258, 338], [33, 352, 412],
  [24, 140, 236], [24, 250, 318], [24, 332, 448],
  [15, 160, 262], [15, 280, 400],
  [6.5, 200, 330],
];

const DOTS = [
  [pt(42, 205), 3.4], [pt(48, 330), 3.2], [pt(46, 18), 3.2],
  [pt(33, 92), 3], [pt(15, 70), 3], [pt(6, 60), 2.8], [pt(42, 112), 3],
];

export default function UAEPassLogo({ size = 26, color = "#e6e8eb" }) {
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" fill="none" aria-hidden="true" style={{ flexShrink: 0 }}>
      <g stroke={color} strokeWidth="6" strokeLinecap="round">
        {RIDGES.map(([r, a, b]) => <path key={`${r}-${a}`} d={arc(r, a, b)} />)}
      </g>
      <g fill={color}>
        {DOTS.map(([[x, y], r], i) => <circle key={i} cx={x} cy={y} r={r} />)}
      </g>
    </svg>
  );
}
