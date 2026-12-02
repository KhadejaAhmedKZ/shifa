// UAE PASS fingerprint mark, redrawn as a vector from the official design:
// broken fingerprint ridges with loose dots, the inner-left ridge in green and
// a short red stroke beneath it. `ink` is the ridge colour: white on the dark
// sign-in button (as in the app icon), near-black on light backgrounds.

const GREEN = "#1aa772";
const RED = "#e4202a";

const RIDGES = [
  "M140 52 C230 8 360 10 452 62",                                  // top
  "M70 196 C110 135 160 106 222 92",                               // upper left
  "M272 86 C380 88 470 130 520 205",                               // upper right
  "M32 272 C20 295 15 315 14 330",                                 // outer left dash
  "M102 468 C58 380 70 270 150 200 C210 150 300 138 370 160 C440 185 480 255 478 335", // third ring
  "M292 298 C238 305 212 360 214 420 C216 480 262 545 332 576",   // inner ring
  "M298 366 C296 430 330 495 437 512",                             // centre spiral
  "M368 247 C410 275 435 320 432 372",                             // right hook
  "M338 318 C345 335 350 350 352 366",                             // centre dash
  "M436 440 C480 432 503 400 506 345",                             // lower right
];

const DOTS = [[88, 98], [543, 255], [566, 307], [120, 518], [310, 232], [377, 415], [494, 483]];

export default function UAEPassLogo({ size = 26, ink = "#ffffff" }) {
  return (
    <svg width={size} height={size} viewBox="0 0 584 606" fill="none" aria-hidden="true" style={{ flexShrink: 0 }}>
      <g stroke={ink} strokeWidth="34" strokeLinecap="round" strokeLinejoin="round">
        {RIDGES.map((d) => <path key={d} d={d} />)}
      </g>
      <path d="M258 233 C190 245 145 320 150 400 C153 450 168 480 186 505" stroke={GREEN} strokeWidth="34" strokeLinecap="round" />
      <path d="M218 548 C235 560 252 572 268 582" stroke={RED} strokeWidth="34" strokeLinecap="round" />
      <g fill={ink}>
        {DOTS.map(([x, y]) => <circle key={`${x}-${y}`} cx={x} cy={y} r="17" />)}
      </g>
    </svg>
  );
}
